"""Non-destructive journal derivatives of existing Fignimble render specs.

No source rewriting, data transformations or guessed geometry. The agent edits
native source copies explicitly when a verified target requires re-layout.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re

from .contract import load_contract, save_contract
from .figure_set import load_figure_set, write_figure_set
from .fignimble_journals import resolve_journal_preset
from .journal import validate_journal_profile
from .render_spec import load_render_spec, save_render_spec


def _hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def derive_journal_set(manifest, journal, out_dir, *, root=".", profile_path=None):
    manifest = Path(manifest).resolve()
    base = Path(root).resolve()
    target = Path(out_dir).resolve()
    if target.exists() and any(target.iterdir()):
        raise ValueError("Choose an empty derivative directory; originals and previous derivatives are preserved")
    profile = None
    if profile_path:
        profile_path = Path(profile_path).resolve()
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        if any(f["severity"] == "error" for f in validate_journal_profile(profile)):
            raise ValueError("Invalid journal profile")
    try:
        resolved = resolve_journal_preset(journal)
    except KeyError:
        if not profile or profile["status"] != "verified":
            raise
        if profile["journal"].casefold() != journal.casefold():
            raise ValueError("Journal and verified profile disagree")
        resolved = None
    name = resolved["preset"]["name"] if resolved else journal
    if profile and profile["journal"].casefold() != name.casefold():
        raise ValueError("Journal and profile disagree")
    source_set = load_figure_set(manifest)
    result_set = {"schema_version": 1, "set_id": source_set["set_id"] + "-journal",
                  "purpose": source_set.get("purpose"), "figures": []}
    findings, prepared = [], []
    for entry in source_set["figures"]:
        fid = entry["figure_id"]
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", fid):
            raise ValueError(f"Unsafe figure identifier: {fid}")
        contract_path = (base / entry["contract"]).resolve()
        spec_path = (base / entry["render_spec"]).resolve() if entry.get("render_spec") else contract_path.with_name("render.yaml")
        if not spec_path.is_file():
            findings.append({"figure_id": fid, "status": "manual-review", "reason": "render spec missing"})
            continue
        spec = deepcopy(load_render_spec(spec_path))
        if spec["renderer_id"] != "fignimble":
            findings.append({"figure_id": fid, "status": "manual-review",
                             "reason": "retain existing specialized renderer; build a native Fignimble composite only if appropriate"})
            continue
        contract = deepcopy(load_contract(contract_path))
        original = (base / spec["inputs"]["figure"]).resolve()
        if not original.is_file():
            findings.append({"figure_id": fid, "status": "manual-review", "reason": "native source missing"})
            continue
        folder = target / fid
        spec["inputs"]["figure"] = str(original)
        options = spec.setdefault("options", {})
        contract_domain = (contract.get("style") or {}).get("domain_profile")
        if contract_domain and "domain_profile" not in options:
            options["domain_profile"] = str(contract_domain)
        options["journal"] = name
        if profile_path:
            options["journal_profile"] = str(profile_path)
        else:
            options.pop("journal_profile", None)
        spec["output"]["path"] = str(folder / ("figure" + Path(spec["output"]["path"]).suffix))
        spec.setdefault("provenance", {}).update(derived_from_render_spec=str(spec_path),
                                                original_source_sha256=_hash(original))
        contract.setdefault("target", {}).update(journal=name, journal_profile_status=profile["status"] if profile else "estimated")
        contract.setdefault("style", {})["journal_profile"] = str(profile_path) if profile_path else None
        contract.setdefault("provenance", {}).update(derived_from_contract=str(contract_path),
                                                     derivative_policy="same scientific content; journal-specific presentation")
        prepared.append((fid, folder, contract, spec, entry))
        findings.append({"figure_id": fid, "status": "planned", "reason": "native geometry preserved; verify target dimensions and labels before release"})
    target.mkdir(parents=True, exist_ok=True)
    for fid, folder, contract, spec, entry in prepared:
        cp = save_contract(contract, folder / "contract.yaml")
        sp = save_render_spec(spec, folder / "render.yaml")
        result_set["figures"].append({**entry, "contract": str(cp), "render_spec": str(sp), "outputs": [spec["output"]["path"]]})
    if result_set["figures"]:
        write_figure_set(result_set, target / "figure-set.json")
    report = {"journal": name, "preset": resolved, "profile": str(profile_path) if profile_path else None,
              "source_set_sha256": _hash(manifest), "findings": findings,
              "planned": len(prepared), "rendered": 0, "visual_review_required": True,
              "derivative_manifest": str(target / "figure-set.json") if prepared else None}
    (target / "adaptation-report.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    return report
