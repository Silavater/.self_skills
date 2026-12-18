"""Tests for skills/dev/beacon-dev-workflow/scripts/beacon_view.py (the progress page).

Run from the repository root:
  python -m unittest discover -s tests/beacon-dev-workflow -v
"""
import datetime
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
from test_beacon_state import FORMAT_2, make_project  # noqa: E402  (same folder, added by discover -s)
import beacon_state  # noqa: E402  (test_beacon_state puts scripts/ on the path)
import beacon_view  # noqa: E402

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


class MarkdownTest(unittest.TestCase):
    def test_structure_is_kept_and_text_is_escaped(self):
        html = beacon_view.markdown(
            "# Title\n\nSome **bold** and <b>raw</b>\nwrapped line.\n\n- [x] done\n  more of it\n  - [ ] nested\n1. first\n\n"
            "> quoted <i>\n\n| A | B |\n| --- | --- |\n| `a|b` | <x> |\n\n```sh\n<script>alert(1)</script>\n```\n\n---\n")
        for part in ("<h3>Title</h3>", "<p>Some <strong>bold</strong> and &lt;b&gt;raw&lt;/b&gt; wrapped line.</p>",
                     '<div class="li" style="--d:0"><span aria-hidden="true">☑</span><span>done more of it</span></div>',
                     '<div class="li" style="--d:1"><span aria-hidden="true">☐</span><span>nested</span></div>',
                     '<span aria-hidden="true">•</span><span>first</span>', "<blockquote>quoted &lt;i&gt;</blockquote>",
                     "<tr><th>A</th><th>B</th></tr><tr><td><code>a|b</code></td><td>&lt;x&gt;</td></tr>",
                     "<pre><code>&lt;script&gt;alert(1)&lt;/script&gt;</code></pre>", "<hr>"):
            with self.subTest(part=part):
                self.assertIn(part, html)
        self.assertNotIn("<script", html)

    def test_field_lines_stay_apart(self):
        self.assertEqual(beacon_view.markdown("Part: part-001\nStatus: done —\n2026-01-05\n狀態：完成"),
                         "<p>Part: part-001<br>Status: done — 2026-01-05<br>狀態：完成</p>")

    def test_unclosed_code_block_still_ends(self):
        self.assertEqual(beacon_view.markdown("```\ncode"), "<pre><code>code</code></pre>")


