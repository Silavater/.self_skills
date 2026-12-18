"""Tests for skills/dev/beacon-dev-workflow/scripts/beacon_state.py (the .beacon/ reader).

Samples are written here; none come from real projects.

Run from the repository root:
  python -m unittest discover -s tests/beacon-dev-workflow -v
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "skills" / "dev" / "beacon-dev-workflow" / "scripts"))
import beacon_state  # noqa: E402

FORMAT_2 = {
    "PLAN.md": """# Beacon Plan

Beacon format: 2

## Project Goal

Ship the login page.

## PARTs

| PART | Status | Goal | Design | TODO |
| --- | --- | --- | --- | --- |
| part-001-setup | done — 2026-01-05 | Set up the repo | x | y |
| part-002-login | active | Login form with `a | b` choice | x | y |
| part-003-later | planned | Later work | — | — |
""",
    "CURRENT.md": """# CURRENT

Part: part-002-login
Slice: slice-002
Status: blocked — waiting for a decision

## Goal

Build the form.

## Allowed Scope
- [x] markup
- [ ] validation

## Verification Plan
- UnitTestCore: `python x`
- Manual QA: open the page and log in

## Waiting On User
- [decision] Which button text?
- [manual-qa] Check the form on a phone

## Current Blockers
- Button text undecided

## Recovery Incident
None
""",
    "BACKLOG.md": """# Beacon Backlog

## Items

### backlog-001: Flaky logout

Type: bug
Status: observing
Raised: 2026-01-10 · part-002-slice-001
Seen:
- 2026-01-11 once on Firefox
- 2026-01-15 again on Chrome
Escalate when: it happens twice in a week

Summary:
Logout sometimes keeps the session.

### backlog-002: Dark mode

Type: idea
Status: triage
Raised: 2026-01-12 · —

Summary:
Offer a dark theme.
""",
    "parts/part-001-setup/TODO.md": """# part-001 TODO（已結案）

| SLICE | Status |
| --- | --- |
| part-001-slice-001 Create the repo | done — 2026-01-05, abc1234 |
""",
    "parts/part-001-setup/DESIGN.md": "# part-001 DESIGN\n",
    "parts/part-002-login/TODO.md": """# part-002 TODO

## SLICE Map

### part-002-slice-001: Session storage

Status: done — 2026-01-12, def5678

Goal:
Store the session.

### part-002-slice-002: Login form

Status: active — 2026-01-13

Goal:
Build the form.

### part-002-slice-003: Polish

Status: planned
""",
    "parts/part-002-login/DESIGN.md": "# part-002 DESIGN\n",
    "done/part-001-setup/part-001-slice-001-done-current.md": "Completed: 2026-01-05\n\n# part-001-slice-001\n",
    "done/part-001-setup/part-001-done-todo.md": "Completed: 2026-01-05\n\n# part-001 TODO\n",
    "done/part-002-login/part-002-slice-001-done-current.md": "Completed: 2026-01-12\n\n# part-002-slice-001\n",
    "incidents/incident-2026-01-13-part-002-slice-002-text.md": """# Incident: button text

Status: open
Part: part-002
Slice: slice-002
Opened: 2026-01-13
Resolved:

## User Approval Required

