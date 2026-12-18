#!/usr/bin/env python3
"""Upgrade a project's .beacon/ to format 2: list the changes first, apply them only with --apply.

  python <skill folder>/scripts/migrate_beacon.py --root <project root>
  python <skill folder>/scripts/migrate_beacon.py --root <project root> --apply [--backup DIR]

Without --apply nothing is written. The list has two parts:

  Automatic changes, the only things --apply does:
  - put `Completed: YYYY-MM-DD` at the top of each archive that lacks it; a date that was only
    guessed gets `(estimated: <where it came from>)`, and the file's own date is the last guess
  - add a `## Waiting On User` section with `None` to CURRENT when it has none
  - put the Python runner next to the manifest and remove UnitTestCore.ps1, once the runner
    reads the manifest
  - add `Beacon format: 2` under the PLAN title, last, and only when the changes above worked

  Items for the user to decide, which are listed and never changed: statuses outside the
  vocabulary, statuses that contradict each other, finished SLICEs of unfinished PARTs that
  format 2 will report as not archived, a blocked CURRENT whose waits belong under Waiting On
  User, status pages of the project's own, live Beacon files or project documents that still
  name the old PowerShell scripts, and copies of this skill inside the project that differ.

--apply first backs up .beacon/ as a zip outside the project unless git already holds a clean
copy of it. Python 3.8+, standard library only.
"""
from __future__ import annotations

import argparse
import datetime
import json
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True  # keep the skill folder free of __pycache__
from beacon_state import BeaconNotFound, LABELED_DATE, KEYWORDS, load_state, read_text  # noqa: E402
import unit_test_core  # noqa: E402

SCRIPTS = Path(__file__).resolve().parent
DOCS = ("AGENTS.md", "CLAUDE.md", "AgentRule.md", "README.md", "GEMINI.md")
OLD_SCRIPTS = re.compile(r"UnitTestCore\.ps1|init_beacon\.ps1")
GUESSED = ("header", "git", "slices", "file date")  # date sources that are worked out, not written down
MESSAGES = {
    "current-mismatch": "CURRENT points at {where}, which its TODO shows as '{raw}'",
    "archived-not-done": "{where} has an archive in done/, but its TODO still says '{raw}'",
    "done-not-archived": "{where} is done in its TODO but has no archive in done/",
    "open-slice-in-done-part": "{where} still says '{raw}', but its PART is done",
    "part-not-in-plan": "this PART folder has no row in the PLAN table",
    "part-folder-missing": "{where} is active in PLAN but has no folder under parts/",
    "current-long": "CURRENT has {lines} lines; move history to done/ or incidents/",
    "backlog-long": "BACKLOG has {lines} lines; consider archiving done and dropped items",
}
VOCABULARY = {"PLAN.md": "part", "CURRENT.md": "current", "BACKLOG.md": "backlog"}


class Text:
    """A text file read and written back with its BOM and line endings kept."""

    def __init__(self, path: Path):
        raw = path.read_bytes()
        self.path, self.bom = path, raw.startswith(b"\xef\xbb\xbf")
        text = raw.decode("utf-8-sig", errors="replace")
        self.newline = "\r\n" if "\r\n" in text else "\n"
        self.text = text.replace("\r\n", "\n")

    def save(self, text: str) -> None:
        data = text.replace("\n", self.newline).encode("utf-8")
        self.path.write_bytes((b"\xef\xbb\xbf" if self.bom else b"") + data)


def relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def git_holds_clean_copy(root: Path) -> bool:
    """True when .beacon/ is tracked by git and has no uncommitted changes."""
    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        tracked = git("ls-files", "--error-unmatch", ".beacon/PLAN.md").returncode == 0
        dirty = git("status", "--porcelain", "--", ".beacon").stdout.strip()
    except OSError:
        return False
    return tracked and not dirty


def files_of(folder: Path) -> dict:
    """{relative path: bytes} of a skill folder, without caches."""
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file() and "__pycache__" not in p.parts}


def old_script_lines(path: Path) -> list:
    """Line numbers that name UnitTestCore.ps1 or init_beacon.ps1."""
    return [number for number, text in enumerate(read_text(path).split("\n"), 1) if OLD_SCRIPTS.search(text)]


