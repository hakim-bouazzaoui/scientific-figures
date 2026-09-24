"""Helpers for runtime resources packaged inside :mod:`scifig`."""

from __future__ import annotations

import json
from importlib.resources import files
from typing import Any

import yaml

_RESOURCE_PACKAGE = "scifig.resources"


def _resource(name: str):
    current = files(_RESOURCE_PACKAGE)
    for part in name.split("/"):
        current = current.joinpath(part)
    return current


def resource_text(name: str) -> str:
    return _resource(name).read_text(encoding="utf-8")


def resource_json(name: str) -> dict[str, Any]:
    payload = json.loads(resource_text(name))
    if not isinstance(payload, dict):
        raise TypeError(f"Packaged resource {name!r} must contain a JSON object")
    return payload


def resource_yaml(name: str) -> dict[str, Any]:
    payload = yaml.safe_load(resource_text(name))
    if not isinstance(payload, dict):
        raise TypeError(f"Packaged resource {name!r} must contain a YAML mapping")
    return payload


def load_house_profile() -> dict[str, Any]:
    return resource_yaml("house-figures4papers.yaml")


def load_medium_profile(purpose: str) -> dict[str, Any]:
    allowed = {"manuscript", "slides", "poster", "web"}
    if purpose not in allowed:
        raise KeyError(f"No packaged medium profile for {purpose!r}")
    return resource_yaml(f"medium/{purpose}.yaml")
