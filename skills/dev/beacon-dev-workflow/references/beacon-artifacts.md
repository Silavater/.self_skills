# Beacon Artifacts

This reference defines `.beacon/` artifact boundaries. Keep active files short and move history to `done/` or `incidents/`.

## Layout

```txt
.beacon/
  PLAN.md
  CURRENT.md
  BACKLOG.md
  parts/
    part-001-<slug>/
      DESIGN.md
      TODO.md
  done/
    part-001-<slug>/
      part-001-slice-001-done-current.md
      part-001-done-todo.md
      verification-report.md
  incidents/
    incident-YYYY-MM-DD-part-001-slice-001-short-name.md
  verification/
    manifest.json
    unit_test_core.py
    results.json
  view/
```

`view/` holds the progress pages that `scripts/beacon_view.py` generates. It is ignored by git; never edit it or read it for state (see `references/progress-pages.md`).

Do not add optional `decisions/` or `reports/` unless the current project explicitly needs them.

## Naming

- Name each PART `part-XXX-<slug>`: a number plus a short kebab-case slug that says what the PART delivers, such as `part-004-login-flow`.
- Use the full name for the PART folders under `parts/` and `done/`, and in the PLAN table.
- Keep SLICE ids short: `part-XXX-slice-YYY`. The manifest uses the short `part-XXX` key too.
- Tools identify a PART by its `part-XXX` prefix, so older folders without a slug stay valid.

## Format Version

- `Beacon format: 2` on the line under the PLAN title marks this format. A PLAN without it is format 1.
- In a format 1 project, write new or changed files with the current templates, but do not rewrite older files unless the user asks. Rewriting many artifacts at once is broad rework (see Hard Stops in `SKILL.md`).
- To migrate, run `scripts/migrate_beacon.py` as S18 in `references/scenarios.md` describes. It lists the changes first and writes nothing without `--apply`. A finish date it could only guess is written as `Completed: YYYY-MM-DD (estimated: <source>)`.

## Status Vocabulary

Every `Status:` line, and the Status column of the PLAN table, starts with one keyword from this table. Free text may follow after a space, `—`, or parentheses, for example `Status: done — 2026-12-14, abc1234`.

| Artifact | Keywords |
| --- | --- |
| PART (PLAN table) | `planned`, `designing`, `active`, `blocked`, `deferred`, `done` |
| SLICE (TODO) | `planned`, `ready`, `active`, `recovering`, `blocked`, `deferred`, `done`, `abandoned` |
| CURRENT | `planning-only`, `active`, `recovering`, `blocked` |
| Incident | `open`, `recovering`, `resolved`, `blocked`, `abandoned` |
| BACKLOG item | `triage`, `observing`, `promoted`, `deferred`, `done`, `dropped` |

- PART: `planned` is listed in PLAN only; `designing` has its DESIGN.md in progress; `active` has a TODO with work in progress; `deferred` is postponed, including paused midway; `done` is archived.
- SLICE: `planned` still lacks a gate; `ready` has scope, a verification target, and a done gate; `active` is the one in CURRENT; `recovering` has an open incident; `done` is verified and archived; `abandoned` was dropped with user approval.
- CURRENT: `planning-only` means no SLICE is promoted.
- BACKLOG: `triage` waits for sorting; `observing` is watched without a stable reproduction; `promoted` has entered PLAN; `dropped` will not be done.

Older artifacts may use synonyms such as `complete`, `completed`, or `closed`; write new statuses with the keywords. Manual QA results keep their own values from `verification.md`.

## PLAN.md

Long-lived plan across multiple PARTs.

Must include:

- the format line `Beacon format: 2` under the title
- project goal
- non-goals
- PART list and status
- success criteria
- global risks
- global verification strategy

Must not include:

- detailed implementation steps for every SLICE
- long completion logs
- incident details
- raw command logs

Template:

```md
# Beacon Plan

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
```

## parts/part-XXX-<slug>/DESIGN.md

Design authority for one PART. This file must exist before that PART's TODO is executable.

Must include:

- PART goal
- non-goals
- assumptions
- design options
- chosen design
- diagrams when flow, state, data, architecture, or sequence is hard to explain in text
- verification targets
- unit test strategy
- manual QA strategy
- risks
- open questions

