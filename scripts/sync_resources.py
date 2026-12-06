#!/usr/bin/env python3
"""Synchronize canonical repo-root resources into ``src/scifig/resources/``.

Usage:
    python3 scripts/sync_resources.py          # copy all canonical files -> src/scifig/resources/
    python3 scripts/sync_resources.py --check  # verify exact parity (exit 1 on drift)
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "src" / "scifig" / "resources"


def _resource_pairs() -> list[tuple[Path, Path]]:
    pairs: list[tuple[Path, Path]] = [
        (ROOT / "assets" / "render_registry.json", RES / "render_registry.json"),
        (ROOT / "templates" / "catalog.json", RES / "template_catalog.json"),
        (ROOT / "styles" / "house-figures4papers.yaml", RES / "house-figures4papers.yaml"),
    ]
    r_pkg_reg = ROOT / "assets" / "r_packages_registry.json"
    if r_pkg_reg.is_file():
        pairs.append((r_pkg_reg, RES / "r_packages_registry.json"))

    for schema_path in sorted((ROOT / "schemas").glob("*.json")):
        pairs.append((schema_path, RES / schema_path.name))

    for medium_path in sorted((ROOT / "styles" / "medium").glob("*.yaml")):
        pairs.append((medium_path, RES / "medium" / medium_path.name))

    for domain_path in sorted((ROOT / "styles" / "domain").glob("*.yaml")):
        pairs.append((domain_path, RES / "domain" / domain_path.name))

    r_dir = ROOT / "r"
    if r_dir.is_dir():
        for r_path in sorted(r_dir.glob("*.R")):
            pairs.append((r_path, RES / "r" / r_path.name))

    return pairs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync canonical resources into src/scifig/resources/")
    parser.add_argument("--check", action="store_true", help="Verify parity without modifying files")
    args = parser.parse_args(argv)

    drifted: list[str] = []
    synced = 0
    for src, dst in _resource_pairs():
        if not src.is_file():
            print(f"MISSING source: {src.relative_to(ROOT)}", file=sys.stderr)
            return 2
        src_bytes = src.read_bytes()
        dst_bytes = dst.read_bytes() if dst.is_file() else None
        if src_bytes != dst_bytes:
            if args.check:
                drifted.append(f"{src.relative_to(ROOT)} != {dst.relative_to(ROOT)}")
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                synced += 1
                print(f"Synced: {src.relative_to(ROOT)} -> {dst.relative_to(ROOT)}")

    if args.check:
        if drifted:
            for item in drifted:
                print(f"DRIFT: {item}", file=sys.stderr)
            return 1
        print(f"OK: all {len(_resource_pairs())} mirrored resources are in sync.")
        return 0

    print(f"Done: {synced} updated, {len(_resource_pairs())} total mirrored resources verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
