"""TDD tests for upgraded src/scifig/adapters/r_utils.py and mocked R adapter execution."""

from __future__ import annotations

import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from scifig.adapters import dependency_findings, execute_adapter_plan, plan_adapter
from scifig.adapters.r_utils import (
    r_device_open,
    r_literal,
    r_load_scifig_theme,
    r_named_vector,
    r_require,
)
from scifig.r import write_r_context
from scifig.tokens import resolve_style_tokens


def test_r_literal_syntactic_and_backtick_non_syntactic_keys() -> None:
    assert r_literal(None) == "NULL"
    assert r_literal(True) == "TRUE"
    assert r_literal(False) == "FALSE"
    assert r_literal(42) == "42"
    assert r_literal("hello") == '"hello"'
    assert r_literal([1, "a", True]) == 'c(1, "a", TRUE)'

    # Syntactic keys stay unquoted (100% backward compatible)
    assert r_literal({"top": 20, "show_pct": True, "x.val": 1.5}) == (
        "list(top=20, show_pct=TRUE, x.val=1.5)"
    )

    # Non-syntactic keys (hyphens, spaces, leading digits, reserved keywords, dot-digit) get backticks
    rendered = r_literal(
        {
            "log2-fc": 1.5,
            "group A": "ctrl",
            "2024": 10,
            "for": "reserved",
            ".1bad": 0,
            "plain_ok": 1,
        }
    )
    assert "`log2-fc`=1.5" in rendered
    assert '`group A`="ctrl"' in rendered
    assert "`2024`=10" in rendered
    assert '`for`="reserved"' in rendered
    assert "`.1bad`=0" in rendered
    assert "plain_ok=1" in rendered


def test_r_named_vector_and_r_require_backward_compat() -> None:
    assert r_named_vector({}) == "character(0)"
    assert r_named_vector({"SNV": "#0F4D92", "DEL": "#3775BA"}) == (
        'c("SNV"="#0F4D92", "DEL"="#3775BA")'
    )
    req = r_require("ComplexHeatmap")
    assert 'requireNamespace("ComplexHeatmap", quietly=TRUE)' in req
    assert "install.packages" not in req


def test_r_device_open_backward_compat_and_modern_devices() -> None:
    # 1. Exact backward compatibility for legacy calls
    assert r_device_open("out.pdf", width_in=6.0, height_in=4.0, dpi=300) == (
        'pdf("out.pdf", width=6.0, height=4.0, useDingbats=FALSE)'
    )
    assert r_device_open("out.svg", width_in=6.0, height_in=4.0, dpi=300) == (
        'svg("out.svg", width=6.0, height=4.0)'
    )
    assert r_device_open("out.png", width_in=6.0, height_in=4.0, dpi=300) == (
        'png("out.png", width=6.0, height=4.0, units=\'in\', res=300)'
    )
    assert r_device_open("out.tiff", width_in=6.0, height_in=4.0, dpi=600) == (
        'tiff("out.tiff", width=6.0, height=4.0, units=\'in\', res=600)'
    )

    # 2. Modern svglite (transparent default + fallback to svg + optional system_font)
    svglite_code = r_device_open(
        "panel.svg",
        width_in=5.0,
        height_in=3.5,
        dpi=300,
        svg_device="svglite",
        system_font="Liberation Sans",
    )
    assert "svglite::svglite" in svglite_code
    assert 'bg="transparent"' in svglite_code
    assert 'system_fonts=list(sans="Liberation Sans")' in svglite_code
    assert "grDevices::svg(" in svglite_code

    svglite_opaque = r_device_open(
        "panel.svg",
        width_in=5.0,
        height_in=3.5,
        dpi=300,
        svg_device="svglite",
        transparent=False,
    )
    assert 'bg="white"' in svglite_opaque

    # 3. Modern cairo_pdf with fallback to pdf
    cairo_code = r_device_open(
        "panel.pdf",
        width_in=5.0,
        height_in=3.5,
        dpi=300,
        pdf_device="cairo_pdf",
        system_font="Liberation Sans",
    )
    assert 'capabilities("cairo")' in cairo_code
    assert "grDevices::cairo_pdf(" in cairo_code
    assert 'family="Liberation Sans"' in cairo_code
    assert "grDevices::pdf(" in cairo_code and "useDingbats=FALSE" in cairo_code

    # 4. Modern ragg raster device (png & tiff) with fallback
    ragg_png = r_device_open(
        "panel.png",
        width_in=5.0,
        height_in=3.5,
        dpi=300,
        raster_device="ragg",
        transparent=True,
    )
    assert "ragg::agg_png(" in ragg_png
    assert 'background="transparent"' in ragg_png
    assert "grDevices::png(" in ragg_png

    ragg_tiff = r_device_open(
        "panel.tiff",
        width_in=5.0,
        height_in=3.5,
        dpi=600,
        raster_device="ragg",
    )
    assert "ragg::agg_tiff(" in ragg_tiff
    assert "grDevices::tiff(" in ragg_tiff

    # 5. Invalid extension or invalid device choice raises ValueError
    with pytest.raises(ValueError):
        r_device_open("out.bmp", width_in=4.0, height_in=3.0, dpi=300)
    with pytest.raises(ValueError):
        r_device_open("out.svg", width_in=4.0, height_in=3.0, dpi=300, svg_device="bogus")
    with pytest.raises(ValueError):
        r_device_open("out.pdf", width_in=4.0, height_in=3.0, dpi=300, pdf_device="bogus")
    with pytest.raises(ValueError):
        r_device_open("out.png", width_in=4.0, height_in=3.0, dpi=300, raster_device="bogus")


