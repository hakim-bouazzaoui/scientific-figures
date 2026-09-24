"""Top-level CLI dispatcher keeping command groups modular."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from .cli import main as core_main
from .orchestration_cli import main as orchestration_main
from .templates import get_template, init_template, list_templates


_ORCHESTRATION_COMMANDS = {"set", "derive", "text", "pptx", "journal"}


def _json_print(payload) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False))


def _template_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="scifig template",
        description="Reusable scientific figure templates",
    )
    sub = parser.add_subparsers(dest="template_command", required=True)

    list_cmd = sub.add_parser("list", help="list available templates")
    list_cmd.add_argument("--category")
    list_cmd.add_argument(
        "--status",
        choices=["ready", "adapter-ready", "scaffold-only"],
    )

    show = sub.add_parser("show", help="show one template contract")
    show.add_argument("template_id")

    init = sub.add_parser("init", help="create contract + render spec scaffold")
    init.add_argument("template_id")
    init.add_argument("figure_id")
    init.add_argument("--out-dir", required=True)
    init.add_argument(
        "--purpose",
        default="manuscript",
        choices=[
            "manuscript",
            "slides",
            "poster",
            "web",
            "report",
            "exploratory",
        ],
    )
    init.add_argument(
        "--claim",
        default="REPLACE_WITH_MAIN_SCIENTIFIC_CLAIM",
    )
    init.add_argument("--results-question")
    init.add_argument("--data")
    return parser


def _template_main(argv: Sequence[str]) -> int:
    args = _template_parser().parse_args(list(argv))
    if args.template_command == "list":
        _json_print(
            {
                "templates": list_templates(
                    category=args.category,
                    status=args.status,
                )
            }
        )
        return 0
    if args.template_command == "show":
        _json_print(get_template(args.template_id))
        return 0
    result = init_template(
        args.template_id,
        args.figure_id,
        args.out_dir,
        purpose=args.purpose,
        claim=args.claim,
        results_question=args.results_question,
        data=args.data,
    )
    _json_print(result)
    return 0


def _error(exc: Exception) -> int:
    print(
        json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False),
        file=sys.stderr,
    )
    return 2


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] == "template":
        try:
            return _template_main(args[1:])
        except (KeyError, ValueError, TypeError) as exc:
            return _error(exc)
    if args and args[0] in _ORCHESTRATION_COMMANDS:
        try:
            return orchestration_main(args)
        except (
            FileNotFoundError,
            KeyError,
            RuntimeError,
            TypeError,
            ValueError,
        ) as exc:
            return _error(exc)
    return core_main(args)


if __name__ == "__main__":
    raise SystemExit(main())
