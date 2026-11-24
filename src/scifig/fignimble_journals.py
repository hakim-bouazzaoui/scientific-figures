"""Resolve Fignimble presets without editing upstream files or claiming verification."""
from __future__ import annotations

import re
from copy import deepcopy
from importlib import metadata
from typing import Any

from .resource_loader import resource_json


def _key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")


def load_presets() -> dict[str, dict[str, Any]]:
    local = resource_json("fignimble_journals.json")
    try:
        from fignimble.journals import JOURNALS
    except ModuleNotFoundError as exc:
        if exc.name != "fignimble":
            raise
        return deepcopy(local)
    # Upstream wins if an extension is later adopted upstream.
    return deepcopy({**local, **JOURNALS})


def resolve_journal_preset(name: str) -> dict[str, Any]:
    presets = load_presets()
    query = _key(name)
    aliases = {"npj-oncology": "npj-precision-oncology", "npj-genmed": "npj-genomic-medicine",
               "npjprecisiononcology": "npj-precision-oncology", "npjgenmed": "npj-genomic-medicine"}
    query = aliases.get(query, query)
    matches = [(k, v) for k, v in presets.items() if query in {_key(k), _key(v["name"])}]
    if len(matches) != 1:
        raise KeyError(f"Unknown or ambiguous journal {name!r}; use journal init and official guidance, or install Fignimble for upstream presets")
    key, preset = matches[0]
    try:
        version = metadata.version("fignimble")
    except metadata.PackageNotFoundError:
        version = None
    documented = resource_json("npj_documented_guidance.json").get(key)
    return {"key": key, "preset": preset, "fignimble_version": version,
            "status": "estimated", "verification_required": True,
            "documented_guidance": documented}


def register_extensions() -> None:
    """Process-local registration, never patch the installed package on disk."""
    from fignimble.journals import JOURNALS, PUBLISHERS
    for key, preset in resource_json("fignimble_journals.json").items():
        JOURNALS.setdefault(key, preset)
        if preset["publisher"] not in PUBLISHERS:
            PUBLISHERS.append(preset["publisher"])
