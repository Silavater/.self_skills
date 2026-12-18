"""Tests for skills/dev/beacon-dev-workflow/scripts/migrate_beacon.py (format 1 to format 2).

Samples are written here; none come from real projects.

Run from the repository root:
  python -m unittest discover -s tests/beacon-dev-workflow -v
"""
import datetime
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "dev" / "beacon-dev-workflow" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import beacon_state  # noqa: E402
import migrate_beacon  # noqa: E402

FORMAT_1 = {
    "PLAN.md": """# Beacon Plan

## Project Goal

Ship the notes app.

## PARTs

| PART | Status | Goal |
| --- | --- | --- |
| part-001-store | done | Store notes |
| part-002-search | active | Search notes |
""",
    "CURRENT.md": """# CURRENT

Part: part-002-search
Slice: slice-002
Status: planning-only

## Goal

Pick the next slice.

## Current Blockers
None

## Recovery Incident
None
""",
    "parts/part-001-store/TODO.md": """# part-001 TODO

### part-001-slice-001: File format

Status: done — 2026-02-03

### part-001-slice-002: Save button

Status: done

### part-001-slice-003: Undo

Status: done — 2026-02-04
""",
    "parts/part-002-search/TODO.md": """# part-002 TODO

### part-002-slice-001: Index

Status: done

### part-002-slice-002: Query box

Status: planned

### part-002-slice-003: Ranking

Status: done — 2026-02-22
""",
    "parts/part-002-search/DESIGN.md": """# part-002 DESIGN

Verify with `powershell -File .beacon/verification/UnitTestCore.ps1 -Part part-002`.
""",
    # date stated in the TODO: written down, so not estimated
    "done/part-001-store/part-001-slice-001-done-current.md": "# part-001-slice-001 File format\n\nAll good.\n",
    # date only near the top of the file: estimated
    "done/part-001-store/part-001-slice-002-done-current.md": "# part-001-slice-002 Save button\n\nVerified 2026-02-05 by hand.\n",
    # no date anywhere, not even in git: the file's own date
    "done/part-002-search/part-002-slice-001-done-current.md": "# part-002-slice-001 Index\n",
    # the PART closing TODO: its date comes from its slices
    "done/part-001-store/part-001-done-todo.md": "# part-001 TODO (closed)\n\nAll slices are archived.\n",
    "verification/manifest.json": json.dumps({"parts": {"part-002": {"slices": {"slice-001": {"commands": ["exit 0"]}}}}}),
    "verification/UnitTestCore.ps1": "Write-Host 'old runner'\n",
}


def make_project(root, files):
    for name, text in files.items():
        path = Path(root) / ".beacon" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
    return Path(root)


class MigrateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.root = base / "notes-app"
        self.root.mkdir()
        self.backups = base / "backups"

    def tearDown(self):
        self._tmp.cleanup()

    def beacon(self, name):
        return self.root / ".beacon" / name

    def run_main(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = migrate_beacon.main(["--root", str(self.root), "--backup", str(self.backups), *args])
        return code, out.getvalue()

    def snapshot(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in sorted(self.root.rglob("*")) if p.is_file()}

    def test_list_names_every_change_and_writes_nothing(self):
        make_project(self.root, FORMAT_1)
        before = self.snapshot()
        code, out = self.run_main()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(self.backups.exists())
        self.assertIn("format 1", out)
        self.assertIn("part-001-slice-001-done-current.md: add `Completed: 2026-02-03` at the top", out)
        self.assertIn("part-001-slice-002-done-current.md: add `Completed: 2026-02-05 (estimated: header)`", out)
        self.assertIn("part-001-done-todo.md: add `Completed: 2026-02-05 (estimated: slices)`", out)
        self.assertIn("CURRENT.md: add a `## Waiting On User` section", out)
        self.assertIn("copy the Python runner", out)
        self.assertIn("remove `UnitTestCore.ps1`", out)
        self.assertIn("PLAN.md: add `Beacon format: 2`", out)
        written = datetime.date.fromtimestamp(self.beacon("done/part-002-search/part-002-slice-001-done-current.md").stat().st_mtime)
        self.assertIn(f"part-002-slice-001-done-current.md: add `Completed: {written.isoformat()} (estimated: file date)`", out)
        self.assertIn("finished but not archived in done/: part-002-slice-003;", out)
        self.assertNotIn("part-001-slice-003", out)  # its PART is closed: history, not a warning
        self.assertIn("DESIGN.md: an old PowerShell script is named on line 3", out)
        self.assertIn("Nothing was changed.", out)

    def test_format_line_is_the_last_automatic_change(self):
        make_project(self.root, FORMAT_1)
        kinds = [action[0] for _, action in migrate_beacon.plan(self.root)["auto"]]
        self.assertEqual(kinds[-1], "format")
        self.assertEqual(kinds.count("format"), 1)

    def test_apply_backs_up_then_makes_only_the_listed_changes(self):
        make_project(self.root, FORMAT_1)
        before = self.snapshot()
        code, out = self.run_main("--apply")
        self.assertEqual(code, 0, out)
        zips = list(self.backups.glob("notes-app-beacon-*.zip"))
        self.assertEqual(len(zips), 1, out)
        with zipfile.ZipFile(zips[0]) as archive:
            names = set(archive.namelist())
            self.assertIn(".beacon/verification/UnitTestCore.ps1", names)
            self.assertEqual(archive.read(".beacon/PLAN.md"), before[".beacon/PLAN.md"])

        self.assertTrue(self.beacon("PLAN.md").read_text(encoding="utf-8").startswith("# Beacon Plan\n\nBeacon format: 2\n\n## Project Goal"))
        self.assertTrue(self.beacon("done/part-001-store/part-001-slice-001-done-current.md").read_text(encoding="utf-8")
                        .startswith("Completed: 2026-02-03\n\n# part-001-slice-001"))
        self.assertTrue(self.beacon("done/part-001-store/part-001-slice-002-done-current.md").read_text(encoding="utf-8")
                        .startswith("Completed: 2026-02-05 (estimated: header)\n\n"))
        current = self.beacon("CURRENT.md").read_text(encoding="utf-8")
        self.assertIn("Pick the next slice.\n\n## Waiting On User\nNone\n\n## Current Blockers\n", current)
        self.assertFalse(self.beacon("verification/UnitTestCore.ps1").exists())
        self.assertEqual(self.beacon("verification/unit_test_core.py").read_bytes(), (SCRIPTS / "unit_test_core.py").read_bytes())

        # what the user decides is left alone
        self.assertIn(b"(estimated: file date)\n\n# part-002-slice-001", self.beacon("done/part-002-search/part-002-slice-001-done-current.md").read_bytes())
        for name in ("parts/part-002-search/DESIGN.md", "parts/part-002-search/TODO.md", "verification/manifest.json"):
            self.assertEqual(self.beacon(name).read_bytes(), before[f".beacon/{name}"], name)

        state = beacon_state.load_state(self.root)
        self.assertEqual(state["format"], 2)
        sources = {e["path"].rsplit("/", 1)[-1]: e["source"] for e in state["timeline"] if e["path"].startswith(".beacon/done/")}
        self.assertEqual(sources["part-001-slice-001-done-current.md"], "field")
        self.assertEqual(sources["part-001-slice-002-done-current.md"], "estimated")
        self.assertEqual(sources["part-001-done-todo.md"], "estimated")
        self.assertTrue(state["current"]["hasWaiting"])

    def test_second_run_finds_nothing_to_change(self):
        make_project(self.root, FORMAT_1)
        self.run_main("--apply")
        after = self.snapshot()
        result = migrate_beacon.plan(self.root)
        self.assertEqual(result["auto"], [])
        self.assertEqual(result["format"], 2)
        code, out = self.run_main("--apply")
        self.assertIn("Nothing to apply.", out)
        self.assertEqual(self.snapshot(), after)
        self.assertEqual(len(list(self.backups.glob("*.zip"))), 1)

    def test_migrated_runner_reads_the_manifest(self):
        make_project(self.root, FORMAT_1)
        self.run_main("--apply")
        proc = subprocess.run(
            [sys.executable, str(self.beacon("verification/unit_test_core.py")), "--part", "part-002", "--slice", "slice-001"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(self.root),
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_unreadable_manifest_keeps_the_old_runner_and_format(self):
        files = dict(FORMAT_1)
        files["verification/manifest.json"] = '{"parts": {"part-002": {"slices": {"slice-001": {"commands": [42]}}}}}'
        make_project(self.root, files)
        result = migrate_beacon.plan(self.root)
        kinds = [action[0] for _, action in result["auto"]]
        self.assertNotIn("runner", kinds)
        self.assertNotIn("remove", kinds)
        self.assertNotIn("format", kinds)
        self.assertIn("completed", kinds)
        self.assertTrue(any("cannot be read by the Python runner" in item for item in result["decide"]))
        self.run_main("--apply")
        self.assertTrue(self.beacon("verification/UnitTestCore.ps1").exists())
        self.assertNotIn("Beacon format: 2", self.beacon("PLAN.md").read_text(encoding="utf-8"))

    def test_project_without_a_manifest_still_changes_format(self):
        files = {k: v for k, v in FORMAT_1.items() if not k.startswith("verification/")}
        make_project(self.root, files)
        result = migrate_beacon.plan(self.root)
        self.assertEqual(result["auto"][-1][1][0], "format")
        self.assertTrue(any("no .beacon/verification/manifest.json" in note for note in result["notes"]))

    def test_bom_and_crlf_survive(self):
        files = dict(FORMAT_1)
        files["PLAN.md"] = b"\xef\xbb\xbf" + FORMAT_1["PLAN.md"].replace("\n", "\r\n").encode("utf-8")
        files["CURRENT.md"] = FORMAT_1["CURRENT.md"].replace("\n", "\r\n").encode("utf-8")
        make_project(self.root, files)
        self.run_main("--apply")
        plan = self.beacon("PLAN.md").read_bytes()
        self.assertTrue(plan.startswith(b"\xef\xbb\xbf# Beacon Plan\r\n\r\nBeacon format: 2\r\n\r\n## Project Goal"))
        self.assertNotIn(b"\n", plan.replace(b"\r\n", b""))
        current = self.beacon("CURRENT.md").read_bytes()
        self.assertIn(b"## Waiting On User\r\nNone\r\n\r\n## Current Blockers", current)
        self.assertNotIn(b"\n", current.replace(b"\r\n", b""))

    def test_waiting_section_goes_to_the_end_without_an_anchor(self):
        files = dict(FORMAT_1)
        files["CURRENT.md"] = "# CURRENT\n\nStatus: planning-only\n\n## Goal\n\nRest.\n"
        make_project(self.root, files)
        self.run_main("--apply")
        self.assertTrue(self.beacon("CURRENT.md").read_text(encoding="utf-8").endswith("Rest.\n\n## Waiting On User\nNone\n"))

    def test_waiting_section_gets_blank_lines_around_it(self):
        files = dict(FORMAT_1)
        files["CURRENT.md"] = "# CURRENT\n\nStatus: planning-only\n\n## Goal\nRest.\n## Current Blockers\nNone\n"
        make_project(self.root, files)
        self.run_main("--apply")
        self.assertIn("Rest.\n\n## Waiting On User\nNone\n\n## Current Blockers\nNone\n",
                      self.beacon("CURRENT.md").read_text(encoding="utf-8"))

    def test_status_pages_documents_and_odd_statuses_are_for_the_user(self):
        files = dict(FORMAT_1)
        files["status.html"] = "<html>old page</html>"
        files["view/index.html"] = "<html>generated</html>"
        files["parts/part-002-search/TODO.md"] = FORMAT_1["parts/part-002-search/TODO.md"].replace(
            "Status: planned", "Status: waiting for the designer")
        make_project(self.root, files)
        (self.root / "AGENTS.md").write_text("# Agents\n\nRun UnitTestCore.ps1 before you finish.\n", encoding="utf-8")
        decide = migrate_beacon.plan(self.root)["decide"]
        self.assertTrue(any(item.startswith(".beacon/status.html: a status page") for item in decide))
        self.assertFalse(any("view/index.html" in item for item in decide))
        self.assertTrue(any(item.startswith("AGENTS.md: an old PowerShell script is named on line 3") for item in decide))
        self.assertTrue(any("waiting for the designer" in item and "planned" in item for item in decide))

    def test_blocked_current_asks_for_its_waits(self):
        files = dict(FORMAT_1)
        files["CURRENT.md"] = FORMAT_1["CURRENT.md"].replace("Status: planning-only", "Status: blocked - waiting for the designer")
        make_project(self.root, files)
        decide = migrate_beacon.plan(self.root)["decide"]
        self.assertTrue(any(item.startswith(".beacon/CURRENT.md: CURRENT is blocked") for item in decide))

    def test_older_copies_of_the_skill_in_the_project_are_listed(self):
        make_project(self.root, FORMAT_1)
        for folder in (".agents/skills", ".skills", ".claude/skills", ".opencode/skills"):
            shutil.copytree(SCRIPTS.parent, self.root / folder / "beacon-dev-workflow", ignore=shutil.ignore_patterns("__pycache__"))
        (self.root / ".agents/skills/beacon-dev-workflow/SKILL.md").write_bytes(b"older rules")
        (self.root / ".skills/beacon-dev-workflow/scripts/unit_test_core.py").write_bytes(b"older runner")  # same SKILL.md
        (self.root / ".claude/skills/beacon-dev-workflow/scripts/UnitTestCore.ps1").write_bytes(b"left over")
        found = [item.split(":")[0] for item in migrate_beacon.plan(self.root)["decide"] if "copy of the Beacon skill" in item]
        self.assertEqual(found, [".agents/skills/beacon-dev-workflow", ".claude/skills/beacon-dev-workflow",
                                 ".skills/beacon-dev-workflow"])  # .opencode holds this very version

    def test_active_slice_gets_a_note(self):
        files = dict(FORMAT_1)
        files["CURRENT.md"] = FORMAT_1["CURRENT.md"].replace("Status: planning-only", "Status: active")
        make_project(self.root, files)
        self.assertTrue(any("CURRENT is active" in note for note in migrate_beacon.plan(self.root)["notes"]))

    def test_git_with_a_clean_copy_needs_no_zip(self):
        make_project(self.root, FORMAT_1)

        def git(*args):
            return subprocess.run(["git", "-C", str(self.root), *args], capture_output=True, text=True)

        if git("init", "-q").returncode != 0:
            self.skipTest("git is not available")
        git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "add", ".beacon")
        git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "beacon")
        self.assertTrue(migrate_beacon.git_holds_clean_copy(self.root))
        code, out = self.run_main("--apply")
        self.assertIn("git holds a clean copy", out)
        self.assertFalse(self.backups.exists())
        self.assertFalse(migrate_beacon.git_holds_clean_copy(self.root))  # the changes are now uncommitted

    def test_missing_beacon_folder(self):
        code, out = self.run_main()
        self.assertEqual(code, 2)
        self.assertIn("No .beacon/ folder", out)


if __name__ == "__main__":
    unittest.main()
