"""Command-line entry point: `mbes-qc run <dir>` (stub until the pipeline exists)."""
from __future__ import annotations

import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="mbes-qc")
    sub = p.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="run the QC pipeline on a directory of .all files")
    run.add_argument("directory")
    a = p.parse_args(argv)
    print(f"mbes-qc {a.cmd}: not implemented yet ({a.directory})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
