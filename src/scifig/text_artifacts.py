"""Generate conservative caption and alt-text scaffolds from Figure Contracts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .contract import load_contract


def build_text_artifacts(contract_path: str | Path) -> dict[str, Any]:
    contract = load_contract(contract_path)
    claim = contract.get("claim") or {}
    main = str(claim.get("main") or "").strip()
    panels = contract.get("panels") or []
    panel_bits = []
    for panel in panels:
        if isinstance(panel, dict):
            panel_bits.append({"id": panel.get("id"), "role": panel.get("role"), "purpose": panel.get("purpose")})
    caption_parts = [main.rstrip(".") + "."] if main else []
    if panel_bits:
        descriptions = [f"({p['id']}) {p['purpose']}" for p in panel_bits if p.get("id") and p.get("purpose")]
        if descriptions:
            caption_parts.append(" ".join(descriptions))
    caption_parts.append("Statistical details, sample sizes, exclusions and uncertainty must be added from the verified analysis when applicable.")
    alt = f"Scientific figure for: {main}." if main else "Scientific figure."
    if panel_bits:
        alt += " Panels: " + "; ".join(f"{p.get('id')}: {p.get('purpose')}" for p in panel_bits if p.get("id") and p.get("purpose")) + "."
    alt += " Visual appearance is not used to infer values not present in the Figure Contract."
    return {"schema_version": 1, "figure_id": contract["figure_id"], "caption_draft": " ".join(caption_parts), "alt_text_draft": alt, "needs_scientific_completion": True, "panel_structure": panel_bits}


def write_text_artifacts(payload: dict[str, Any], path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target