Template:

```md
# part-001 DESIGN

## Goal

## Non-goals

## Assumptions

## Design Options

## Chosen Design

## Verification Targets

## Unit Test Strategy

## Manual QA Strategy

## Risks

## Open Questions
```

## parts/part-XXX-<slug>/TODO.md

Slice map for exactly one PART. It lists all planned SLICEs for that PART, but does not duplicate CURRENT-level execution detail.

Each SLICE must include:

- id
- status
- goal
- candidate scope
- forbidden scope
- verification target
- done gate

Template:

```md
# part-001 TODO

Design authority: `.beacon/parts/part-001-<slug>/DESIGN.md`

## SLICE Map

### part-001-slice-001: Short Name

Status: planned

Goal:

Candidate scope:
- [ ] ...

Forbidden scope:
- ...

Verification target:
- Unit:
- Regression:
- Manual QA:

Done gate:
- ...
```

## CURRENT.md

The only active executable SLICE. If it conflicts with PLAN, DESIGN, TODO, BACKLOG, done, or incidents, stop and reconcile before implementation.

Must include:

- active PART id
- active SLICE id
- status
- goal
- design authority link
- allowed scope
- forbidden scope
- expected output
- verification plan
- UnitTestCore command
- manual QA checklist when needed
- open items waiting on the user
- current blockers
- recovery incident link when in recovery

Template:

```md
# CURRENT

Part: part-001-<slug>
Slice: slice-001
Status: active
Design authority: `.beacon/parts/part-001-<slug>/DESIGN.md`
TODO source: `.beacon/parts/part-001-<slug>/TODO.md#part-001-slice-001-short-name`

## Goal

## Allowed Scope
- [ ] ...

## Forbidden Scope
- ...

## Expected Output

## Verification Plan
- UnitTestCore: `python .beacon/verification/unit_test_core.py --part part-001 --slice slice-001`
- Manual QA:

## Waiting On User
None

## Current Blockers

## Recovery Incident
None
```

`## Waiting On User` rules:

- One item per line, tagged `[decision]`, `[approval]`, `[manual-qa]`, or `[input]`. Write `None` when the section is empty.
- When the user answers, keep the item, check it, and add the answer and date: `- [x] [decision] Which button text? → Sign in (2026-01-14)`. Also record the outcome where it belongs: DESIGN, TODO, or the done evidence.
- When promoting the next SLICE, carry open items into the new CURRENT and leave answered ones in the archived snapshot; the progress pages list them from there.
- Add `[manual-qa]` only after automated verification passes and the SLICE waits for the user's manual check.

## BACKLOG.md

Non-executable backlog. Items here are not permission to implement. Promote backlog work through PLAN, PART DESIGN, PART TODO, and CURRENT before execution.

Recommended item types: `bug`, `design-debt`, `test-gap`, `refactor`, `question`, `idea`, `risk`.

Template:

```md
# Beacon Backlog

## Items

### backlog-001: Short Name

Type: idea
Status: triage
Raised: YYYY-MM-DD · part-XXX-slice-YYY

Summary:

Promotion required before execution:
- PLAN update
- PART DESIGN update
- PART TODO SLICE
- CURRENT promotion
```

- `Raised:` records when and in which SLICE the item came up; write `—` for the SLICE when it came up outside one.
- An `observing` item also keeps `Seen:` (append each occurrence with its date) and `Escalate when:` (the condition that turns it into work). When the condition is met, set it back to `triage` and add a `[decision]` item to CURRENT's Waiting On User. If it starts to affect the active SLICE, open an incident instead.

## done/

Archive completed executable states.

On SLICE completion:

- write a done snapshot of completed CURRENT, starting with `Completed: YYYY-MM-DD`
- include verification evidence summary
- include manual QA status
- include incident links if recovery happened

On PART completion:

- archive the full PART TODO as `part-XXX-done-todo.md`, starting with `Completed: YYYY-MM-DD`
- write or update `verification-report.md`

## incidents/

Incident records for active work failures, wrong assumptions, unsafe diffs, blocked decisions, or stop-loss events. See `recovery-protocol.md`.

## verification/

Holds `manifest.json`, the `unit_test_core.py` runner, and its `results.json`. See `verification.md`.