class TimelineTest(unittest.TestCase):
    """The steps of the timeline, rendered on a fixed day."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def steps(self, files, limit=None, day=(2026, 1, 20)):
        """[(kind, html of the step)] in order."""
        state = beacon_state.load_state(make_project(self.root, files))
        html = beacon_view.Page(state, self.root, datetime.datetime(*day)).timeline_card(limit)
        return re.findall(r'<li class="step (\w+)"[^>]*>(.*?</div></div>|.*?)(?=<li class="step|</ol>)', html, re.S)

    def test_past_now_and_next_in_order(self):
        steps = self.steps(FORMAT_2)
        self.assertEqual([kind for kind, _ in steps], ["lanes", "past", "past", "past", "past", "now", "next"])
        texts = [text for _, text in steps]
        for number, words in [(1, ("1/5", "part-001-setup", "Create the repo", "PART 完成")), (2, ("1/10", "Flaky logout")),
                              (3, ("1/12", "Session storage", "Dark mode")), (4, ("1/13", "事故開啟", "button text")),
                              (5, ("現在 1/20", "Login form", "1/2", "等你處理 3 件", "未結事故 1 件")), (6, ("接下來", "Polish", "part-003-later"))]:
            for word in words:
                with self.subTest(step=number, word=word):
                    self.assertIn(word, texts[number])
        self.assertNotIn("Login form", texts[6])  # the current slice is not "next"
        self.assertIn('<i class="critical" data-icon="!"', texts[4])  # the mark on the axis itself

    def test_one_step_per_day_and_part(self):
        files = {**FORMAT_2, "done/part-002-login/part-002-slice-003-done-current.md": "Completed: 2026-01-12\n",
                 "done/part-001-setup/part-001-slice-002-done-current.md": "Completed: 2026-01-12\n\n# Late fix\n"}
        same_day = [text for kind, text in self.steps(files) if "1/12" in text]
        self.assertEqual(len(same_day), 2)
        self.assertIn("Late fix", same_day[0])  # PARTs keep the order of the PLAN
        self.assertTrue("Session storage" in same_day[1] and "Polish" in same_day[1])

    def test_long_pauses_are_written_on_the_axis(self):
        self.assertNotIn("gap", [kind for kind, _ in self.steps(FORMAT_2)])
        self.assertIn("隔 28 天", "".join(text for kind, text in self.steps(FORMAT_2, day=(2026, 2, 10)) if kind == "gap"))
        self.assertIn("隔 5 個月", "".join(text for kind, text in self.steps(FORMAT_2, day=(2026, 6, 12)) if kind == "gap"))

    def test_overview_keeps_the_newest_steps(self):
        steps = self.steps(FORMAT_2, limit=2)
        self.assertEqual([kind for kind, _ in steps], ["lanes", "gap", "past", "past", "now", "next"])
        self.assertIn("更早的 2 格", steps[1][1])
        self.assertIn("1/13", steps[3][1])

    def test_end_of_a_part_is_never_folded(self):
        files = dict(FORMAT_2)
        for number in range(2, 12):
            files[f"done/part-001-setup/part-001-slice-{number:03}-done-current.md"] = f"Completed: 2026-01-05\n\n# Step {number}\n"
        first = self.steps(files)[1][1]
        self.assertIn("還有 5 個", first)
        self.assertGreater(first.index("PART 完成"), first.index("</details>"))

    def test_undated_work_comes_first_and_a_quiet_project_still_has_a_now(self):
        steps = self.steps({"PLAN.md": "# Plan\n\n| PART | Status | Goal |\n|---|---|---|\n| part-001 | done | x |\n",
                            "CURRENT.md": "# CURRENT\n\nStatus: planning-only\n"})
        self.assertEqual([kind for kind, _ in steps], ["past", "now"])  # no lanes: nothing happened below the axis
        self.assertIn("日期不明", steps[0][1])
        self.assertIn("沒有進行中的 SLICE", steps[1][1])
        self.assertEqual([kind for kind, _ in self.steps({"PLAN.md": "# Plan\n"})][-1], "now")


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

    def body(self, name="index.html"):
        """The page without its side panels."""
        return self.page(name).split("<aside")[0]

    def test_every_tab_is_written_and_linked(self):
        proc = self.render(FORMAT_2)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        for file, label, _ in beacon_view.TABS:
            with self.subTest(file=file):
                html = self.page(file)
                for other, _, _ in beacon_view.TABS:
                    self.assertIn(f'<a href="{other}"', html)
                self.assertEqual(html.count("aria-current"), 2)  # the style rule and this tab
                self.assertIn(f'<a href="{file}" aria-current=page>{label}', html)

    def test_overview(self):
        self.render(FORMAT_2)
        html = self.page()
        for text in ("等你處理", "Which button text?", "決策", "驗收", "Pick the button text.",  # waiting + incident approval
                     "Login form", "part-002-login", "卡住", "Button text undecided", "通過",  # current work
                     "時間軸", "現在", "接下來", "PART 進度", "1/3 · SLICE 2/4"):
            self.assertIn(text, html)
        self.assertNotIn("格式提醒", html)  # nothing to warn about

    def test_history_lists_every_event_by_month(self):
        self.render(FORMAT_2)
        html = self.body("history.html")
        self.assertIn("2026 年 1 月", html)
        self.assertEqual(html.count('class="event"'), 6)

    def test_parts_and_backlog_tabs(self):
        self.render(FORMAT_2)
        for text in ("Session storage", "Polish", "part-003-later", "1/3"):
            self.assertIn(text, self.page("parts.html"))
        for text in ("Flaky logout", "觀察中", "最後出現 2026-01-15"):
            self.assertIn(text, self.page("backlog.html"))

    def test_talk_tab_lists_what_is_undecided(self):
        design = "# DESIGN\n\n## Open Questions\n\n- Keep a `remember me` box?\n"
        self.render({**FORMAT_2, "parts/part-002-login/DESIGN.md": design, "parts/part-001-setup/DESIGN.md": design.replace("remember me", "old topic")})
        html = self.page("talk.html")
        self.assertIn("Keep a <code>remember me</code> box?", html)
        self.assertNotIn("old topic", html)  # its PART is finished
        self.assertIn("Which button text?", html)
        self.assertIn('溝通<b class="num alert">4</b>', html)  # three items wait, one question is open

    def test_content_is_escaped(self):
        files = dict(FORMAT_2)
        files["BACKLOG.md"] = files["BACKLOG.md"].replace("Flaky logout", "<script>alert(1)</script>")
        files["CURRENT.md"] = files["CURRENT.md"].replace("Which button text?", 'x" onmouseover="alert(2)')
        self.render(files)
        html = "".join(self.page(file) for file, _, _ in beacon_view.TABS)
        self.assertNotIn("<script", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertNotIn('onmouseover="alert', html)

    def test_page_is_self_contained_and_ignored_by_git(self):
        self.render(FORMAT_2)
        html = "".join(self.page(file) for file, _, _ in beacon_view.TABS)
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
        self.assertEqual(self.body("history.html").count("日期推定"), 2)  # on the timeline and in the list
        files["done/part-002-login/part-002-slice-001-done-current.md"] = "Completed: 2026-01-12 (estimated: header)\n\n# x\n"
        self.render(files)  # a migration wrote the guess down; it stays a guess
        self.assertEqual(self.body("history.html").count("日期推定"), 2)

    def test_current_without_a_slice_id_is_still_shown(self):
        files = dict(FORMAT_2)
        files["CURRENT.md"] = "# CURRENT\n\nPart: part-002\nSlice: 重畫登入流程\nStatus: active\n"
        self.render(files)
        self.assertIn("重畫登入流程", self.body())  # not only in the CURRENT panel
        self.assertNotIn("目前沒有進行中的 SLICE", self.body())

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

    def test_every_link_opens_a_panel_on_the_same_page(self):
        self.render(FORMAT_2)
        for file, _, _ in beacon_view.TABS:
            with self.subTest(file=file):
                html = self.page(file)
                links, panels = set(re.findall(r'href="#(d-[0-9a-f]+)"', html)), re.findall(r'<section id="(d-[0-9a-f]+)" class="detail"', html)
                self.assertEqual(len(panels), len(set(panels)))
                self.assertEqual(links, set(panels))
                self.assertEqual(html.count('href="#close"'), len(panels))

    def test_panels_show_the_markdown_they_come_from(self):
        files = dict(FORMAT_2)
        files["done/part-002-login/part-002-slice-001-done-current.md"] = (
            "Completed: 2026-01-12\n\n# part-002-slice-001\n\n## Delivered\n- [x] store the session <safely>\n" + "filler\n" * 200)
        files["BACKLOG.md"] = files["BACKLOG.md"].replace("Logout sometimes keeps the session.", "Logout sometimes keeps the session. " + "Long words. " * 40 + "THE END")
        self.render(files)
        overview = self.page()
        at = overview.index("<h2>Session storage</h2>")
        panel = overview[overview.rindex("<section", 0, at):overview.index("</section>", at)]
        for text in ("SLICE 完成 · part-002-slice-001", "<h4>Delivered</h4>", "store the session &lt;safely&gt;", "開啟原檔", "後面還有 47 行"):
            self.assertIn(text, panel)
        self.assertEqual(panel.count("filler"), beacon_view.DETAIL_LINES - 6)  # the six lines above the filler come first
        self.assertIn("THE END", self.page("backlog.html").split("<aside")[1])  # the list shortens it, the panel does not
        self.assertNotIn("THE END", self.body("backlog.html"))

    def test_talk_tab_lists_the_answers(self):
        current = FORMAT_2["CURRENT.md"].replace("- [decision] Which button text?", "- [x] [decision] Which button text? → **Sign in** (2026-01-14)")
        self.render({**FORMAT_2, "CURRENT.md": current})
        html = self.body("talk.html")
        self.assertIn("你回答過的 <span class=\"small muted num\">（1）</span>", html)
        self.assertIn("→ <strong><strong>Sign in</strong> (2026-01-14)</strong>", html)
        self.assertNotIn("Which button text?</div><span class=\"chip\">決策", html)  # no longer waiting
        self.assertIn("出處", html)

    def test_events_tab(self):
        self.render(FORMAT_2)
        html = self.body("events.html")
        for text in ("未結事故", "button text", "事故開啟", "Flaky logout", "Dark mode"):
            self.assertIn(text, html)
        self.assertNotIn("Session storage", html)  # finished work belongs to the history tab
        self.assertIn('事件<b class="num danger">3</b>', html)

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
