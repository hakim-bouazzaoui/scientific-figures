"""Journal-profile workflow that never self-claims verification."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any


def new_journal_profile(journal: str) -> dict[str, Any]:
    return {"schema_version": 1, "journal": journal, "status": "estimated", "accessed_at": None, "sources": [], "requirements": {}, "notes": ["Replace estimated values with current official guidance before marking this profile verified."]}


def validate_journal_profile(payload: dict[str, Any]) -> list[dict[str, str]]:
    findings: list[dict[str, str]] = []
    if payload.get("schema_version") != 1:
        findings.append({"severity": "error", "message": "schema_version must be 1"})
    if payload.get("status") not in {"estimated", "verified"}:
        findings.append({"severity": "error", "message": "status must be estimated or verified"})
    if payload.get("status") == "verified":
        if not payload.get("sources"):
            findings.append({"severity": "error", "message": "verified journal profile requires at least one recorded official source"})
        accessed = payload.get("accessed_at")
        try:
            if not accessed:
                raise ValueError
            date.fromisoformat(str(accessed))
        except ValueError:
            findings.append({"severity": "error", "message": "verified journal profile requires accessed_at in YYYY-MM-DD format"})
        if not payload.get("requirements"):
            findings.append({"severity": "error", "message": "verified journal profile requires explicit requirements"})
    return findings


def write_journal_profile(payload: dict[str, Any], path: str | Path) -> Path:
    errors = [item for item in validate_journal_profile(payload) if item["severity"] == "error"]
    if errors:
        raise ValueError("invalid journal profile: " + "; ".join(item["message"] for item in errors))
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


# Optional Fignimble registry; local extensions use the identical upstream entry shape.
from .fignimble_journals import resolve_journal_preset  # noqa: E402
