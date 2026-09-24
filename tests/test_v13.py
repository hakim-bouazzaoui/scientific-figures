from __future__ import annotations

import json
from pathlib import Path

import pytest

from scifig.adapters import execute_adapter_plan, plan_adapter
from scifig.derivatives import derive_medium, derive_powerpoint_bundle
from scifig.figure_set import (
    audit_figure_set,
    build_figure_set,
    load_figure_set,
    write_figure_set,
)
from scifig.journal import new_journal_profile, validate_journal_profile
from scifig.main_cli import main as main_cli
from scifig.pptx_native import compose_pptx
from scifig.render_spec import load_render_spec
from scifig.templates import init_template
from scifig.text_artifacts import build_text_artifacts


def _roc_data(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "y_true\tscore\n"
        "0\t0.05\n"
        "0\t0.20\n"
        "1\t0.75\n"
        "1\t0.95\n",
        encoding="utf-8",
    )
    return path


def _roc_template(tmp_path: Path):
    data = _roc_data(tmp_path / "roc.tsv")
    return init_template(
        "roc",
        "fig_roc",
        tmp_path / "source",
        claim="The score separates positive and negative observations",
        results_question="Does the score discriminate the two classes?",
        data=str(data),
    )


def test_slide_derivative_preserves_science_and_changes_medium(tmp_path: Path):
    source = _roc_template(tmp_path)
    result = derive_medium(
        source["contract"],
        source["render_spec"],
        tmp_path / "slides",
        purpose="slides",
    )
    original = Path(source["contract"]).read_text(encoding="utf-8")
    derived = Path(result["contract"]).read_text(encoding="utf-8")
    assert "The score separates positive and negative observations" in original
    assert "The score separates positive and negative observations" in derived
    spec = load_render_spec(result["render_spec"])
    assert spec["output"]["path"].endswith("figure.svg")
    assert float(spec["output"]["height_in"]) <= 5.8
    assert spec["options"]["transparent"] is True
    assert float(spec["options"]["font_size"]) > 16


def test_powerpoint_bundle_uses_same_scientific_spec(tmp_path: Path):
    source = _roc_template(tmp_path)
    result = derive_powerpoint_bundle(
        source["contract"],
        source["render_spec"],
        tmp_path / "ppt",
    )
    svg = load_render_spec(result["svg_render_spec"])
    png = load_render_spec(result["png_render_spec"])
    assert svg["inputs"] == png["inputs"]
    assert svg["options"]["transparent"] is True
    assert png["options"]["transparent"] is True
    assert svg["output"]["path"].endswith(".svg")
    assert png["output"]["path"].endswith(".png")


def test_matplotlib_plan_serializes_python_booleans(tmp_path: Path):
    source = _roc_template(tmp_path)
    derived = derive_powerpoint_bundle(
        source["contract"],
        source["render_spec"],
        tmp_path / "ppt",
    )
    spec = load_render_spec(derived["png_render_spec"])
    plan = plan_adapter(spec, tmp_path / "plan")
    script = Path(plan["generated_files"][0]).read_text(encoding="utf-8")
    assert "_transparent = True" in script
    assert "transparent = true" not in script
    compile(script, "render_matplotlib_template.py", "exec")


def test_matplotlib_medium_plan_executes_and_preserves_canvas(tmp_path: Path):
    Image = pytest.importorskip("PIL.Image")
    source = _roc_template(tmp_path)
    derived = derive_powerpoint_bundle(
        source["contract"],
        source["render_spec"],
        tmp_path / "ppt",
        width_in=8.0,
    )
    spec = load_render_spec(derived["png_render_spec"])
    plan = plan_adapter(spec, tmp_path / "plan")
    result = execute_adapter_plan(plan)
    assert result["returncode"] == 0
    output = Path(spec["output"]["path"])
    assert output.is_file()
    with Image.open(output) as image:
        expected_width = round(
            float(spec["output"]["width_in"]) * int(spec["output"]["dpi"])
        )
        expected_height = round(
            float(spec["output"]["height_in"]) * int(spec["output"]["dpi"])
        )
        assert abs(image.width - expected_width) <= 2
        assert abs(image.height - expected_height) <= 2
        assert "A" in image.getbands()
        assert image.getchannel("A").getextrema()[0] == 0


def test_figure_set_manifest_roundtrip_and_advisory_audit(tmp_path: Path):
    first = _roc_template(tmp_path / "a")
    second = init_template(
        "calibration",
        "fig_cal",
        tmp_path / "b",
        claim="Predicted probabilities are calibrated",
        data=str(tmp_path / "b" / "cal.tsv"),
    )
    payload = build_figure_set(
        "paper-main",
        [first["contract"], second["contract"]],
        purpose="manuscript",
    )
    path = write_figure_set(payload, tmp_path / "figure-set.json")
    loaded = load_figure_set(path)
    assert [item["figure_id"] for item in loaded["figures"]] == [
        "fig_roc",
        "fig_cal",
    ]
    report = audit_figure_set(loaded, root=".")
    assert not any(
        item["severity"] == "error" for item in report["findings"]
    )


def test_figure_set_rejects_duplicate_ids(tmp_path: Path):
    first = _roc_template(tmp_path / "a")
    copied = tmp_path / "copy.yaml"
    copied.write_text(
        Path(first["contract"]).read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate figure_id"):
        build_figure_set("bad", [first["contract"], copied])


def test_text_artifacts_do_not_invent_statistics(tmp_path: Path):
    source = _roc_template(tmp_path)
    artifact = build_text_artifacts(source["contract"])
    assert artifact["needs_scientific_completion"] is True
    assert "must be added from the verified analysis" in artifact["caption_draft"]
    assert "p =" not in artifact["caption_draft"]
    assert (
        "Visual appearance is not used to infer values"
        in artifact["alt_text_draft"]
    )


def test_verified_journal_profile_requires_provenance():
    profile = new_journal_profile("Example Journal")
    profile["status"] = "verified"
    findings = validate_journal_profile(profile)
    messages = " ".join(item["message"] for item in findings)
    assert "official source" in messages
    assert "accessed_at" in messages
    assert "explicit requirements" in messages


def test_orchestration_commands_are_reachable_from_main_cli(
    tmp_path: Path,
    capsys,
):
    source = _roc_template(tmp_path)
    code = main_cli(["text", source["contract"]])
    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["figure_id"] == "fig_roc"


def test_optional_pptx_composition(tmp_path: Path):
    pytest.importorskip("pptx")
    Image = pytest.importorskip("PIL.Image")
    image = tmp_path / "figure.png"
    Image.new("RGBA", (400, 240), (255, 255, 255, 0)).save(image)
    target = compose_pptx(
        [image],
        tmp_path / "figures.pptx",
        titles=["Figure"],
    )
    assert target.is_file()
    assert target.stat().st_size > 0
