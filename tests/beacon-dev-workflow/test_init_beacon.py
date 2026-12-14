"""Tests for skills/dev/beacon-dev-workflow/scripts/init_beacon.py.

Run from the repository root:
  python -m unittest discover -s tests/beacon-dev-workflow -v
"""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SKILL = REPO / "skills" / "dev" / "beacon-dev-workflow"
SCRIPT = SKILL / "scripts" / "init_beacon.py"


def reference_plan_template():
    """The ```md block under '## PLAN.md' in references/beacon-artifacts.md."""
    text = (SKILL / "references" / "beacon-artifacts.md").read_text(encoding="utf-8").replace("\r\n", "\n")
    section = text.split("\n## PLAN.md\n", 1)[1]
    return section.split("```md\n", 1)[1].split("```", 1)[0]


class InitBeaconTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.beacon = self.root / ".beacon"

    def tearDown(self):
        self._tmp.cleanup()

    def run_init(self):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(self.root)],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )

    def created_files(self):
        return [p for p in self.beacon.rglob("*") if p.is_file() and p.suffix != ".py"]

    def test_creates_the_format_2_skeleton(self):
        proc = self.run_init()
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        for folder in ("parts", "done", "incidents", "verification"):
            self.assertTrue((self.beacon / folder).is_dir(), folder)
        current = (self.beacon / "CURRENT.md").read_text(encoding="utf-8")
        self.assertIn("Status: planning-only", current)
        self.assertIn("## Waiting On User", current)
        self.assertTrue((self.beacon / "BACKLOG.md").read_text(encoding="utf-8").startswith("# Beacon Backlog"))
        manifest = json.loads((self.beacon / "verification" / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest, {"parts": {}})
        self.assertIn("results.json", (self.beacon / "verification" / ".gitignore").read_text(encoding="utf-8"))
        self.assertEqual((self.beacon / "verification" / "unit_test_core.py").read_bytes(),
                         (SKILL / "scripts" / "unit_test_core.py").read_bytes())

    def test_plan_matches_the_reference_template(self):
        self.run_init()
        self.assertEqual((self.beacon / "PLAN.md").read_text(encoding="utf-8"), reference_plan_template())

    def test_backticks_survive(self):
        # Regression for backlog-007: the PowerShell init ate backticks in its templates.
        self.run_init()
        self.assertIn("`.beacon/parts/part-001-<slug>/DESIGN.md`", (self.beacon / "PLAN.md").read_text(encoding="utf-8"))

    def test_files_are_utf8_without_bom_and_use_lf(self):
        self.run_init()
        for path in self.created_files():
            data = path.read_bytes()
            self.assertFalse(data.startswith(b"\xef\xbb\xbf"), path.name)
            self.assertNotIn(b"\r\n", data, path.name)

    def test_rerun_does_not_overwrite(self):
        self.run_init()
        plan = self.beacon / "PLAN.md"
        plan.write_text("# my plan\n", encoding="utf-8")
        proc = self.run_init()
        self.assertEqual(proc.returncode, 0)
        self.assertEqual(plan.read_text(encoding="utf-8"), "# my plan\n")
        self.assertNotIn("created:", proc.stdout)

    def test_completes_when_output_is_closed_early(self):
        # Agents often pipe output into `head`; init must still create the whole skeleton.
        proc = subprocess.Popen([sys.executable, str(SCRIPT), "--root", str(self.root)],
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        proc.stdout.close()
        self.assertEqual(proc.wait(timeout=60), 0)
        for name in ("PLAN.md", "CURRENT.md", "BACKLOG.md", "verification/unit_test_core.py"):
            self.assertTrue((self.beacon / name).is_file(), name)

    def test_no_part_folder_is_created(self):
        self.run_init()
        self.assertEqual(list((self.beacon / "parts").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
