"""Tests for skills/dev/beacon-dev-workflow/scripts/beacon_view.py (the progress page).

Run from the repository root:
  python -m unittest discover -s tests/beacon-dev-workflow -v
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
from test_beacon_state import FORMAT_2, make_project  # noqa: E402  (same folder, added by discover -s)

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "dev" / "beacon-dev-workflow" / "scripts"


class BeaconViewTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "sample-project"
        self.root.mkdir()
        self.view = self.root / ".beacon" / "view"

    def tearDown(self):
        self._tmp.cleanup()

    def render(self, files, *args):
        make_project(self.root, files)
        return subprocess.run(
            [sys.executable, str(SCRIPTS / "beacon_view.py"), "--root", str(self.root), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
        )

    def page(self, name="index.html"):
        return (self.view / name).read_text(encoding="utf-8")

    def test_index_shows_every_section(self):
        proc = self.render(FORMAT_2)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        html = self.page()
        for text in ("等你處理", "Which button text?", "決策", "驗收", "Pick the button text.",  # waiting + incident approval
                     "Login form", "part-002-login", "1/3", "卡住", "Button text undecided",  # current part and blockers
                     "通過", "開發軌跡", "SLICE 完成", "PART 完成", "事故開啟",  # result and timeline
                     "BACKLOG", "Flaky logout", "觀察中", "最後出現 2026-01-15", "history.html"):
            self.assertIn(text, html)
        self.assertNotIn("格式提醒", html)  # nothing to warn about
        self.assertIn('<b class="num">1/3</b><span class="small muted">PART 完成</span>', html)

    def test_history_lists_every_event_by_month(self):
        self.render(FORMAT_2)
        html = self.page("history.html")
        self.assertIn("2026 年 1 月", html)
        self.assertEqual(html.count('class="event"'), 6)

    def test_content_is_escaped(self):
        files = dict(FORMAT_2)
        files["BACKLOG.md"] = files["BACKLOG.md"].replace("Flaky logout", "<script>alert(1)</script>")
        files["CURRENT.md"] = files["CURRENT.md"].replace("Which button text?", 'x" onmouseover="alert(2)')
        self.render(files)
        html = self.page() + self.page("history.html")
        self.assertNotIn("<script", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn('onmouseover="alert', html)

    def test_page_is_self_contained_and_ignored_by_git(self):
        self.render(FORMAT_2)
        html = self.page() + self.page("history.html")
        self.assertNotRegex(html, r"https?://")
        self.assertNotIn("<link", html)
        self.assertEqual((self.view / ".gitignore").read_text(encoding="utf-8"), "*\n")

    def test_format_1_project_renders_with_warnings(self):
        proc = self.render({
            "PLAN.md": "# Plan\n\n| PART | Status | Goal |\n|---|---|---|\n| part-001 | **ruled**（2026-07-10） | Decide |\n",
            "CURRENT.md": "# CURRENT\n\nStatus: inactive\n",
            "done/part-001/slice-A-done.md": "# slice-A\n",
        })
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        html = self.page()
        for text in ("format 1", "格式提醒", "ruled", "日期不明", "1 份封存檔沒有"):
            self.assertIn(text, html)

    def test_impossible_date_does_not_break_the_page(self):
        files = dict(FORMAT_2)
        files["done/part-002-login/part-002-slice-001-done-current.md"] = "Completed: 2026-13-45\n"
        proc = self.render(files)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("2026-13-45", self.page())

    def test_out_folder_and_missing_beacon(self):
        target = Path(self._tmp.name) / "elsewhere"
        self.assertEqual(self.render(FORMAT_2, "--out", str(target)).returncode, 0)
        self.assertTrue((target / "index.html").is_file())
        self.assertFalse(self.view.exists())
        empty = Path(self._tmp.name) / "empty"
        empty.mkdir()
        proc = subprocess.run([sys.executable, str(SCRIPTS / "beacon_view.py"), "--root", str(empty)],
                              capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("No .beacon/ folder", proc.stdout)

    def test_no_bytecode_is_left_in_the_skill_folder(self):
        cache = SCRIPTS / "__pycache__"
        shutil.rmtree(cache, ignore_errors=True)
        self.render(FORMAT_2)
        self.assertFalse(cache.exists())


if __name__ == "__main__":
    unittest.main()
