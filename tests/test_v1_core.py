from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pytest
import yaml

from scifig.cli import main
from scifig.contract import canonical_contract_sha256, load_contract, new_contract, save_contract
from scifig.export import finalize_figure
from scifig.layout import audit_alignment_manifest, write_geometry_manifest
from scifig.manifest import audit_figure_manifest, build_figure_manifest, package_figure, write_manifest
from scifig.palette import (
    audit_palette_contracts,
    audit_palette_lock,
    canonical_palette_sha256,
    freeze_paper_palette,
    thaw_paper_palette,
    validate_paper_palette,
)
from scifig.qc import audit_color_set, audit_pdf, audit_raster
from scifig.registry import route_renderer


def palette_payload():
    return {
        "schema_version": 1,
        "palette_id": "paper-v1",
        "paper_id": "paper-a",
        "status": "draft",
        "semantic": {"focal": "#0f4d92", "neutral": "#CFCECE"},
        "chart_roles": {"primary": "focal"},
    }


def test_palette_normalizes_case_before_hash():
    first = palette_payload()
    second = palette_payload()
    second["semantic"]["focal"] = "#0F4D92"
    assert canonical_palette_sha256(first) == canonical_palette_sha256(second)


def test_palette_chart_role_must_exist():
    payload = palette_payload()
    payload["chart_roles"]["bad"] = "missing"
    with pytest.raises(ValueError):
        validate_paper_palette(payload)


def test_palette_freeze_and_lock(tmp_path: Path):
    path = tmp_path / "palette.yaml"
    path.write_text(yaml.safe_dump(palette_payload(), sort_keys=False), encoding="utf-8")
    _, lock_path, lock = freeze_paper_palette(path)
    assert lock_path.is_file()
    assert len(lock["palette_sha256"]) == 64
    assert audit_palette_lock(path, lock_path) == []
    payload = yaml.safe_load(path.read_text())
    payload["semantic"]["focal"] = "#FFFFFF"
    path.write_text(yaml.safe_dump(payload, sort_keys=False))
    findings = audit_palette_lock(path, lock_path)
    assert any(item["severity"] == "warning" for item in findings)
    strict_findings = audit_palette_lock(path, lock_path, strict=True)
    assert any(item["severity"] == "error" for item in strict_findings)


def test_contract_roundtrip_and_hash(tmp_path: Path):
    payload = new_contract("fig1", purpose="manuscript", claim="Main result", figure_type="roc")
    path = save_contract(payload, tmp_path / "contract.yaml")
    loaded = load_contract(path)
    assert loaded["figure_id"] == "fig1"
    assert len(canonical_contract_sha256(loaded)) == 64


def test_renderer_routing():
    assert route_renderer("roc")["selected"]["id"] == "matplotlib"
    assert route_renderer("oncoprint")["selected"]["id"] == "complexheatmap"


def test_alignment_15pt_gate_and_exemption():
    payload = {
        "plot_boxes_pt": {"A": [10, 10, 100, 100], "B": [12, 10, 102, 100]},
        "alignment_groups": [{"id": "row1", "panels": ["A", "B"], "edges": ["left", "top"]}],
        "exemptions": [],
    }
    findings = audit_alignment_manifest(payload, tolerance_pt=1.5)
    assert any(item["edge"] == "left" for item in findings)
    assert all(item["severity"] == "warning" for item in findings)
    strict_findings = audit_alignment_manifest(payload, tolerance_pt=1.5, strict=True)
    assert any(item["severity"] == "error" for item in strict_findings)
    payload["exemptions"] = [{"group": "row1", "edge": "left", "reason": "intentional inset"}]
    assert audit_alignment_manifest(payload, tolerance_pt=1.5) == []


def test_raster_and_pdf_audits(tmp_path: Path):
    fig, ax = plt.subplots(figsize=(3, 2), dpi=100)
    ax.plot([0, 1], [0, 1])
    ax.set_xlabel("Time")
    ax.set_ylabel("Value")
    outputs = finalize_figure(fig, tmp_path / "figure", formats=["png", "pdf"], close=True)
    png = next(path for path in outputs if path.suffix == ".png")
    pdf = next(path for path in outputs if path.suffix == ".pdf")
    raster = audit_raster(png)
    assert raster["width_px"] == 900
    assert raster["height_px"] == 600
    assert not any(f["severity"] == "error" for f in raster["findings"])
    pdf_report = audit_pdf(pdf, require_embedded_fonts=False)
    assert pdf_report["page_count"] == 1
    assert pdf_report["extractable_text_chars"] > 0


def test_geometry_manifest(tmp_path: Path):
    fig, axes = plt.subplots(1, 2, figsize=(4, 2), dpi=100)
    path = write_geometry_manifest(
        fig,
        {"A": axes[0], "B": axes[1]},
        tmp_path / "geometry.json",
        alignment_groups=[{"id": "row", "panels": ["A", "B"], "edges": ["top"]}],
    )
    data = json.loads(path.read_text())
    assert set(data["plot_boxes_pt"]) == {"A", "B"}
    plt.close(fig)


