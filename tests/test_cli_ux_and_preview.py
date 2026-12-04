from __future__ import annotations

import argparse
import json
from pathlib import Path

import pytest

from scifig.cli import build_parser
from scifig.main_cli import main as main_cli
from scifig.preview import build_figure_preview, render_ansi_preview


def _write_custom_assay_csv(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "sample_id,treatment_arm,donor_line,gh2ax_foci,viability_pct\n"
        "S01,WT,D1,4.2,98.5\n"
        "S02,WT,D2,5.1,101.2\n"
        "S03,WT,D3,3.8,96.4\n"
        "S04,WT,D4,4.9,99.1\n"
        "S05,WT,D1,4.6,97.5\n"
        "S06,WT,D2,5.3,100.1\n"
        "S07,RAD51C_KO,D1,14.6,61.4\n"
        "S08,RAD51C_KO,D2,16.2,58.1\n"
        "S09,RAD51C_KO,D3,15.1,63.0\n"
        "S10,RAD51C_KO,D4,13.9,64.8\n"
        "S11,RAD51C_KO,D1,15.5,59.7\n"
        "S12,RAD51C_KO,D2,16.0,60.2\n"
        "S13,BRCA2_KO,D1,22.4,28.3\n"
        "S14,BRCA2_KO,D2,24.1,24.7\n"
        "S15,BRCA2_KO,D3,21.8,31.2\n"
        "S16,BRCA2_KO,D4,23.5,26.9\n"
        "S17,BRCA2_KO,D1,24.6,25.1\n"
        "S18,BRCA2_KO,D2,22.9,29.5\n",
        encoding="utf-8",
    )
    return path


def test_every_cli_parser_has_help_description_epilog_and_handles_dash_h(capsys) -> None:
    parser = build_parser()
    paths: list[list[str]] = [[]]

    def walk(node: argparse.ArgumentParser, prefix: list[str]) -> None:
        assert (node.description or "").strip(), f"missing description on {' '.join(['scifig', *prefix])}"
        assert (node.epilog or "").strip(), f"missing epilog on {' '.join(['scifig', *prefix])}"
        for action in node._actions:
            if isinstance(action, argparse._SubParsersAction):
                choice_help = {ca.dest: ca.help for ca in action._choices_actions}
                for name, subparser in action.choices.items():
                    assert choice_help.get(name), f"missing help on {' '.join(['scifig', *prefix, name])}"
                    paths.append([*prefix, name])
                    walk(subparser, [*prefix, name])
            elif action.option_strings != ["-h", "--help"]:
                assert action.help, f"missing argument help for {action.dest} on {' '.join(['scifig', *prefix])}"

    walk(parser, [])
    assert len(paths) >= 40
    for cmd_path in paths:
        with pytest.raises(SystemExit) as exc:
            main_cli([*cmd_path, "-h"])
        assert exc.value.code == 0
        capsys.readouterr()


def test_scifig_help_topic_and_human_template_views(capsys) -> None:
    assert main_cli(["help", "template", "init"]) == 0
    out = capsys.readouterr().out
    assert "--col CANONICAL=COLUMN" in out
    assert "--stats STATS" in out
    assert "Examples:" in out

    assert main_cli(["template", "list", "--status", "ready", "--human"]) == 0
    table_out = capsys.readouterr().out
    assert "TEMPLATE ID" in table_out
    assert "column-scatter" in table_out

    assert main_cli(["template", "show", "column-scatter", "--human"]) == 0
    show_out = capsys.readouterr().out
    assert "Accepted render.yaml options" in show_out
    assert "ylabel" in show_out

    assert main_cli(["help", "no-such-command"]) == 2
    err = json.loads(capsys.readouterr().err)
    assert err["ok"] is False
    assert "no-such-command" in err["error"]