Pick the button text.
""",
    "verification/results.json": json.dumps({"parts": {"part-002": {"slice-002": {
        "ranAt": "2026-01-14T10:00:00+08:00", "status": "passed", "commands": [{"run": "x", "status": "passed"}],
        "manualQa": [{"item": "log in", "status": "not-run"}]}}}}),
}


def make_project(root, files):
    for name, text in files.items():
        path = Path(root) / ".beacon" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return Path(root)


class BeaconStateTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name) / "sample-project"
        self.root.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def load(self, files):
        return beacon_state.load_state(make_project(self.root, files))

    def codes(self, state):
        return [w["code"] for w in state["warnings"]]


class StatusTest(unittest.TestCase):
    CASES = [
        # raw text, kind, keyword, date
        ("done — 2026-12-14, abc1234", "slice", "done", "2026-12-14"),
        ("done（2026-10-10，commit `abc`）", "slice", "done", "2026-10-10"),
        ("**done** 2026-09-11 — archived", "slice", "done", "2026-09-11"),
        ("**CLOSED 2026-09-15** — split in two", "slice", "done", "2026-09-15"),
        ("complete-with-incident", "slice", "done", None),
        ("completed (executed via script)", "slice", "done", None),
        ("in progress（fifth worker）", "slice", "active", None),
        ("**ACTIVE — slice-D running**", "slice", "active", None),
        ("planned / blocked on slice-002", "slice", "planned", None),
        ("**段一擱置（2026-11-16）**", "part", "deferred", "2026-11-16"),
        ("✅ done", "part", "done", None),
        ("planning-only; slices later", "part", "designing", None),
        ("idle — part-004 is done and archived", "current", "planning-only", None),
        ("**RESOLVED 2026-10-20** — re-ran", "incident", "resolved", "2026-10-20"),
        ("closed-superseded. The fix moved", "incident", "resolved", None),
        ("觀察中，等再次發生", "backlog", "observing", None),
        ("登記，之後再說", "backlog", "triage", None),
        ("[x] done (commit abc)", "slice", "done", None),
        ("~~planned~~ **done** 2026-03-02", "slice", "done", "2026-03-02"),
        ("superseded by slice-004", "slice", "abandoned", None),
        ("superseded", "backlog", "dropped", None),
        ("in-discussion (owner)", "backlog", "triage", None),
        ("watch", "backlog", "observing", None),
        ("design-partial", "part", "designing", None),
        ("候選 — 等排程", "slice", "planned", None),
        ("候選", "backlog", "triage", None),
    ]

    def test_known_spellings(self):
        for raw, kind, keyword, date in self.CASES:
            with self.subTest(raw=raw, kind=kind):
                self.assertEqual(beacon_state.normalize_status(raw, kind), (keyword, date))

    def test_unknown_or_negated_text_is_not_guessed(self):
        for raw, kind in [("未完成", "slice"), ("ruled（2026-07-01）", "part"), ("automated QA passed", "slice"),
                          ("尚未完成驗證", "slice"), ("", "slice")]:
            with self.subTest(raw=raw):
                self.assertIsNone(beacon_state.normalize_status(raw, kind)[0])


class Format2Test(BeaconStateTest):
    def test_plan_parts_and_slices(self):
        state = self.load(FORMAT_2)
        self.assertEqual((state["format"], state["goal"]), (2, "Ship the login page."))
        self.assertEqual([(p["key"], p["status"]) for p in state["parts"]],
                         [("part-001", "done"), ("part-002", "active"), ("part-003", "planned")])
        self.assertEqual(state["parts"][1]["goal"], "Login form with `a | b` choice")
        self.assertEqual([(s["id"], s["status"], s["title"]) for s in state["parts"][0]["slices"]],
                         [("slice-001", "done", "Create the repo")])
        self.assertEqual([s["status"] for s in state["parts"][1]["slices"]], ["done", "active", "planned"])
        self.assertEqual(state["parts"][1]["slices"][0]["goal"], "Store the session.")
        self.assertEqual((state["stats"]["slices"], state["stats"]["slicesDone"]), (4, 2))
        self.assertEqual(self.codes(state), [])

    def test_current_waiting_scope_and_result(self):
        current = self.load(FORMAT_2)["current"]
        self.assertEqual((current["part"], current["slice"], current["status"]), ("part-002", "slice-002", "blocked"))
        self.assertEqual([w["tag"] for w in current["waiting"]], ["decision", "manual-qa"])
        self.assertEqual([s["done"] for s in current["scope"]], [True, False])
        self.assertEqual(current["manualQa"], "open the page and log in")
        self.assertEqual(self.load(FORMAT_2)["result"]["status"], "passed")

    def test_timeline_is_newest_first_with_every_kind(self):
        timeline = self.load(FORMAT_2)["timeline"]
        self.assertEqual([e["date"] for e in timeline], sorted((e["date"] for e in timeline), reverse=True))
        self.assertEqual({e["kind"] for e in timeline},
                         {"part-done", "slice-done", "incident-open", "backlog-raised"})
        self.assertTrue(all(e["source"] == "field" for e in timeline))

    def test_backlog_observing_item(self):
        item = self.load(FORMAT_2)["backlog"][0]
        self.assertEqual((item["id"], item["type"], item["status"], item["raisedIn"], item["lastSeen"]),
                         ("backlog-001", "bug", "observing", "part-002-slice-001", "2026-01-15"))
        self.assertEqual(item["summary"], "Logout sometimes keeps the session.")

    def test_incident_waiting_for_approval(self):
        incident = self.load(FORMAT_2)["incidents"][0]
        self.assertEqual((incident["status"], incident["approval"]), ("open", "Pick the button text."))

    def test_missing_completed_date_is_reported_and_falls_back(self):
        files = dict(FORMAT_2)
        files["done/part-002-login/part-002-slice-001-done-current.md"] = "# part-002-slice-001\n\nno date here\n"
        state = self.load(files)
        self.assertIn("done-missing-completed", self.codes(state))
        event = next(e for e in state["timeline"] if e["slice"] == "slice-001" and e["part"] == "part-002")
        self.assertEqual((event["date"], event["source"]), ("2026-01-12", "status"))

    def test_estimated_completed_line_is_kept_as_a_guess(self):
        files = dict(FORMAT_2)
        files["done/part-002-login/part-002-slice-001-done-current.md"] = "Completed: 2026-01-11 (estimated: git)\n\n# x\n"
        files["done/part-001-setup/part-001-done-todo.md"] = "Completed: 2026-01-04 (推定：slices)\n\n# part-001 TODO\n"
        state = self.load(files)
        self.assertNotIn("done-missing-completed", self.codes(state))
        event = next(e for e in state["timeline"] if e["slice"] == "slice-001" and e["part"] == "part-002")
        self.assertEqual((event["date"], event["source"]), ("2026-01-11", "estimated"))
        closing = next(e for e in state["timeline"] if e["kind"] == "part-done" and e["part"] == "part-001")
        self.assertEqual((closing["date"], closing["source"]), ("2026-01-04", "estimated"))  # not replaced by its slices

    def test_as_format_previews_the_format_2_checks(self):
        files = dict(FORMAT_2)
        files["PLAN.md"] = FORMAT_2["PLAN.md"].replace("Beacon format: 2\n", "")
        del files["done/part-002-login/part-002-slice-001-done-current.md"]
        root = make_project(self.root, files)
        plain = beacon_state.load_state(root)
        self.assertIn("format-1", self.codes(plain))
        self.assertNotIn("done-not-archived", self.codes(plain))
        preview = beacon_state.load_state(root, as_format=2)
        self.assertEqual(preview["format"], 1)
        self.assertNotIn("format-1", self.codes(preview))
        self.assertIn("done-not-archived", self.codes(preview))

    def test_closed_parts_are_not_checked_for_archives(self):
        files = dict(FORMAT_2)
        del files["done/part-001-setup/part-001-slice-001-done-current.md"]
        self.assertNotIn("done-not-archived", self.codes(self.load(files)))  # part-001 is done: history


class SliceSpellingTest(unittest.TestCase):
    def one(self, text):
        slices = beacon_state.parse_slices(text, "part-001")
        self.assertEqual(len(slices), 1, slices)
        item = slices[0]
        return item["id"], item["title"], item["status"], item["date"]

    def test_status_at_the_end_of_the_heading(self):
        cases = [
            ("## slice-001 — Import — DONE", ("slice-001", "Import", "done", None)),
            ("### slice-A：Trace（step 1）— [x] done 2026-01-08（commit abc）", ("slice-a", "Trace（step 1）", "done", "2026-01-08")),
            ("### part-001-slice-002: Queue - blocked (writer)", ("slice-002", "Queue", "blocked", None)),
            ("### slice-003 — DONE", ("slice-003", "", "done", None)),
            ("### slice-004: Export ✅", ("slice-004", "Export", "done", None)),
            ("### slice-005 — Later — [ ]", ("slice-005", "Later", "planned", None)),
        ]
        for heading, expected in cases:
            with self.subTest(heading=heading):
                self.assertEqual(self.one(heading + "\n\n- [x] step\n"), expected)

    def test_title_words_are_not_taken_for_a_status(self):
        for heading, title in [("### slice-001: Publish — done right", "Publish — done right"),
                               ("### slice-002: Order it well-done", "Order it well-done"),
                               ("### slice-003: Blocked users list", "Blocked users list")]:
            with self.subTest(heading=heading):
                self.assertEqual(self.one(heading + "\n")[1:3], (title, None))

    def test_unclear_heading_status_keeps_its_text(self):
        item = beacon_state.parse_slices("## slice-D — Writer — [x] code done (owner check pending)\n", "part-001")[0]
        self.assertEqual((item["title"], item["status"], item["statusRaw"]), ("Writer", None, "code done (owner check pending)"))

    def test_status_field_wins_over_the_heading(self):
        self.assertEqual(self.one("### slice-001: Import — done\n\nStatus: active\n"), ("slice-001", "Import — done", "active", None))

    def test_quoted_status_with_the_date_in_the_label(self):
        self.assertEqual(self.one("## slice-A — Notes\n> **狀態（2026-01-17）**：**DONE**——works\n")[2:], ("done", "2026-01-17"))
        self.assertEqual(self.one("## slice-B — Core\n> **狀態：DONE（2026-01-18）**：deployed\n")[2:], ("done", "2026-01-18"))
        self.assertEqual(self.one("## slice-C — Engine\n狀態機設計：done later\n")[2], None)

    def test_sub_slices_are_separate_and_nested_notes_are_not(self):
        text = ("## slice-007 — Gate\nStatus: done\n\n### slice-007 wrap-up\nnotes\n\n"
                "## slice-007-recovery — Fix\nStatus: active\n\n## slice-005-alt.1 — Study\nStatus: planned\n")
        self.assertEqual([(s["id"], s["status"]) for s in beacon_state.parse_slices(text, "part-001")],
                         [("slice-007", "done"), ("slice-007-recovery", "active"), ("slice-005-alt.1", "planned")])

    def test_goal_under_its_own_heading(self):
        item = beacon_state.parse_slices("## slice-0 — Probe\n### Goal\nLearn what\nworks.\n### Scope\n- x\n", "part-001")[0]
        self.assertEqual(item["goal"], "Learn what works.")


class DisplayTextTest(BeaconStateTest):
    def test_markdown_marks_survive(self):
        files = dict(FORMAT_2)
        files["CURRENT.md"] = files["CURRENT.md"].replace("- [x] markup", "- [x] no `__pycache__` in **scripts**")
        files["parts/part-002-login/TODO.md"] = files["parts/part-002-login/TODO.md"].replace("Login form", "Run `x.py`")
        state = self.load(files)
        self.assertEqual(state["current"]["scope"][0]["text"], "no `__pycache__` in **scripts**")
        self.assertEqual(state["parts"][1]["slices"][1]["title"], "Run `x.py`")

    def test_answered_items_become_decisions(self):
        current = FORMAT_2["CURRENT.md"].replace(
            "- [manual-qa] Check the form on a phone", "- [x] [manual-qa] Check the form on a phone → passed (2026-01-14)\n- [ ] [input] The logo file")
        state = self.load({**FORMAT_2, "CURRENT.md": current, "done/part-002-login/part-002-slice-001-done-current.md":
                           "Completed: 2026-01-12\n\n## Waiting On User\n- [x] [decision] Keep sessions? → Yes, 30 days (2026-01-11)\n"
                           "- [x] [decision] Keep sessions? → Yes, 30 days (2026-01-11)\n- [x] [approval] Ship it\n"})
        self.assertEqual([(w["tag"], w["text"]) for w in state["current"]["waiting"]], [("decision", "Which button text?"), ("input", "The logo file")])
        self.assertEqual([(d["tag"], d["question"], d["answer"], d["date"], d["path"].split("/")[-1]) for d in state["decisions"]], [
            ("manual-qa", "Check the form on a phone", "passed (2026-01-14)", "2026-01-14", "CURRENT.md"),
            ("decision", "Keep sessions?", "Yes, 30 days (2026-01-11)", "2026-01-11", "part-002-slice-001-done-current.md"),
            ("approval", "Ship it", "", None, "part-002-slice-001-done-current.md"),  # checked without a written answer
        ])

    def test_wrapped_list_items_are_read_to_the_end(self):
        files = dict(FORMAT_2)
        files["CURRENT.md"] = files["CURRENT.md"].replace(
            "- [decision] Which button text?", "- [decision] Which button text?\n  - Sign in\n  - Log in\n  Answer before Friday.")
        files["CURRENT.md"] = files["CURRENT.md"].replace("- [ ] validation", "- [ ] 檢查輸入\n  與錯誤訊息")
        current = self.load(files)["current"]
        self.assertEqual(current["waiting"][0]["text"], "Which button text? · Sign in · Log in Answer before Friday.")
        self.assertEqual([w["tag"] for w in current["waiting"]], ["decision", "manual-qa"])
        self.assertEqual(current["scope"][1]["text"], "檢查輸入與錯誤訊息")

    def test_paragraph_brings_the_list_it_introduces(self):
        self.assertEqual(beacon_state.first_paragraph("Two goals:\n\n- speed；\n- size\n\nMore."), "Two goals: speed · size")
        self.assertEqual(beacon_state.first_paragraph("One goal.\n\n- not this"), "One goal.")
        self.assertEqual(beacon_state.first_paragraph("## Next\ntext"), "")

    def test_code_blocks_are_not_read_as_structure(self):
        state = self.load({
            "PLAN.md": "# Plan\n\n## Project Goal\n\n### Round 2\n\nFour steps:\n\n```txt\n1. one\n```\n\nAnother paragraph.\n",
            "BACKLOG.md": "# Backlog\n\n### backlog-001: Export\n\n```sh\n# a comment\n### not a heading\nStatus: dropped\n```\n\nStatus: triage\n",
        })
        self.assertEqual(state["goal"], "Four steps:")
        self.assertEqual([(i["id"], i["status"]) for i in state["backlog"]], [("backlog-001", "triage")])

    def test_unpaired_mark_is_dropped(self):
        self.assertEqual(beacon_state.shown("Title**"), "Title")
        self.assertEqual(beacon_state.shown("`a` and `b"), "`a` and b")

    def test_empty_words(self):
        for text in ("None", "none.", "無", "無。", "無 active slice", "N/A", "—", "", "None — nothing is blocked", "No blockers.",
                     "(none active — part-004 complete)"):
            with self.subTest(text=text):
                self.assertTrue(beacon_state.is_empty(text))
        for text in ("無法連線到伺服器", "Nonetheless it fails", "（等使用者決定）", "No disk space left", "沒有權限"):
            with self.subTest(text=text):
                self.assertFalse(beacon_state.is_empty(text))


class ArchiveTest(BeaconStateTest):
    """done/ files: what they prove, and which date is the finish date."""

    def events(self, files):
        state = self.load({**FORMAT_2, **files})
        return state, {(e["part"], e["slice"] or "PART"): e for e in state["timeline"] if e["kind"] in ("slice-done", "slice-stopped", "part-done")}

    def test_start_date_is_not_the_finish_date(self):
        _, events = self.events({"done/part-002-login/part-002-slice-001-done-current.md":
                                 "# CURRENT\n\nStatus: active（2026-01-06 start）\nPromoted: 2026-01-06\n"})
        self.assertEqual((events["part-002", "slice-001"]["date"], events["part-002", "slice-001"]["source"]), ("2026-01-12", "status"))

    def test_start_dates_are_skipped_when_guessing(self):
        _, events = self.events({
            "parts/part-002-login/TODO.md": FORMAT_2["parts/part-002-login/TODO.md"].replace("done — 2026-01-12, def5678", "done"),
            "done/part-002-login/part-002-slice-001-done-current.md":
                "# CURRENT\n\nStatus: active（2026-01-06）\nPromoted: 2026-01-07\n\nChecked on 2026-01-13.\n"})
        self.assertEqual((events["part-002", "slice-001"]["date"], events["part-002", "slice-001"]["source"]), ("2026-01-13", "header"))

    def test_date_in_the_archived_status_counts_as_stated(self):
        _, events = self.events({"done/part-002-login/part-002-slice-001-done-current.md": "# x\n\nStatus: done(2026-01-11)\n"})
        self.assertEqual((events["part-002", "slice-001"]["date"], events["part-002", "slice-001"]["source"]), ("2026-01-11", "status"))

    def test_archive_fills_in_a_missing_status(self):
        todo = FORMAT_2["parts/part-002-login/TODO.md"].replace("Status: done — 2026-01-12, def5678\n", "")
        state, _ = self.events({"parts/part-002-login/TODO.md": todo})
        self.assertEqual(state["parts"][1]["slices"][0]["status"], "done")

    def test_shelved_snapshot_is_not_a_finished_slice(self):
        todo = FORMAT_2["parts/part-002-login/TODO.md"] + "\n### part-002-slice-004: Themes\n\nStatus: deferred — 2026-01-20\n"
        state, events = self.events({
            "parts/part-002-login/TODO.md": todo,
            "done/part-002-login/part-002-slice-004-shelved-current.md": "# Shelved (2026-01-20)\n",
        })
        self.assertEqual((events["part-002", "slice-004"]["kind"], events["part-002", "slice-004"]["date"]), ("slice-stopped", "2026-01-20"))
        self.assertEqual(state["stats"]["slicesDone"], 2)

    def test_part_closing_files(self):
        for name in ("part-003-done.md", "CURRENT-part-003-final.md", "PART.md"):
            with self.subTest(name=name):
                files = {f"done/part-003-later/{name}": "Completed: 2026-02-01\n",
                         "PLAN.md": FORMAT_2["PLAN.md"].replace("| part-003-later | planned |", "| part-003-later | |")}
                state, events = self.events(files)
                self.assertEqual((state["parts"][2]["status"], events["part-003", "PART"]["date"]), ("done", "2026-02-01"))
                (self.root / ".beacon/done/part-003-later" / name).unlink()

    def test_archived_slice_todo_does_not_close_the_part(self):
        state, events = self.events({
            "PLAN.md": FORMAT_2["PLAN.md"].replace("| part-003-later | planned |", "| part-003-later | |"),
            "done/part-003-later/part-003-slice-001-done-todo.md": "Completed: 2026-02-01\n"})
        self.assertIsNone(state["parts"][2]["status"])
        self.assertNotIn(("part-003", "PART"), events)

    def test_sub_slice_and_other_finished_work_get_their_own_event(self):
        _, events = self.events({
            "done/part-002-login/part-002-slice-001-recovery-done-current.md": "Completed: 2026-01-13\n\n# CURRENT\n\n## Goal\n\nRepair the store.\n",
            "done/part-002-login/part-002-fb1-done.md": "Completed: 2026-01-14\n\n# Feedback round\n",
            "done/part-002-login/slice-001-verification-report.md": "# Report 2026-01-12\n",
        })
        self.assertEqual(events["part-002", "slice-001"]["title"], "Session storage")
        self.assertEqual(events["part-002", "slice-001-recovery"]["title"], "Repair the store.")
        self.assertEqual(events["part-002", "fb1"]["title"], "Feedback round")
        self.assertEqual(len(events), 5)  # two slices, two extras, one PART

    def test_finished_slice_without_an_archive_is_still_on_the_timeline(self):
        todo = FORMAT_2["parts/part-002-login/TODO.md"].replace("Status: planned", "Status: done — 2026-01-19")
        state, events = self.events({"parts/part-002-login/TODO.md": todo})
        self.assertEqual((events["part-002", "slice-003"]["date"], events["part-002", "slice-003"]["path"]),
                         ("2026-01-19", ".beacon/parts/part-002-login/TODO.md"))
        self.assertEqual(self.codes(state), ["done-not-archived"])
        undated = {"parts/part-002-login/TODO.md": todo.replace("done — 2026-01-19", "done")}
        self.assertNotIn(("part-002", "slice-003"), self.events(undated)[1])

    def test_items_know_where_they_are_written(self):
        state, _ = self.events({})
        todo = FORMAT_2["parts/part-002-login/TODO.md"].split("\n")
        first = state["parts"][1]["slices"][0]["lines"]
        self.assertEqual(todo[first[0]], "### part-002-slice-001: Session storage")
        self.assertEqual(todo[first[1]], "### part-002-slice-002: Login form")
        table = FORMAT_2["parts/part-001-setup/TODO.md"].split("\n")
        row = state["parts"][0]["slices"][0]["lines"]
        self.assertTrue(table[row[0]].startswith("| part-001-slice-001"))
        backlog = FORMAT_2["BACKLOG.md"].split("\n")
        span = state["backlog"][0]["lines"]
        self.assertEqual((backlog[span[0]], backlog[span[1]]), ("### backlog-001: Flaky logout", "### backlog-002: Dark mode"))

    def test_open_questions_of_unfinished_parts(self):
        design = "# DESIGN\n\n## Open Questions\n\n- Which size?\n- ~~Which color?~~ → blue (2026-01-03)\n- [x] Which font? → Inter\n- None\n"
        state, _ = self.events({"parts/part-001-setup/DESIGN.md": design, "parts/part-002-login/DESIGN.md": design})
        self.assertEqual([p["questions"] for p in state["parts"]], [[], ["Which size?"], []])

    def test_contradicting_statuses_are_reported(self):
        todo = FORMAT_2["parts/part-002-login/TODO.md"].replace("Status: done — 2026-01-12, def5678", "Status: active")
        files = {"parts/part-002-login/TODO.md": todo}
        self.assertEqual(self.codes(self.events(files)[0]), ["archived-not-done"])
        for slice_id, codes in [("slice-001", ["current-mismatch"]), ("slice-003", ["current-mismatch"]), ("slice-002", [])]:
            with self.subTest(current=slice_id):
                current = FORMAT_2["CURRENT.md"].replace("Slice: slice-002", f"Slice: {slice_id}")
                restored = {"CURRENT.md": current, "parts/part-002-login/TODO.md": FORMAT_2["parts/part-002-login/TODO.md"]}
                self.assertEqual(self.codes(self.events(restored)[0]), codes)
        files["PLAN.md"] = FORMAT_2["PLAN.md"].replace("| part-002-login | active |", "| part-002-login | done — 2026-01-30 |")
        self.assertEqual(self.codes(self.events(files)[0]), ["archived-not-done", "open-slice-in-done-part", "open-slice-in-done-part"])


class DriftTest(BeaconStateTest):
    def test_current_without_a_slice_id(self):
        state = self.load({"CURRENT.md": "# CURRENT\n\nPart: part-002\nSlice: 重畫登入流程 `abc1234`\nStatus: in progress\n"})
        current = state["current"]
        self.assertEqual((current["part"], current["slice"], current["sliceText"]), ("part-002", None, "重畫登入流程 `abc1234`"))
        idle = self.load({"CURRENT.md": "# CURRENT\n\nPart: (none active — part-004 complete, next one open)\n"})["current"]
        self.assertIsNone(idle["part"])
        closed = self.load({"CURRENT.md": "# CURRENT\n\nStatus: planning-only — part-012 is closed\n"})["current"]
        self.assertEqual((closed["part"], closed["status"]), (None, "planning-only"))

    def test_backlog_without_ids(self):
        items = self.load({"BACKLOG.md": "# Backlog\n\n## Items\n\n### `--quiet` still prints\n\nSeen twice.\n\n### ✅ Crash on start\n\nFixed.\n\n"
                                         "### Old table\n\n> ✅ **已處理 2026-02-02。** gone\n\n## Deferred by the owner, 2026-02-01\n\n### `BUG-12`'s cause\n\nText.\n"})["backlog"]
        self.assertEqual([(i["id"], i["title"], i["status"]) for i in items],
                         [("", "`--quiet` still prints", None), ("", "Crash on start", "done"), ("", "Old table", "done"),
                          ("", "`BUG-12`'s cause", "deferred")])

    def test_backlog_ids_decide_the_item_level(self):
        items = self.load({"BACKLOG.md": "# Backlog\n\n## backlog-001: Export\n\nStatus: triage\n\n### Background\n\nText.\n\n"
                                         "## backlog-002: Import\n\nStatus: done\n"})["backlog"]
        self.assertEqual([(i["id"], i["status"]) for i in items], [("backlog-001", "triage"), ("backlog-002", "done")])

    def test_format_1_spellings(self):
        state = self.load({
            "PLAN.md": "# Plan\n\n| PART | 狀態 | Goal |\n|---|---|---|\n| part-012.5 | **done**（2026-07-02） | Half step |\n"
                       "| part-013 | **ruled**（2026-07-10） | Decision only |\n",
            "CURRENT.md": "# CURRENT\n\nState: **active — part-013 slice-B 開工**（2026-07-11）\n\n## Waiting\n",
            "BACKLOG.md": "# BACKLOG\n\n### BL-055 回覆延遲\n\n**狀態（7/10）：觀察中**\n\n偶爾超過十秒。\n",
            "parts/part-013/TODO.md": "# TODO\n\n### slice-A — first\n\nStatus: done\n\n### slice-B — second\n\nStatus: ACTIVE\n",
            "done/part-013/slice-A-done.md": "# slice-A\n\nno date\n",
        })
        self.assertEqual(state["format"], 1)
        self.assertEqual([(p["key"], p["status"]) for p in state["parts"]], [("part-012.5", "done"), ("part-013", None)])
        self.assertEqual((state["current"]["part"], state["current"]["slice"], state["current"]["status"]),
                         ("part-013", "slice-b", "active"))
        self.assertEqual([(s["id"], s["status"]) for s in state["parts"][1]["slices"]],
                         [("slice-a", "done"), ("slice-b", "active")])
        item = state["backlog"][0]
        self.assertEqual((item["id"], item["status"], item["summary"]), ("BL-055", "observing", "偶爾超過十秒。"))
        self.assertIn("unknown-status", self.codes(state))
        self.assertIn("format-1", self.codes(state))
        event = next(e for e in state["timeline"] if e["kind"] == "slice-done")
        self.assertEqual((event["date"], event["source"]), (None, "unknown"))

    def test_part_folder_missing_from_plan(self):
        files = dict(FORMAT_2)
        files["parts/part-009-extra/TODO.md"] = "# TODO\n"
        self.assertIn("part-not-in-plan", self.codes(self.load(files)))

    def test_empty_skeleton_loads(self):
        state = self.load({"PLAN.md": "# Beacon Plan\n\nBeacon format: 2\n\n## Project Goal\n",
                           "CURRENT.md": "# CURRENT\n\nStatus: planning-only\n\n## Waiting On User\nNone\n"})
        self.assertEqual((state["parts"], state["timeline"], state["current"]["waiting"]), ([], [], []))
        self.assertEqual(state["current"]["status"], "planning-only")

    def test_missing_beacon_folder(self):
        with self.assertRaises(beacon_state.BeaconNotFound):
            beacon_state.load_state(self.root)


if __name__ == "__main__":
    unittest.main()