def test_r_load_scifig_theme_explicit_and_env() -> None:
    snippet_env = r_load_scifig_theme()
    assert "SCIFIG_THEME_R" in snippet_env
    assert "SCIFIG_TOKENS_PATH" in snippet_env
    assert "scifig_load_tokens" in snippet_env

    snippet_explicit = r_load_scifig_theme(
        theme_path="/tmp/scifig_theme.R",
        tokens_path="/tmp/style-tokens.json",
    )
    assert '"/tmp/scifig_theme.R"' in snippet_explicit
    assert '"/tmp/style-tokens.json"' in snippet_explicit
    assert "source(" in snippet_explicit


def test_existing_r_adapters_mocked_dependencies_and_execution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mat = tmp_path / "expr.tsv"
    mat.write_text("gene\tS1\tS2\nTP53\t1.0\t2.5\n", encoding="utf-8")
    spec = {
        "schema_version": 1,
        "renderer_id": "complexheatmap",
        "figure_type": "complex-heatmap",
        "inputs": {"matrix": str(mat)},
        "output": {"path": str(tmp_path / "hm.pdf"), "width_in": 6.0, "height_in": 4.0, "dpi": 300},
        "options": {},
    }
    plan = plan_adapter(spec, tmp_path / "plan")

    # Missing Rscript -> warning in dependency_findings & RuntimeError in execute_adapter_plan
    monkeypatch.setattr("scifig.adapters.base.shutil.which", lambda _name: None)
    findings = dependency_findings(plan)
    assert any(f["dependency"] == "Rscript" and f["severity"] == "warning" for f in findings)
    with pytest.raises(RuntimeError, match="executable:Rscript"):
        execute_adapter_plan(plan)

    # Present Rscript + non-zero exit propagates stderr cleanly
    monkeypatch.setattr("scifig.adapters.base.shutil.which", lambda _name: "/usr/bin/Rscript")
    monkeypatch.setattr(
        "scifig.adapters.base.subprocess.run",
        lambda *_a, **_kw: SimpleNamespace(returncode=1, stdout="", stderr="Missing R package: ComplexHeatmap"),
    )
    with pytest.raises(RuntimeError, match="Missing R package: ComplexHeatmap"):
        execute_adapter_plan(plan)

    # Present Rscript + rc=0 succeeds
    monkeypatch.setattr(
        "scifig.adapters.base.subprocess.run",
        lambda *_a, **_kw: SimpleNamespace(returncode=0, stdout="rendered", stderr=""),
    )
    result = execute_adapter_plan(plan)
    assert result["executed"] is True
    assert result["returncode"] == 0


@pytest.mark.requires_r("ggplot2", "svglite", "ragg", "jsonlite")
def test_live_r_utils_generated_code_executes_cleanly(tmp_path: Path) -> None:
    tokens = resolve_style_tokens(purpose="manuscript", domain_profile="biomedical")
    ctx = write_r_context(tokens, tmp_path / "ctx")
    out_svg = tmp_path / "dev_test.svg"
    out_pdf = tmp_path / "dev_test.pdf"
    out_png = tmp_path / "dev_test.png"

    meta_expr = r_literal({"log2-fc": 2.0, "for": "ok", "valid_key": [1, 2, 3]})
    script = tmp_path / "test_r_utils.R"
    script.write_text(
        "\n".join(
            [
                r_load_scifig_theme(theme_path=ctx["theme_path"], tokens_path=ctx["tokens_path"]),
                f"meta <- {meta_expr}",
                'stopifnot(meta[["log2-fc"]] == 2.0, meta[["for"]] == "ok")',
                'p <- ggplot2::ggplot(data.frame(x = 1:3, y = c(2, 4, 3)), ggplot2::aes(x, y)) + ggplot2::geom_line() + theme_scifig(scifig_tokens)',
                r_device_open(out_svg, width_in=4.0, height_in=3.0, dpi=300, svg_device="svglite", system_font="Liberation Sans"),
                "print(p)",
                "dev.off()",
                r_device_open(out_pdf, width_in=4.0, height_in=3.0, dpi=300, pdf_device="cairo_pdf", system_font="Liberation Sans"),
                "print(p)",
                "dev.off()",
                r_device_open(out_png, width_in=4.0, height_in=3.0, dpi=150, raster_device="ragg", transparent=True),
                "print(p)",
                "dev.off()",
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    proc = subprocess.run(
        ["Rscript", "--vanilla", str(script)],
        cwd=str(tmp_path),
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert out_svg.is_file() and out_svg.stat().st_size > 100
    assert out_pdf.is_file() and out_pdf.stat().st_size > 100
    assert out_png.is_file() and out_png.stat().st_size > 100
    assert not (tmp_path / "Rplots.pdf").exists()