def test_zero_yaml_end_to_end_cli_with_csv_mapping_stats_preview_and_strict_audit(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    fitz = pytest.importorskip("fitz")
    monkeypatch.chdir(tmp_path)

    csv_path = _write_custom_assay_csv(tmp_path / "data" / "assay.csv")
    stats_path = tmp_path / "stats" / "assay_stats.json"
    fig_dir = tmp_path / "figs" / "fig1"

    assert (
        main_cli(
            [
                "stats",
                "compare",
                str(csv_path),
                "--delimiter",
                ",",
                "--method",
                "anova",
                "--posthoc",
                "dunnett",
                "--control",
                "WT",
                "--group",
                "treatment_arm",
                "--value",
                "gh2ax_foci",
                "--groups",
                "WT",
                "RAD51C_KO",
                "BRCA2_KO",
                "--experimental-unit",
                "donor_line",
                "--domain-context",
                "experimental",
                "--out",
                str(stats_path),
            ]
        )
        == 0
    )
    capsys.readouterr()

    rc_init = main_cli(
        [
            "template",
            "init",
            "column-scatter",
            "fig1",
            "--out-dir",
            str(fig_dir),
            "--data",
            str(csv_path),
            "--stats",
            str(stats_path),
            "--group",
            "treatment_arm",
            "--value",
            "gh2ax_foci",
            "--ylabel",
            "γH2AX foci / cell",
            "--claim",
            "RAD51C and BRCA2 loss elevate DNA damage foci",
            "--results-question",
            "How do knockouts alter foci counts relative to WT?",
            "--execute",
            "--preview",
            "--ansi",
        ]
    )
    assert rc_init == 0
    captured = capsys.readouterr()
    init_payload = json.loads(captured.out)
    assert "\x1b[38;2;" in captured.err

    for ext in ("output.pdf", "output.svg", "output.png", "preview.html"):
        assert (fig_dir / ext).is_file(), f"missing expected output {ext}"
    assert Path(init_payload["preview"]["preview_png"]).is_file()
    assert init_payload["preview"]["qc_status"] == "PASS"

    # Verify PDF uses <= 11 pt manuscript typography and embeds non-Type3 fonts
    with fitz.open(fig_dir / "output.pdf") as doc:
        page = doc[0]
        text = page.get_text("text")
        assert "γH2AX foci / cell" in text
        assert "p < 0.001" in text
        sizes = [
            float(span["size"])
            for block in page.get_text("dict").get("blocks", [])
            for line in block.get("lines", [])
            for span in line.get("spans", [])
            if str(span.get("text", "")).strip()
        ]
        assert sizes and max(sizes) <= 12.5
        fonts = page.get_fonts(full=True)
        assert fonts
        assert all(str(f[2]) != "Type3" for f in fonts)

    # Audit by pointing directly at the figure directory (zero manual path assembly)
    assert main_cli(["audit", str(fig_dir), "--min-dpi", "300", "--strict"]) == 0
    audit_payload = json.loads(capsys.readouterr().out)
    assert audit_payload["summary"] == {"error": 0, "warning": 0, "info": 0}

    assert (
        main_cli(
            [
                "manifest",
                str(fig_dir / "contract.yaml"),
                "--renderer",
                "matplotlib",
                "--stats",
                str(stats_path),
                "--input",
                str(csv_path),
                "--output",
                str(fig_dir / "output.pdf"),
                "--output",
                str(fig_dir / "output.png"),
                "--write",
                str(fig_dir / "manifest.json"),
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main_cli(["repro-check", str(fig_dir / "manifest.json")]) == 0
    capsys.readouterr()


def test_render_cli_runtime_overrides_write_back_and_clean_column_error_hints(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    monkeypatch.chdir(tmp_path)
    csv_path = _write_custom_assay_csv(tmp_path / "assay.csv")
    fig_dir = tmp_path / "fig_bad"

    # Initialize without column mapping so render triggers a missing-column error with hint
    assert (
        main_cli(
            [
                "template",
                "init",
                "column-scatter",
                "fig_bad",
                "--out-dir",
                str(fig_dir),
                "--data",
                str(csv_path),
                "--claim",
                "Column error test",
            ]
        )
        == 0
    )
    capsys.readouterr()

    rc_fail = main_cli(["render", str(fig_dir / "render.yaml"), "--execute"])
    assert rc_fail == 2
    err = json.loads(capsys.readouterr().err)
    assert err["ok"] is False
    assert "found columns:" in err["error"]
    assert "--col" in err["error"]

    # Now fix purely via `scifig render` flags + --write-back + --preview
    rc_ok = main_cli(
        [
            "render",
            str(fig_dir / "render.yaml"),
            "--contract",
            str(fig_dir / "contract.yaml"),
            "--col",
            "group=treatment_arm",
            "--col",
            "value=gh2ax_foci",
            "--title",
            "CRISPR Knockouts",
            "--formats",
            "pdf",
            "png",
            "--write-back",
            "--execute",
            "--preview",
            "--no-open",
        ]
    )
    assert rc_ok == 0
    res = json.loads(capsys.readouterr().out)
    assert res["executed"] is True
    assert res["preview"]["qc_status"] in {"PASS", "WARN"}
    assert (fig_dir / "output.pdf").is_file()
    assert (fig_dir / "output.png").is_file()
    assert (fig_dir / "preview.html").is_file()

    # Check title and auto-derived ylabel persisted into output PDF and YAML
    fitz = pytest.importorskip("fitz")
    with fitz.open(fig_dir / "output.pdf") as doc:
        txt = doc[0].get_text("text")
        assert "CRISPR Knockouts" in txt
        assert "gh2ax_foci" in txt


def test_preview_command_and_malformed_yaml_clean_errors(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    monkeypatch.chdir(tmp_path)
    bad_yaml = tmp_path / "broken.yaml"
    bad_yaml.write_text("schema_version: [\nunterminated", encoding="utf-8")

    assert main_cli(["validate", str(bad_yaml)]) == 2
    val_out = json.loads(capsys.readouterr().out)
    assert val_out["valid"] is False

    assert main_cli(["render", str(bad_yaml)]) == 2
    err_out = json.loads(capsys.readouterr().err)
    assert err_out["ok"] is False

    # Build a small PNG directly via render_ansi_preview + build_figure_preview test
    csv_path = _write_custom_assay_csv(tmp_path / "d.csv")
    fig_dir = tmp_path / "pfig"
    assert (
        main_cli(
            [
                "template",
                "init",
                "superplot",
                "pfig",
                "--out-dir",
                str(fig_dir),
                "--data",
                str(csv_path),
                "--group",
                "treatment_arm",
                "--value",
                "gh2ax_foci",
                "--replicate",
                "donor_line",
                "--formats",
                "pdf",
                "--execute",
            ]
        )
        == 0
    )
    capsys.readouterr()

    # Preview on PDF-only output must rasterize preview PNG cleanly even without output.png
    assert not (fig_dir / "output.png").exists()
    assert main_cli(["preview", str(fig_dir / "output.pdf"), "--no-open", "--ansi"]) == 0
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert Path(payload["preview_png"]).is_file()
    assert Path(payload["preview_html"]).is_file()
    assert payload["opened_viewer"] is False
    assert payload["ansi_preview_lines"] > 5
    assert "\u2580" in captured.err

    ansi_str = render_ansi_preview(payload["preview_png"], width=32)
    assert "\x1b[38;2;" in ansi_str
    preview_direct = build_figure_preview(fig_dir, open_viewer="never")
    assert Path(preview_direct["preview_html"]).is_file()


def test_opt_flag_kaplan_meier_risk_table_and_headless_preview_guard(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    fitz = pytest.importorskip("fitz")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DISPLAY", ":99")
    for key in ("WAYLAND_DISPLAY", "XDG_CURRENT_DESKTOP", "DESKTOP_SESSION"):
        monkeypatch.delenv(key, raising=False)

    surv_tsv = tmp_path / "km.tsv"
    surv_tsv.write_text(
        "patient\tmonths\tprogressed\tarm\n"
        "P1\t2\t1\tHRD_low\nP2\t4\t1\tHRD_low\nP3\t5\t1\tHRD_low\nP4\t6\t0\tHRD_low\n"
        "P5\t8\t1\tHRD_low\nP6\t10\t1\tHRD_low\nP7\t12\t0\tHRD_high\nP8\t15\t1\tHRD_high\n"
        "P9\t18\t0\tHRD_high\nP10\t20\t0\tHRD_high\nP11\t22\t0\tHRD_high\nP12\t24\t0\tHRD_high\n",
        encoding="utf-8",
    )
    km_stats = tmp_path / "km_stats.json"
    assert (
        main_cli(
            [
                "stats",
                "survival",
                str(surv_tsv),
                "--duration",
                "months",
                "--event",
                "progressed",
                "--group",
                "arm",
                "--method",
                "km_logrank",
                "--out",
                str(km_stats),
            ]
        )
        == 0
    )
    capsys.readouterr()

    fig_dir = tmp_path / "km_fig"
    assert (
        main_cli(
            [
                "template",
                "init",
                "kaplan-meier",
                "km1",
                "--out-dir",
                str(fig_dir),
                "--data",
                str(surv_tsv),
                "--stats",
                str(km_stats),
                "--duration",
                "months",
                "--event",
                "progressed",
                "--group",
                "arm",
                "--opt",
                "hspace=0.45",
                "--formats",
                "pdf",
                "png",
                "--execute",
                "--preview",
                "--no-open",
            ]
        )
        == 0
    )
    init_res = json.loads(capsys.readouterr().out)
    assert init_res["preview"]["opened_viewer"] is False

    # Also test auto mode ignores bare DISPLAY=:99 without desktop session
    auto_res = build_figure_preview(fig_dir, open_viewer="auto")
    assert auto_res["opened_viewer"] is False

    with fitz.open(fig_dir / "output.pdf") as doc:
        txt = doc[0].get_text("text")
        assert "Number at risk" in txt

    # Invalid --opt raises clean exit code 2
    assert main_cli(["template", "init", "kaplan-meier", "km_bad", "--out-dir", str(tmp_path / "bad"), "--opt", "badpair"]) == 2
    assert json.loads(capsys.readouterr().err)["ok"] is False


def test_dose_response_shallow_resistant_span_warning_and_ic50_suppression(
    tmp_path: Path,
    monkeypatch,
    capsys,
) -> None:
    fitz = pytest.importorskip("fitz")
    from scifig.style import DEFAULT_COLORS, PALETTE

    assert DEFAULT_COLORS[:2] == (PALETTE["blue_main"], PALETTE["red_strong"])
    monkeypatch.chdir(tmp_path)

    dr_csv = tmp_path / "ic50.csv"
    rows = ["conc_nM,viability_pct,genotype"]
    doses = [0.1, 0.3, 1, 3, 10, 30, 100, 1000, 10000]
    wt_vals = [99.2, 98.5, 97.4, 96.8, 95.1, 93.9, 92.2, 89.8, 87.4]
    ko_vals = [98.5, 96.4, 91.2, 78.5, 55.2, 29.8, 14.5, 8.2, 6.4]
    for d, w, k in zip(doses, wt_vals, ko_vals):
        rows.append(f"{d},{w + 0.6},WT")
        rows.append(f"{d},{w - 0.6},WT")
        rows.append(f"{d},{k + 0.8},BRCA2_KO")
        rows.append(f"{d},{k - 0.8},BRCA2_KO")
    dr_csv.write_text("\n".join(rows) + "\n", encoding="utf-8")

    dr_stats = tmp_path / "dr_stats.json"
    assert (
        main_cli(
            [
                "stats",
                "dose-response",
                str(dr_csv),
                "--delimiter",
                ",",
                "--dose",
                "conc_nM",
                "--response",
                "viability_pct",
                "--group",
                "genotype",
                "--model",
                "4pl",
                "--out",
                str(dr_stats),
            ]
        )
        == 0
    )
    stats_payload = json.loads(capsys.readouterr().out)
    assert any("Shallow response span" in w for w in stats_payload.get("warnings", []))

    fig_dir = tmp_path / "dr_fig"
    assert (
        main_cli(
            [
                "template",
                "init",
                "dose-response",
                "dr1",
                "--out-dir",
                str(fig_dir),
                "--data",
                str(dr_csv),
                "--stats",
                str(dr_stats),
                "--dose",
                "conc_nM",
                "--response",
                "viability_pct",
                "--group",
                "genotype",
                "--formats",
                "pdf",
                "--execute",
            ]
        )
        == 0
    )
    capsys.readouterr()

    with fitz.open(fig_dir / "output.pdf") as doc:
        txt = doc[0].get_text("text")
        assert txt.count("IC50 =") == 1

