"""``techwright hub``: the wiki's index of a workspace."""

from __future__ import annotations

import argparse
import os
from pathlib import Path


def run_hub(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="techwright hub", description="The wiki of techwright web")
    commands = parser.add_subparsers(dest="command", required=True)
    index = commands.add_parser("index", help="Index the workspace's pages again, for search, backlinks and tasks")
    index.add_argument(
        "--root", default=os.environ.get("TECHWRIGHT_WEB_ROOT", "workspace"), help="The workspace folder"
    )
    index.add_argument("--rebuild", action="store_true", help="Forget the index and read every page again")
    args = parser.parse_args(argv)

    from techwright._logging import configure_logging

    from .index import Index

    configure_logging()
    index_ = Index(Path(args.root).resolve())
    count = index_.rebuild() if args.rebuild else index_.refresh()
    print(f"indexed   {count} page(s) in {index_.file}")
    return 0
