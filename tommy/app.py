"""Command-line entry point: ``uv run tommy``."""

from __future__ import annotations

import argparse

from tommy import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tommy", description="Tommy voice assistant")
    parser.add_argument("--version", action="version", version=f"tommy {__version__}")
    parser.parse_args(argv)
    print(f"Tommy {__version__}: the voice loop arrives in Phase 1.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
