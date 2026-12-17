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
import beacon_view  # noqa: E402  (test_beacon_state puts scripts/ on the path)

REPO = Path(__file__).resolve().parents[2]
SCRIPTS = REPO / "skills" / "dev" / "beacon-dev-workflow" / "scripts"


class TextTest(unittest.TestCase):
    def test_marks(self):
        for text, html in [
            ("no `__pycache__` here", "no <code>__pycache__</code> here"),
            ("**use `a|b` now** and ~~not this~~", "<strong>use <code>a|b</code> now</strong> and <s>not this</s>"),
            ("`**kwargs` and `<b>`", "<code>**kwargs</code> and <code>&lt;b&gt;</code>"),
            ("see [the plan](PLAN.md)", "see the plan"),
            ("a < b & c", "a &lt; b &amp; c"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(beacon_view.inline(text), html)
        self.assertEqual(beacon_view.plain('**a** `b` "c"'), "a b &quot;c&quot;")

    def test_shortened_text_has_no_open_mark(self):
        self.assertEqual(beacon_view.shorten("abc `def ghi` jkl", 8), "abc def…")
        self.assertEqual(beacon_view.shorten("short", 8), "short")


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

    def test_guessed_dates_are_marked_and_stated_ones_are_not(self):
        self.render(FORMAT_2)
        self.assertNotIn("日期推定", self.page("history.html"))
        files = dict(FORMAT_2)
        files["done/part-002-login/part-002-slice-001-done-current.md"] = "# x\n\nChecked on 2026-01-12.\n"
        self.render(files)  # the TODO still states the date
        self.assertNotIn("日期推定", self.page("history.html"))
        files["parts/part-002-login/TODO.md"] = files["parts/part-002-login/TODO.md"].replace("done — 2026-01-12, def5678", "done")
        self.render(files)
        self.assertEqual(self.page("history.html").count("日期推定"), 1)

    def test_current_without_a_slice_id_is_still_shown(self):
        files = dict(FORMAT_2)
        files["CURRENT.md"] = "# CURRENT\n\nPart: part-002\nSlice: 重畫登入流程\nStatus: active\n"
        self.render(files)
        self.assertIn("重畫登入流程", self.page())
        self.assertNotIn("目前沒有進行中的 SLICE", self.page())

    def test_top_card_does_not_claim_more_than_it_knows(self):
        files = {k: v for k, v in FORMAT_2.items() if not k.startswith("incidents")}
        quiet = files["CURRENT.md"].split("## Waiting On User")[0]
        for current, shown, hidden in [
            (quiet.replace("blocked — waiting for a decision", "active"), "看不出有沒有事情在等你", "目前沒有等你處理的事"),
            (quiet.replace("blocked — waiting", "active") + "## Waiting On User\nNone\n", "目前沒有等你處理的事", "看不出有沒有事情在等你"),
            (quiet, "<li>waiting for a decision</li>", "等你處理"),
        ]:
            with self.subTest(shown=shown):
                self.render({**files, "CURRENT.md": current})
                self.assertIn(shown, self.page())
                self.assertNotIn(hidden, self.page())

    def test_open_incidents_are_listed(self):
        self.render(FORMAT_2)
        self.assertIn("<h2>未結事故</h2>", self.page())
        files = {**FORMAT_2, "incidents/incident-2026-01-13-part-002-slice-002-text.md": "# Incident: button text\n\nStatus: resolved\n"}
        self.render(files)
        self.assertNotIn("<h2>未結事故</h2>", self.page())

    def test_many_finished_parts_are_folded(self):
        self.render(FORMAT_2)
        self.assertNotIn("已完成的 PART", self.page())
        rows = "".join(f"| part-{n:03}-old | done — 2025-12-{n - 90:02} | Old work {n} | x | y |\n" for n in range(100, 104))
        self.render({**FORMAT_2, "PLAN.md": FORMAT_2["PLAN.md"] + rows})
        html = self.page()
        self.assertIn("已完成的 PART（5）", html)
        self.assertLess(html.index("Old work 103"), html.index("Login form with"))  # folded first, then the current PART

    def test_shelved_work_and_contradictions_are_shown(self):
        files = dict(FORMAT_2)
        files["done/part-002-login/part-002-slice-003-shelved-current.md"] = "# Shelved\n"
        files["parts/part-002-login/TODO.md"] = files["parts/part-002-login/TODO.md"].replace(
            "Status: planned", "Status: deferred — 2026-01-21").replace("Status: done — 2026-01-12, def5678", "Status: active")
        proc = self.render(files)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("SLICE 停下", self.page())
        self.assertIn("已經封存到 done/", self.page())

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
