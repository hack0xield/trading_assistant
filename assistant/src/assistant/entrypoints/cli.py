"""`asst`, the admin command line."""

from __future__ import annotations

import argparse

from assistant.entrypoints.settings import Settings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="asst")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("version", help="the deployed version")
    parser.parse_args(argv)
    print(Settings.from_env().version)
    return 0
