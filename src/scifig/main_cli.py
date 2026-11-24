"""Top-level CLI dispatcher exposing all command groups under one unified help surface."""

from __future__ import annotations

import sys
from typing import Sequence

from .cli import build_parser, main as core_main


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    return core_main(args)


__all__ = ["build_parser", "main"]


if __name__ == "__main__":
    raise SystemExit(main())
