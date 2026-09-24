"""Small QC primitives shared by renderers and future command-line audits."""

from __future__ import annotations

import hashlib
from pathlib import Path


def sha256_file(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        while chunk := handle.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def repro_lock(
    *,
    data_files: list[str | Path] | None = None,
    code_files: list[str | Path] | None = None,
    output_files: list[str | Path] | None = None,
) -> dict[str, dict[str, str]]:
    """Create a deterministic hash manifest for figure reproducibility."""

    def group(paths: list[str | Path] | None) -> dict[str, str]:
        return {str(Path(path)): sha256_file(path) for path in paths or []}

    return {
        "data_hashes": group(data_files),
        "code_hashes": group(code_files),
        "output_hashes": group(output_files),
    }


def audit_repro_lock(lock: dict[str, dict[str, str]]) -> list[str]:
    """Return drift reasons; an empty list means hashes still match."""

    reasons: list[str] = []
    for group_name in ("data_hashes", "code_hashes", "output_hashes"):
        for raw_path, expected in lock.get(group_name, {}).items():
            path = Path(raw_path)
            if not path.is_file():
                reasons.append(f"{group_name}: missing {raw_path}")
            elif sha256_file(path) != expected:
                reasons.append(f"{group_name}: hash drift {raw_path}")
    return reasons
