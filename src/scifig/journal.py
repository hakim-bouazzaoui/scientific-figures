"""Journal-profile workflow that never self-claims verification."""

from __future__ import annotations

import json
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml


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


@dataclass(frozen=True)
class JournalSpec:
    """Typed journal profile wrapper preserving dict interoperability."""

    journal: str
    status: str = "estimated"
    schema_version: int = 1
    accessed_at: str | None = None
    sources: tuple[str, ...] = ()
    requirements: dict[str, Any] = field(default_factory=dict)
    notes: tuple[str, ...] = ()

    @property
    def is_verified(self) -> bool:
        return self.status == "verified"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "journal": self.journal,
            "status": self.status,
            "accessed_at": self.accessed_at,
            "sources": list(self.sources),
            "requirements": deepcopy(self.requirements),
            "notes": list(self.notes),
        }

    @classmethod
    def from_dict(cls, payload: Mapping[str, Any], *, validate: bool = True) -> JournalSpec:
        if not isinstance(payload, Mapping):
            raise TypeError("journal profile root must be a mapping")
        data = dict(payload)
        if validate:
            errors = [item for item in validate_journal_profile(data) if item["severity"] == "error"]
            if errors:
                raise ValueError("invalid journal profile: " + "; ".join(item["message"] for item in errors))
        raw_sources = data.get("sources") or ()
        raw_notes = data.get("notes") or ()
        raw_reqs = data.get("requirements") or {}
        if not isinstance(raw_reqs, Mapping):
            raise ValueError("invalid journal profile: requirements must be a mapping")
        accessed = data.get("accessed_at")
        return cls(
            schema_version=int(data.get("schema_version", 1)),
            journal=str(data.get("journal", "")),
            status=str(data.get("status", "estimated")),
            accessed_at=None if accessed is None else str(accessed),
            sources=tuple(str(item) for item in raw_sources),
            requirements=deepcopy(dict(raw_reqs)),
            notes=tuple(str(item) for item in raw_notes),
        )

    @classmethod
    def load(cls, path: str | Path) -> JournalSpec:
        return load_journal_spec(path)


def load_journal_spec(path: str | Path) -> JournalSpec:
    """Load and validate a journal profile JSON/YAML file into a :class:`JournalSpec`."""

    target = Path(path)
    raw = target.read_text(encoding="utf-8")
    payload = (
        yaml.safe_load(raw)
        if target.suffix.lower() in {".yaml", ".yml"}
        else json.loads(raw)
    )
    if not isinstance(payload, Mapping):
        raise TypeError("journal profile root must be a mapping")
    return JournalSpec.from_dict(payload, validate=True)