def plan(root: Path) -> dict:
    """{"auto": [(description, action)], "decide": [text], "notes": [text]} for one project."""
    state = load_state(root)
    preview = load_state(root, as_format=2) if state["format"] < 2 else state
    beacon = root / ".beacon"
    auto, decide, notes = [], [], []
    current = state["current"]
    if current and current["status"] in ("active", "recovering"):
        notes.append(f"CURRENT is {current['status']}; apply the changes between SLICEs")

    # archives: a Completed line where the date can be worked out
    for event in sorted(state["timeline"], key=lambda e: e["path"] or ""):
        path = root / event["path"] if event["path"] else None
        if event["kind"] not in ("slice-done", "slice-stopped", "part-done") or not path or not event["path"].startswith(".beacon/done/"):
            continue
        if event["source"] in ("field", "estimated"):
            continue
        date, source = event["date"], event["source"]
        if not date:  # nothing in the files or in git: the day the archive was last written
            date, source = datetime.date.fromtimestamp(path.stat().st_mtime).isoformat(), "file date"
        line = f"Completed: {date}" + (f" (estimated: {source})" if source in GUESSED else "")
        auto.append((f"{event['path']}: add `{line}` at the top", ("completed", path, line)))

    # CURRENT: a Waiting On User section
    if current and not current["hasWaiting"]:
        auto.append((".beacon/CURRENT.md: add a `## Waiting On User` section with `None`", ("waiting", beacon / "CURRENT.md", None)))
        if current["status"] == "blocked":
            decide.append(".beacon/CURRENT.md: CURRENT is blocked; once migrated, write what it waits for under Waiting On User instead of `None`")

    # verification: the Python runner in place of UnitTestCore.ps1
    folder = beacon / "verification"
    manifest = folder / "manifest.json"
    old_runner = folder / "UnitTestCore.ps1"
    runner_ok = True
    if manifest.is_file():
        try:
            unit_test_core.validate(unit_test_core.load_manifest(manifest))
        except unit_test_core.ManifestError as error:
            runner_ok = False
            decide.append(f".beacon/verification/manifest.json cannot be read by the Python runner ({error}); fix it first, so the runner can replace UnitTestCore.ps1 and the format can change")
        if runner_ok:
            new_runner = folder / "unit_test_core.py"
            if not new_runner.is_file() or new_runner.read_bytes() != (SCRIPTS / "unit_test_core.py").read_bytes():
                auto.append((".beacon/verification/: copy the Python runner `unit_test_core.py` (it reads the manifest)", ("runner", new_runner, None)))
            if old_runner.is_file():
                auto.append((".beacon/verification/: remove `UnitTestCore.ps1` (the backup keeps it)", ("remove", old_runner, None)))
    else:
        notes.append("no .beacon/verification/manifest.json: no verification commands are declared; add slices to a manifest when you next verify work")

    # PLAN: the format line, last
    plan_path = beacon / "PLAN.md"
    if not plan_path.is_file():
        decide.append(".beacon/PLAN.md is missing; the format cannot be marked")
    elif state["format"] < 2 and runner_ok:
        auto.append((".beacon/PLAN.md: add `Beacon format: 2` under the title (last)", ("format", plan_path, None)))
    elif state["format"] < 2:
        notes.append(".beacon/PLAN.md keeps format 1 until the manifest is fixed")

    # items for the user
    for warning in state["warnings"]:
        code = warning["code"]
        where = warning.get("file", "")
        if code == "unknown-status":
            kind = VOCABULARY.get(Path(where).name, "incident" if "/incidents/" in where else "slice")
            decide.append(f"{where}: {warning['where']} has the status '{warning['raw'][:80]}'; start it with one of: {', '.join(KEYWORDS[kind])}")
        elif code in MESSAGES:
            decide.append(f"{where or '.beacon'}: " + MESSAGES[code].format(where=warning.get("where", ""), raw=warning.get("raw", "")[:80], lines=warning.get("lines", "")))
    unarchived: dict = {}
    for warning in preview["warnings"] if preview is not state else []:
        if warning["code"] == "done-not-archived":
            unarchived.setdefault(warning["file"], []).append(warning["where"])
    for where, names in unarchived.items():
        decide.append(f"{where}: finished but not archived in done/: {', '.join(names)}; format 2 warns about each: "
                      "archive a short note for them, or accept the warnings")
    for page in sorted(p for p in beacon.rglob("*.html") if "view" not in p.relative_to(beacon).parts[:1]):
        decide.append(f"{relative(root, page)}: a status page of the project's own; keep it beside the generated pages, or retire it")
    live = [beacon / "PLAN.md", beacon / "CURRENT.md"]
    live += [root / part[key] for part in state["parts"] if part["status"] != "done" for key in ("design", "todo") if part[key]]
    for path in [p for p in live if p.is_file()] + [root / name for name in DOCS if (root / name).is_file()]:
        numbers = old_script_lines(path)
        if numbers:
            decide.append(f"{relative(root, path)}: an old PowerShell script is named on line{'s' if len(numbers) > 1 else ''} "
                          f"{', '.join(map(str, numbers))}; point it at the Python tools, or leave it as history")
    skill = files_of(SCRIPTS.parent)
    for copy in sorted({*root.glob(".*/skills/beacon-dev-workflow"), *root.glob(".skills/beacon-dev-workflow")}):
        if copy.resolve() != SCRIPTS.parent and (copy / "SKILL.md").is_file() and files_of(copy) != skill:
            decide.append(f"{relative(root, copy)}: a copy of the Beacon skill that differs from this one, which agents here may load; "
                          "replace it with this version, or delete it to use the installed one")
    return {"auto": auto, "decide": decide, "notes": notes, "format": state["format"]}


