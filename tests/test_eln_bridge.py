from __future__ import annotations

import json
from pathlib import Path

import yaml

from scifig.contract import canonical_contract_sha256, new_contract, save_contract
from scifig.figure_set import build_figure_set, write_figure_set
from scifig.main_cli import main as main_cli
from scifig.manifest import (
    build_figure_manifest,
    export_eln_provenance_entries,
    write_manifest,
)
from scifig.palette import (
    bind_palette_to_contract,
    freeze_paper_palette,
    load_paper_palette,
)
from scifig.qc import sha256_file


def _setup_fixture_project(tmp_path: Path) -> dict[str, Path]:
    palette_path = tmp_path / ".scifig" / "paper-palette.yaml"
    palette_path.parent.mkdir(parents=True, exist_ok=True)
    palette_path.write_text(
        yaml.safe_dump(
            {
                "schema_version": 1,
                "palette_id": "study-rdbu-v1",
                "paper_id": "onco-paper",
                "status": "draft",
                "semantic": {"high": "#D73027", "low": "#313695"},
                "chart_roles": {"primary": "high"},
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    freeze_paper_palette(palette_path)
    palette = load_paper_palette(palette_path)

    data_file = tmp_path / "data" / "fig1.tsv"
    data_file.parent.mkdir(parents=True, exist_ok=True)
    data_file.write_text("group\tvalue\nA\t1.25\nB\t2.50\n", encoding="utf-8")

    code_file = tmp_path / "scripts" / "fig1.py"
    code_file.parent.mkdir(parents=True, exist_ok=True)
    code_file.write_text("# render fig1\n", encoding="utf-8")

    out_pdf = tmp_path / "results" / "fig1.pdf"
    out_png = tmp_path / "results" / "fig1.png"
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    out_pdf.write_bytes(b"%PDF-1.4\n%fig1\n")
    out_png.write_bytes(b"\x89PNG\r\n\x1a\nfig1-bytes")

    fig1_dir = tmp_path / ".scifig" / "figures" / "fig1"
    c1 = new_contract(
        "fig1",
        purpose="manuscript",
        claim="Cohort response separates cleanly by biomarker class",
        figure_type="roc",
    )
    c1["target"]["journal"] = "Nature Medicine"
    c1["target"]["journal_profile_status"] = "verified"
    c1 = bind_palette_to_contract(
        palette, c1, palette_reference=".scifig/paper-palette.yaml"
    )
    c1_path = save_contract(c1, fig1_dir / "contract.yaml")

    m1 = build_figure_manifest(
        c1_path,
        renderer_id="matplotlib",
        input_files=[data_file],
        code_files=[code_file],
        output_files=[out_pdf, out_png],
        palette_path=palette_path,
        project_root=tmp_path,
        command="python scripts/fig1.py --token-should-not-leak",
    )
    m1_path = write_manifest(m1, fig1_dir / "manifest.json")

    audit_path = fig1_dir / "audit.json"
    audit_path.write_text(
        json.dumps(
            {
                "strict": True,
                "summary": {"errors": 0, "warnings": 0, "info": 0, "total": 0},
                "journal_compliance": {
                    "journal": "Nature Medicine",
                    "status": "verified",
                    "findings": [],
                },
                "reports": [],
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    out_fig2 = tmp_path / "results" / "fig2.svg"
    out_fig2.write_text("<svg viewBox='0 0 10 10'/>", encoding="utf-8")
    fig2_dir = tmp_path / ".scifig" / "figures" / "fig2"
    c2 = new_contract(
        "fig2",
        purpose="slides",
        claim="Summary workflow overview",
        figure_type="diagram",
    )
    c2_path = save_contract(c2, fig2_dir / "contract.yaml")

    figset = build_figure_set(
        "paper-main",
        [
            c1_path.relative_to(tmp_path),
            c2_path.relative_to(tmp_path),
        ],
        purpose="manuscript",
        outputs={
            "fig1": ["results/fig1.pdf", "results/fig1.png"],
            "fig2": ["results/fig2.svg"],
        },
    )
    # build_figure_set expects paths resolvable from cwd; rewrite contracts relative to root
    figset_path = write_figure_set(
        figset, tmp_path / ".scifig" / "figure-set.json"
    )

    return {
        "palette": palette_path,
        "data": data_file,
        "code": code_file,
        "out_pdf": out_pdf,
        "out_png": out_png,
        "out_fig2": out_fig2,
        "c1": c1_path,
        "m1": m1_path,
        "audit1": audit_path,
        "c2": c2_path,
        "figset": figset_path,
    }


def _setup_project_safe(tmp_path: Path, monkeypatch) -> dict[str, Path]:
    monkeypatch.chdir(tmp_path)
    return _setup_fixture_project(tmp_path)


def test_export_eln_provenance_entries_end_to_end(tmp_path: Path, monkeypatch):
    fx = _setup_project_safe(tmp_path, monkeypatch)
    out_path = tmp_path / "provenance" / "eln-figure-provenance.json"

    first = export_eln_provenance_entries(
        fx["figset"], root=tmp_path, out_path=out_path
    )
    assert out_path.is_file()
    raw_first = out_path.read_text(encoding="utf-8")
    assert json.loads(raw_first) == first
    assert not list(out_path.parent.glob("*.tmp"))

    # Deterministic across repeated invocations
    second = export_eln_provenance_entries(
        fx["figset"], root=tmp_path, out_path=out_path
    )
    assert out_path.read_text(encoding="utf-8") == raw_first
    assert second == first

    # Privacy-safe: no raw command leak or absolute tmp_path prefix inside serialized JSON
    assert "token-should-not-leak" not in raw_first
    assert str(tmp_path.resolve()) not in raw_first

    assert first["set_id"] == "paper-main"
    assert first["summary"]["figure_count"] == 2
    assert first["summary"]["verified_figures"] == 1
    assert first["summary"]["drifted_figures"] == 0
    assert first["summary"]["missing_figures"] == 0

    by_id = {entry["figure_id"]: entry for entry in first["figures"]}
    fig1 = by_id["fig1"]
    assert fig1["purpose"] == "manuscript"
    assert fig1["target_journal"] == "Nature Medicine"
    assert fig1["journal_profile_status"] == "verified"
    assert fig1["contract_sha256"] == canonical_contract_sha256(
        yaml.safe_load(fx["c1"].read_text(encoding="utf-8"))
    )
    assert len(fig1["paper_palette_sha256"]) == 64
    assert fig1["inputs"] == [
        {
            "path": "data/fig1.tsv",
            "sha256": sha256_file(fx["data"]),
            "bytes": fx["data"].stat().st_size,
        }
    ]
    assert fig1["code"] == [
        {
            "path": "scripts/fig1.py",
            "sha256": sha256_file(fx["code"]),
            "bytes": fx["code"].stat().st_size,
        }
    ]
    outputs_by_path = {item["path"]: item for item in fig1["outputs"]}
    assert outputs_by_path["results/fig1.pdf"] == {
        "path": "results/fig1.pdf",
        "sha256": sha256_file(fx["out_pdf"]),
        "bytes": fx["out_pdf"].stat().st_size,
    }
    assert outputs_by_path["results/fig1.png"]["sha256"] == sha256_file(
        fx["out_png"]
    )
    assert fig1["audit_summary"]["strict"] is True
    assert fig1["audit_summary"]["summary"]["errors"] == 0
    assert fig1["audit_summary"]["journal_compliance"]["journal"] == "Nature Medicine"
    assert fig1["drift"] == []
    assert fig1["status"] == "VERIFIED"

    fig2 = by_id["fig2"]
    assert fig2["purpose"] == "slides"
    assert fig2["audit_summary"] is None
    assert fig2["inputs"] == []
    assert fig2["code"] == []
    assert fig2["outputs"] == [
        {
            "path": "results/fig2.svg",
            "sha256": sha256_file(fx["out_fig2"]),
            "bytes": fx["out_fig2"].stat().st_size,
        }
    ]
    assert fig2["status"] == "PARTIAL"

    # Ledger-ready flat artifacts list
    artifact_paths = {item["path"] for item in first["artifacts"]}
    assert {
        "data/fig1.tsv",
        "scripts/fig1.py",
        "results/fig1.pdf",
        "results/fig1.png",
        "results/fig2.svg",
    }.issubset(artifact_paths)


def test_export_eln_provenance_detects_drift_and_missing_files(
    tmp_path: Path, monkeypatch
):
    fx = _setup_project_safe(tmp_path, monkeypatch)

    # Introduce output hash drift and missing input on fig1, and missing output on fig2
    fx["out_pdf"].write_bytes(b"%PDF-1.4\n%mutated-output\n")
    fx["data"].unlink()
    fx["c2"].unlink()
    fx["out_fig2"].unlink()

    # Run from a different cwd than root to verify no host path leakage
    monkeypatch.chdir(tmp_path.parent)
    payload = export_eln_provenance_entries(fx["figset"], root=tmp_path)
    assert str(tmp_path.parent.resolve()) not in json.dumps(payload)
    by_id = {entry["figure_id"]: entry for entry in payload["figures"]}

    fig1 = by_id["fig1"]
    assert fig1["status"] == "DRIFTED"
    assert any("hash drift" in reason for reason in fig1["drift"])
    assert any("missing" in reason for reason in fig1["drift"])

    pdf_rec = next(r for r in fig1["outputs"] if r["path"] == "results/fig1.pdf")
    assert pdf_rec["sha256"] == sha256_file(fx["out_pdf"])
    assert pdf_rec["drifted"] is True

    in_rec = next(r for r in fig1["inputs"] if r["path"] == "data/fig1.tsv")
    assert in_rec["missing"] is True
    assert in_rec["sha256"] is None

    fig2 = by_id["fig2"]
    assert fig2["status"] == "MISSING"
    assert fig2["contract_sha256"] is None
    assert any("contract missing" in reason for reason in fig2["drift"])

    assert payload["summary"]["drifted_figures"] == 1
    assert payload["summary"]["missing_figures"] == 1


def test_cli_set_eln_export_end_to_end(tmp_path: Path, monkeypatch, capsys):
    fx = _setup_project_safe(tmp_path, monkeypatch)
    custom_out = tmp_path / "custom" / "eln.json"

    rc = main_cli(
        [
            "set",
            "eln-export",
            str(fx["figset"]),
            "--root",
            str(tmp_path),
            "--out",
            str(custom_out),
        ]
    )
    assert rc == 0
    stdout_payload = json.loads(capsys.readouterr().out)
    assert stdout_payload["set_id"] == "paper-main"
    assert custom_out.is_file()
    disk_payload = json.loads(custom_out.read_text(encoding="utf-8"))
    assert len(disk_payload["figures"]) == 2
    assert disk_payload["figures"][0]["figure_id"] == "fig1"

    # Default --out should land inside --root/.scifig/eln-figure-provenance.json
    rc_default = main_cli(
        ["set", "eln-export", str(fx["figset"]), "--root", str(tmp_path)]
    )
    assert rc_default == 0
    _ = capsys.readouterr()
    default_out = tmp_path / ".scifig" / "eln-figure-provenance.json"
    assert default_out.is_file()
