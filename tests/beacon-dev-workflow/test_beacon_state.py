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
        self.assertEqual(state["parts"][1]["goal"], "Login form with a | b choice")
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


class DriftTest(BeaconStateTest):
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