def backup(root: Path, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    target = folder / f"{root.name}-beacon-{stamp}.zip"
    beacon = root / ".beacon"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(beacon.rglob("*")):
            if path.is_file() and "view" not in path.relative_to(beacon).parts[:1]:
                archive.write(path, relative(root, path))
    return target


def apply(changes: list) -> None:
    for _, (kind, path, value) in changes:
        if kind == "completed":
            file = Text(path)
            file.save(f"{value}\n\n{file.text}")
        elif kind == "waiting":
            file = Text(path)
            block = "## Waiting On User\nNone\n\n"
            for anchor in ("## Current Blockers", "## Recovery Incident"):
                match = re.search(rf"^{re.escape(anchor)}", file.text, re.M)
                if match:
                    before = file.text[:match.start()]
                    gap = "" if before.endswith("\n\n") or not before else "\n" if before.endswith("\n") else "\n\n"
                    file.save(before + gap + block + file.text[match.start():])
                    break
            else:
                file.save(file.text.rstrip("\n") + "\n\n" + block.rstrip("\n") + "\n")
        elif kind == "runner":
            shutil.copy2(SCRIPTS / "unit_test_core.py", path)
        elif kind == "remove":
            path.unlink()
        elif kind == "format":
            file = Text(path)
            title = re.search(r"^# .*$", file.text, re.M)
            if title:
                rest = file.text[title.end():].lstrip("\n")
                file.save(f"{file.text[:title.end()]}\n\nBeacon format: 2\n\n{rest}")
            else:
                file.save("Beacon format: 2\n\n" + file.text)


def main(argv: list | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Upgrade a project's .beacon/ to format 2.")
    parser.add_argument("--root", default=".", help="project root that holds .beacon/ (default: current folder)")
    parser.add_argument("--apply", action="store_true", help="back up .beacon/, then make the automatic changes")
    parser.add_argument("--backup", default=str(Path.home() / "beacon-migration-backups"), help="folder for the zip backup")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    try:
        result = plan(root)
    except BeaconNotFound as error:
        print(f"ERROR: {error}")
        return 2
    print(f"{root.name}: format {result['format']}")
    print(f"Automatic changes ({len(result['auto'])}):")
    for description, _ in result["auto"]:
        print(f"  - {description}")
    print(f"For the user to decide ({len(result['decide'])}):")
    for item in result["decide"]:
        print(f"  - {item}")
    for note in result["notes"]:
        print(f"Note: {note}")
    if not args.apply:
        print("Nothing was changed. Run again with --apply to make the automatic changes.")
        return 0
    if not result["auto"]:
        print("Nothing to apply.")
        return 0
    if git_holds_clean_copy(root):
        print("Backup: git holds a clean copy of .beacon/; review or undo the changes with git.")
    else:
        print(f"Backup: {backup(root, Path(args.backup))}")
    apply(result["auto"])
    print(f"Applied {len(result['auto'])} automatic change(s). Settle the listed items with the user, then refresh the progress pages.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
