"""TDD tests for scifig.tokens, JournalSpec, PaperPalette, and cross-backend bridges."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import matplotlib as mpl
import pytest
import yaml
from jsonschema import Draft202012Validator

from scifig import export, fignimble_runner, style
from scifig.journal import (
    JournalSpec,
    load_journal_spec,
    new_journal_profile,
    validate_journal_profile,
    write_journal_profile,
)
from scifig.palette import (
    PaperPalette,
    canonical_palette_sha256,
    load_paper_palette,
)
from scifig.resource_loader import resource_json
from scifig.tokens import (
    DEFAULT_ARIAL_TTFS,
    DOMAIN_FORBIDDEN_RC_KEYS,
    TYPOGRAPHY_RC_KEYS,
    StyleTokens,
    load_style_tokens,
    resolve_sans_font,
    resolve_style_tokens,
    to_matplotlib_rc,
    to_nf_metro_theme_yaml,
    tokens_to_dict,
    write_style_tokens,
)


def test_tokens_module_has_zero_top_level_matplotlib_import() -> None:
    import ast
    import scifig.tokens as tokens_mod

    # 1. Static AST guarantee: tokens.py never imports matplotlib anywhere
    tokens_file = Path(tokens_mod.__file__).resolve()
    tree = ast.parse(tokens_file.read_text(encoding="utf-8"), filename=str(tokens_file))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("matplotlib"), f"Forbidden import {alias.name}"
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("matplotlib"), f"Forbidden from-import {node.module}"

    # 2. Isolated runtime guarantee: importing scifig.tokens and running core resolvers/bridges
    #    loads zero matplotlib modules (bypassing scifig/__init__.py eager exports).
    pkg_dir = str(tokens_file.parent)
    code = (
        "import sys, types; "
        f"pkg = types.ModuleType('scifig'); pkg.__path__ = [{pkg_dir!r}]; "
        "sys.modules['scifig'] = pkg; "
        "import scifig.tokens as tok; "
        "t = tok.resolve_style_tokens(); "
        "tok.to_matplotlib_rc(t); "
        "tok.to_nf_metro_theme_yaml(t); "
        "loaded = [m for m in sys.modules if m == 'matplotlib' or m.startswith('matplotlib.')]; "
        "assert not loaded, f'matplotlib loaded: {loaded}'"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_single_source_of_truth_forbidden_rc_keys_and_arial_ttfs() -> None:
    assert DOMAIN_FORBIDDEN_RC_KEYS is style._DOMAIN_FORBIDDEN_RC_KEYS
    assert DOMAIN_FORBIDDEN_RC_KEYS is fignimble_runner.DOMAIN_FORBIDDEN_RC_KEYS
    assert TYPOGRAPHY_RC_KEYS is fignimble_runner.TYPOGRAPHY_RC_KEYS
    assert TYPOGRAPHY_RC_KEYS.issubset(DOMAIN_FORBIDDEN_RC_KEYS)
    assert DEFAULT_ARIAL_TTFS == export.DEFAULT_ARIAL_TTFS


def test_resolve_sans_font_present_and_missing_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resolved = resolve_sans_font()
    assert isinstance(resolved, dict)
    assert "family" in resolved
    assert "regular" in resolved and "bold" in resolved and "italic" in resolved
    assert "font_dirs" in resolved and isinstance(resolved["font_dirs"], list)
    assert "metric_compatible_arial" in resolved
    if resolved["regular"] is not None:
        assert Path(resolved["regular"]).is_file()
        assert resolved["font_dirs"]
        assert resolved["family"] in {"Arial", "Liberation Sans"}
        assert resolved["metric_compatible_arial"] is True

    # Simulate an environment with zero Arial/Liberation TTFs installed
    monkeypatch.setattr("scifig.tokens.os.path.exists", lambda _p: False)
    missing = resolve_sans_font()
    assert missing["regular"] is None
    assert missing["bold"] is None
    assert missing["italic"] is None
    assert missing["font_dirs"] == []
    assert missing["metric_compatible_arial"] is False
    assert missing["family"]


def test_journal_spec_and_load_journal_spec_backward_compat(tmp_path: Path) -> None:
    est_dict = new_journal_profile("Nature Medicine")
    est_path = write_journal_profile(est_dict, tmp_path / "natmed-est.json")
    est_spec = load_journal_spec(est_path)
    assert isinstance(est_spec, JournalSpec)
    assert est_spec.journal == "Nature Medicine"
    assert est_spec.is_verified is False
    assert est_spec.to_dict()["journal"] == "Nature Medicine"
    assert validate_journal_profile(est_spec.to_dict()) == []

    ver_dict = {
        "schema_version": 1,
        "journal": "npj Genomic Medicine",
        "status": "verified",
        "accessed_at": "2026-12-06",
        "sources": ["https://www.nature.com/npjgenmed/authors/submission-guidelines"],
        "requirements": {
            "font": "Arial",
            "font_size": 7.5,
            "min_font": 5.5,
            "linewidth": 0.6,
            "widths": {"single": 88, "double": 180},
            "dpi": {"photo": 300, "combination": 600, "line": 1200},
        },
        "notes": ["Verified directly."],
    }
    ver_path = write_journal_profile(ver_dict, tmp_path / "npj-ver.json")
    ver_spec = load_journal_spec(ver_path)
    assert ver_spec.is_verified is True
    assert ver_spec.requirements["font_size"] == 7.5
    assert ver_spec.sources == ("https://www.nature.com/npjgenmed/authors/submission-guidelines",)

    # Invalid verified profile fails validation in load_journal_spec
    bad_path = tmp_path / "bad-ver.json"
    bad_path.write_text(
        json.dumps({"schema_version": 1, "journal": "X", "status": "verified"}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="invalid journal profile"):
        load_journal_spec(bad_path)


def test_paper_palette_dataclass_and_dict_compat(tmp_path: Path) -> None:
    payload = {
        "schema_version": 1,
        "palette_id": "study-v1",
        "paper_id": "paper-01",
        "status": "frozen",
        "semantic": {
            "primary": "#0f4d92",
            "comparator": "#b64342",
            "neutral": "#64748b",
        },
        "chart_roles": {"control": "neutral", "treated": "primary"},
    }
    pal_path = tmp_path / "paper-palette.yaml"
    pal_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")

    # Existing dict API still returns a plain dict
    loaded_dict = load_paper_palette(pal_path)
    assert type(loaded_dict) is dict

    # PaperPalette wrapper
    pp = PaperPalette.load(pal_path)
    assert isinstance(pp, PaperPalette)
    assert pp.is_frozen is True
    assert pp.palette_id == "study-v1"
    assert pp.sha256 == canonical_palette_sha256(loaded_dict)
    assert pp.color("primary") == "#0F4D92"
    assert pp.color("treated") == "#0F4D92"
    assert pp.color("control") == "#64748B"
    assert pp.discrete_cycle() == ("#0F4D92", "#B64342", "#64748B")
    with pytest.raises(KeyError):
        pp.color("nonexistent_role")


def test_resolve_style_tokens_7_layer_precedence_and_domain_non_locking(
    tmp_path: Path,
) -> None:
    # Adversarial domain profile trying to hijack dimensions, typography, transparency, and colors
    adversarial_domain = {
        "profile_id": "adversarial-domain-v1",
        "axes": {
            "top_spine": False,
            "right_spine": False,
            "tick_direction": "out",
            "tick_major_size_pt": 4.2,
            "legend_frame": False,
        },
        "errorbar": {"capsize_pt": 3.5},
        "canvas": {"width_mm": 999.0, "height_mm": 999.0},
        "geometry": {"width_mm": 999.0, "height_mm": 999.0},
        "typography": {"base_pt": 42.0, "resolved_family": "Comic Sans MS"},
        "palette": {"primary": "#FF00FF"},
        "colors": {"semantic": {"primary": "#FF00FF"}},
        "export": {"transparent": False, "dpi": 72},
        "rc_defaults": {
            "xtick.direction": "out",
            "errorbar.capsize": 3.5,
            "font.size": 42.0,
            "figure.figsize": [20, 20],
            "axes.prop_cycle": "forbidden",
            "axes.linewidth": 9.0,
            "savefig.transparent": False,
        },
    }

    verified_profile = JournalSpec(
        journal="npj Genomic Medicine",
        status="verified",
        accessed_at="2026-12-06",
        sources=("https://www.nature.com/npjgenmed/authors",),
        requirements={
            "font": "Arial",
            "font_size": 7.5,
            "min_font": 5.5,
            "linewidth": 0.65,
            "widths": {"single": 86.0, "double": 176.0},
            "dpi": {"photo": 300, "combination": 600, "line": 1200},
            "labels": {"case": "lower", "weight": "bold", "size": 9.5, "format": "{}"},
        },
    )

    palette = PaperPalette.from_dict(
        {
            "schema_version": 1,
            "palette_id": "cohort-v2",
            "paper_id": "paper-2",
            "status": "frozen",
            "semantic": {
                "primary": "#0F6E6E",
                "secondary": "#B84A39",
                "accent": "#5B4B8A",
                "neutral": "#64748B",
            },
        }
    )

    tokens = resolve_style_tokens(
        purpose="manuscript",
        domain_profile=adversarial_domain,
        journal="npj-genomic-medicine",  # Layer 4: double=180, font_size=8, min_font=5
        journal_profile=verified_profile,  # Layer 5: double=176, font_size=7.5, min_font=5.5
        palette=palette,  # Layer 6: semantic colors override house
        column="double",
        transparent=True,
        overrides={
            "axes": {"tick_direction": "in"},
            "typography": {"annotation_pt": 6.2},
            "rc": {"errorbar.capsize": 2.0},
        },
    )

    assert isinstance(tokens, StyleTokens)
    # Layer 5 verified journal beat Layer 4 preset & blocked adversarial domain geometry/typography
    assert tokens.geometry["width_mm"] == pytest.approx(176.0)
    assert tokens.geometry["width_pt"] == pytest.approx(176.0 * 72.0 / 25.4)
    assert tokens.geometry["width_in"] == pytest.approx(176.0 / 25.4)
    assert tokens.typography["base_pt"] == pytest.approx(7.5)
    assert tokens.typography["min_font_pt"] == pytest.approx(5.5)
    assert tokens.typography["panel_label_pt"] == pytest.approx(9.5)
    assert tokens.strokes["axis_pt"] == pytest.approx(0.65)
    # Layer 6 paper palette won over house & adversarial domain
    assert tokens.colors["semantic"]["primary"] == "#0F6E6E"
    assert tokens.colors["discrete_cycle"][0] == "#0F6E6E"
    assert tokens.provenance["palette_id"] == "cohort-v2"
    assert tokens.provenance["palette_sha256"] == palette.sha256
    # Layer 2 safe domain rule persisted where not overridden
    assert tokens.axes["top_spine"] is False
    assert tokens.axes["right_spine"] is False
    assert tokens.axes["tick_length_pt"] == pytest.approx(4.2)
    # Layer 7 overrides beat domain and journal
    assert tokens.axes["tick_direction"] == "in"
    assert tokens.typography["annotation_pt"] == pytest.approx(6.2)
    assert tokens.export["transparent"] is True
    # Forbidden domain keys were stripped and recorded
    stripped = set(tokens.diagnostics["stripped_domain_keys"])
    assert {"font.size", "figure.figsize", "axes.prop_cycle", "axes.linewidth"}.issubset(stripped)
    assert {"canvas", "geometry", "typography", "palette", "colors", "export"}.issubset(stripped)


def test_unverified_journal_profile_does_not_override_and_records_warning() -> None:
    est = new_journal_profile("Custom Journal")
    est["requirements"] = {"font_size": 14.0, "widths": {"double": 210.0}}
    tokens = resolve_style_tokens(
        purpose="manuscript",
        domain_profile="biomedical",
        journal="npj-genomic-medicine",
        journal_profile=est,
        column="single",
    )
    # Should keep npj single column (88 mm) and font_size=8, NOT apply unverified profile
    assert tokens.geometry["width_mm"] == pytest.approx(88.0)
    assert tokens.typography["base_pt"] == pytest.approx(8.0)
    assert any("estimated" in w.lower() for w in tokens.diagnostics["warnings"])


def test_medium_profiles_distinct_scales_and_explicit_dimensions() -> None:
    ms = resolve_style_tokens(purpose="manuscript", domain_profile="biomedical")
    sl = resolve_style_tokens(purpose="slides", domain_profile="biomedical")
    po = resolve_style_tokens(purpose="poster", domain_profile="biomedical")
    wb = resolve_style_tokens(purpose="web", domain_profile="biomedical")

    assert sl.typography["base_pt"] >= 20.0 > ms.typography["base_pt"]
    assert po.typography["base_pt"] > ms.typography["base_pt"]
    assert wb.export["dpi"] == 144
    assert sl.export["dpi"] == 200
    assert ms.export["dpi"] == 300

    custom = resolve_style_tokens(
        purpose="manuscript",
        journal="npj-genomic-medicine",
        width_mm=150.0,
        height_mm=95.0,
        transparent=False,
    )
    assert custom.geometry["width_mm"] == pytest.approx(150.0)
    assert custom.geometry["height_mm"] == pytest.approx(95.0)
    assert custom.export["transparent"] is False
    assert custom.export["background"] == "#FFFFFF"


def test_style_tokens_schema_validation_roundtrip_mpl_rc_and_nf_metro_yaml(
    tmp_path: Path,
) -> None:
    tokens = resolve_style_tokens(
        purpose="manuscript",
        domain_profile="biomedical",
        journal="npj-genomic-medicine",
        column="double",
        transparent=True,
    )
    payload = tokens_to_dict(tokens)
    schema = resource_json("style-tokens.schema.json")
    Draft202012Validator(schema).validate(payload)
    assert len(payload["tokens_sha256"]) == 64

    out_json = write_style_tokens(tokens, tmp_path / "style-tokens.json")
    assert out_json.is_file()
    reloaded = load_style_tokens(out_json)
    assert reloaded.tokens_sha256 == tokens.tokens_sha256
    assert reloaded.geometry == tokens.geometry

    # Matplotlib rcParams must be directly usable inside mpl.rc_context without error
    rc = to_matplotlib_rc(tokens)
    with mpl.rc_context(rc):
        assert mpl.rcParams["axes.spines.top"] is False
        assert mpl.rcParams["axes.spines.right"] is False
        assert mpl.rcParams["xtick.direction"] == "out"
        assert mpl.rcParams["pdf.fonttype"] == 42
        assert mpl.rcParams["svg.fonttype"] == "none"
        assert mpl.rcParams["savefig.transparent"] is True
        assert float(mpl.rcParams["font.size"]) == pytest.approx(tokens.typography["base_pt"])

    # nf-metro theme YAML generation + optional nf-metro ThemeLayer schema validation
    theme_path = tmp_path / "theme.yaml"
    yaml_text = to_nf_metro_theme_yaml(tokens, path=theme_path)
    assert theme_path.is_file()
    parsed = yaml.safe_load(yaml_text)
    assert parsed["section_stroke_width"] == 0
    assert parsed["light"]["section_fill"] == "none"
    assert parsed["light"]["line_colors"] == tokens.colors["discrete_cycle"]
    assert tokens.typography["resolved_family"] in parsed["label_font_family"]

    try:
        from nf_metro.themes import load_theme_file
    except ModuleNotFoundError:
        pass
    else:
        layer = load_theme_file(theme_path)
        assert layer.name


def test_explicit_rc_overrides_beat_all_lower_layers_and_survive_roundtrip(
    tmp_path: Path,
) -> None:
    tok = resolve_style_tokens(
        purpose="manuscript",
        domain_profile="biomedical",
        overrides={
            "rc": {
                "axes.grid": True,
                "axes.spines.top": True,
                "axes.spines.right": True,
                "legend.frameon": True,
                "xtick.major.size": 6.5,
                "text.color": "#333333",
                "font.size": 11.0,
            }
        },
    )
    assert tok.rc_overrides["axes.grid"] is True
    assert tok.rc_overrides["axes.spines.top"] is True
    assert "axes.grid" in tok.rc_defaults and tok.rc_defaults["axes.grid"] is False

    rc = to_matplotlib_rc(tok)
    with mpl.rc_context(rc):
        assert mpl.rcParams["axes.grid"] is True
        assert mpl.rcParams["axes.spines.top"] is True
        assert mpl.rcParams["axes.spines.right"] is True
        assert mpl.rcParams["legend.frameon"] is True
        assert float(mpl.rcParams["xtick.major.size"]) == pytest.approx(6.5)
        assert mpl.rcParams["text.color"] == "#333333"
        assert float(mpl.rcParams["font.size"]) == pytest.approx(11.0)

    # Roundtrip through JSON file preserves rc_overrides and schema validity
    tok_path = write_style_tokens(tok, tmp_path / "override-tokens.json")
    reloaded = load_style_tokens(tok_path)
    assert reloaded.tokens_sha256 == tok.tokens_sha256
    assert reloaded.rc_overrides == tok.rc_overrides

    rc_reloaded = to_matplotlib_rc(reloaded)
    assert rc_reloaded["axes.grid"] is True
    assert rc_reloaded["axes.spines.top"] is True
    assert rc_reloaded["legend.frameon"] is True
    assert float(rc_reloaded["xtick.major.size"]) == pytest.approx(6.5)
    assert rc_reloaded["text.color"] == "#333333"
    assert float(rc_reloaded["font.size"]) == pytest.approx(11.0)

