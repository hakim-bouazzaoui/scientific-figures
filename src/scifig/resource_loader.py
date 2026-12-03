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


_DOMAIN_PROFILE_RESOURCES: dict[str, str] = {
    "biomedical": "domain/biomedical.yaml",
    "domain-biomedical-v1": "domain/biomedical.yaml",
}


def load_domain_profile(name: str) -> dict[str, Any]:
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"Domain profile name must be a non-empty string, got {name!r}")
    token = name.strip()
    if "/" in token or "\\" in token or ".." in token or "\x00" in token:
        raise ValueError(f"Unsafe domain profile name: {name!r}")
    resource_name = _DOMAIN_PROFILE_RESOURCES.get(token)
    if resource_name is None:
        available = ", ".join(
            sorted(k for k in _DOMAIN_PROFILE_RESOURCES if not k.startswith("domain-"))
        )
        raise KeyError(f"No packaged domain profile for {name!r}; available: {available}")
    return resource_yaml(resource_name)