def test_color_qc_reports_low_separation():
    report = audit_color_set({"a": "#111111", "b": "#121212"}, background="#FFFFFF")
    assert any(item["code"] == "low_color_separation" for item in report["findings"])


def test_cross_figure_palette_binding():
    palette = palette_payload()
    palette["status"] = "frozen"
    digest = canonical_palette_sha256(palette)
    contract = new_contract("fig1", purpose="manuscript", claim="x", figure_type="roc")
    contract["style"]["paper_palette_id"] = "paper-v1"
    contract["style"]["paper_palette_sha256"] = digest
    contract["style"]["semantic_colors"] = {"focal": "#0F4D92"}
    assert audit_palette_contracts(palette, [contract]) == []


def test_manifest_detects_drift_and_packages(tmp_path: Path):
    contract = new_contract("fig1", purpose="manuscript", claim="x", figure_type="roc")
    contract_path = save_contract(contract, tmp_path / "contract.yaml")
    data = tmp_path / "data.tsv"
    data.write_text("x\n1\n")
    code = tmp_path / "plot.py"
    code.write_text("print('x')\n")
    output = tmp_path / "figure.txt"
    output.write_text("rendered")
    manifest = build_figure_manifest(
        contract_path,
        renderer_id="matplotlib",
        input_files=[data], code_files=[code], output_files=[output],
        project_root=tmp_path,
    )
    manifest_path = write_manifest(manifest, tmp_path / "manifest.json")
    assert audit_figure_manifest(manifest, project_root=tmp_path) == []
    bundle = package_figure(contract_path, manifest_path, tmp_path / "bundle", project_root=tmp_path)
    assert (bundle / "outputs" / output.name).is_file()
    output.write_text("changed")
    assert audit_figure_manifest(manifest, project_root=tmp_path)


def test_cli_plan_validate_route(tmp_path: Path, capsys):
    contract = tmp_path / "contract.yaml"
    assert main(["plan", "f1", "--purpose", "manuscript", "--claim", "claim", "--figure-type", "roc", "--out", str(contract)]) == 0
    assert contract.is_file()
    assert main(["validate", str(contract)]) == 0
    assert main(["route", "roc"]) == 0
    output = capsys.readouterr().out
    assert "matplotlib" in output


def test_cli_route_contract_writeback(tmp_path: Path):
    contract = new_contract("f2", purpose="manuscript", claim="claim", figure_type="oncoprint")
    path = save_contract(contract, tmp_path / "contract.yaml")
    assert main(["route", "--contract", str(path), "--write-back"]) == 0
    updated = load_contract(path)
    assert updated["renderer"]["selected"] == "complexheatmap"


def test_cli_palette_bind_and_crosscheck(tmp_path: Path):
    palette = palette_payload()
    palette["status"] = "frozen"
    palette_path = tmp_path / "palette.yaml"
    palette_path.write_text(yaml.safe_dump(palette, sort_keys=False), encoding="utf-8")
    contract = new_contract("f3", purpose="manuscript", claim="claim", figure_type="roc")
    contract_path = save_contract(contract, tmp_path / "contract.yaml")
    assert main(["palette", "bind", str(palette_path), str(contract_path)]) == 0
    assert main(["palette", "cross-check", str(palette_path), str(contract_path)]) == 0


def test_palette_can_be_thawed_and_evolve(tmp_path: Path):
    path = tmp_path / "palette.yaml"
    path.write_text(yaml.safe_dump(palette_payload(), sort_keys=False), encoding="utf-8")
    _, lock_path, _ = freeze_paper_palette(path)
    thaw_paper_palette(path)
    payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert payload["status"] == "draft"
    payload["semantic"]["focal"] = "#3775BA"
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
    findings = audit_palette_lock(path, lock_path)
    assert findings
    assert not any(item["severity"] == "error" for item in findings)


def test_cross_figure_palette_drift_is_advisory_unless_strict():
    palette = palette_payload()
    palette["status"] = "frozen"
    contract = new_contract("fig-drift", purpose="manuscript", claim="x", figure_type="roc")
    contract["style"]["paper_palette_id"] = palette["palette_id"]
    contract["style"]["paper_palette_sha256"] = "0" * 64
    contract["style"]["semantic_colors"] = {"focal": "#3775BA"}
    findings = audit_palette_contracts(palette, [contract])
    assert findings and not any(item["severity"] == "error" for item in findings)
    strict = audit_palette_contracts(palette, [contract], strict=True)
    assert any(item["severity"] == "error" for item in strict)


def test_cli_visual_warnings_do_not_block_by_default(tmp_path: Path, capsys):
    palette = palette_payload()
    palette["semantic"] = {"a": "#111111", "b": "#121212"}
    palette["chart_roles"] = {}
    palette_path = tmp_path / "palette.yaml"
    palette_path.write_text(yaml.safe_dump(palette, sort_keys=False), encoding="utf-8")
    assert main(["audit", "--palette", str(palette_path)]) == 0
    output = capsys.readouterr().out
    assert "low_color_separation" in output
