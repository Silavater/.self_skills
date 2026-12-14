#!/usr/bin/env python3
"""Create the Beacon format 2 skeleton under <root>/.beacon/ without overwriting anything.

Python 3.8+, standard library only.

  python <skill>/scripts/init_beacon.py [--root PATH]

Creates PLAN.md, CURRENT.md, BACKLOG.md, parts/, done/, incidents/, and verification/
(manifest.json, a copy of unit_test_core.py from this folder, and a .gitignore for results.json).
PART folders are not created: name them part-XXX-<slug> as references/beacon-artifacts.md says.
Files are written as UTF-8 without BOM, with LF line endings.
"""
from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

# Must stay identical to the PLAN.md template in references/beacon-artifacts.md (a test checks it).
PLAN = """# Beacon Plan

Beacon format: 2

## Project Goal

## Non-goals

## PARTs

| PART | Status | Goal | Design | TODO |
| --- | --- | --- | --- | --- |
| part-001-<slug> | planned | ... | `.beacon/parts/part-001-<slug>/DESIGN.md` | `.beacon/parts/part-001-<slug>/TODO.md` |

## Success Criteria

## Global Risks

## Global Verification Strategy
"""

CURRENT = """# CURRENT

Status: planning-only

No active executable SLICE is promoted yet.

## Waiting On User
None
"""

BACKLOG = """# Beacon Backlog

Backlog is non-executable. Promote work through PLAN, PART DESIGN, PART TODO, and CURRENT before implementation.

## Items
"""

MANIFEST = '{\n  "parts": {}\n}\n'
GITIGNORE = "results.json\nresults.json.tmp\n"


OUTPUT_OPEN = True


def say(line: str) -> None:
    """Print a line. If output was closed early (for example piped into `head`), keep working silently."""
    global OUTPUT_OPEN
    if not OUTPUT_OPEN:
        return
    try:
        print(line, flush=True)
    except (OSError, ValueError):
        OUTPUT_OPEN = False
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except (OSError, ValueError):
            pass


def ensure_folder(path: Path) -> None:
    if path.is_dir():
        say(f"exists: {path}")
    else:
        path.mkdir(parents=True)
        say(f"created: {path}")


def write_if_missing(path: Path, content: str) -> None:
    if path.exists():
        say(f"exists: {path}")
        return
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    say(f"created: {path}")


def main(argv: list | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Create the Beacon format 2 skeleton without overwriting anything.")
    parser.add_argument("--root", default=".", help="project root that will hold .beacon/ (default: current folder)")
    args = parser.parse_args(argv)

    beacon = Path(args.root).resolve() / ".beacon"
    verification = beacon / "verification"
    for folder in (beacon, beacon / "parts", beacon / "done", beacon / "incidents", verification):
        ensure_folder(folder)
    write_if_missing(beacon / "PLAN.md", PLAN)
    write_if_missing(beacon / "CURRENT.md", CURRENT)
    write_if_missing(beacon / "BACKLOG.md", BACKLOG)
    write_if_missing(verification / "manifest.json", MANIFEST)
    write_if_missing(verification / ".gitignore", GITIGNORE)

    runner = verification / "unit_test_core.py"
    bundled = Path(__file__).resolve().parent / "unit_test_core.py"
    if runner.exists():
        say(f"exists: {runner}")
    elif bundled.is_file():
        shutil.copyfile(bundled, runner)
        say(f"created: {runner}")
    else:
        say(f"missing bundled runner: {bundled}")
        return 1
    say("Next: name the first PART part-001-<slug> in PLAN.md and create its DESIGN.md "
        "(see references/beacon-artifacts.md).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
