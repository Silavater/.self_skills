# Scenarios

Step-by-step playbooks for situations that come up in Beacon work. A section gives the order of the steps; the rules it applies live in the files named under Rules and are not repeated here.

How to read a section:

- `When:` describes the situation. Use the section whose `When:` matches; S02 applies only when the task is to continue the work.
- Steps run in order. `If <condition> → <target>.` goes to the target when the condition holds; otherwise continue with the next step. `<action> → <target>.` does the action, then goes to the target.
- Targets:
  - `S##` continues with that section from step 1; `S## step N` continues with it from step N.
  - `S##, then step N` runs that section and then comes back to step N of this one; a section run this way ends at its `Done when:`. When it pauses on the way, the waiting item records where to come back (S08 step 2).
  - `step N` goes to step N of this section; `done` ends the section.
  - `stop` pauses the work until what it waits for happens; a new session picks it up through S02.
- After a step that changes `.beacon/`, refresh the progress pages (`SKILL.md` State Rules).

## S01 New project without .beacon/

When: the repository has no `.beacon/` and the work needs a durable plan.

1. Run `python <skill folder>/scripts/init_beacon.py --root <project root>`.
2. Write the Project Goal in PLAN, and fill in the placeholder PART row as `part-001-<slug>` with status `designing`.
3. If the product or design intent cannot be inferred → S08, then step 4.
4. Write the PART's DESIGN from the template.
5. Write the PART's TODO with SLICEs that pass the Required Gates, and declare their commands in `.beacon/verification/manifest.json`.
6. Set the PART to `active` and promote the first ready SLICE into CURRENT.

Done when: CURRENT is `active` with one promoted SLICE.
Rules: `SKILL.md` (Read Order); `references/beacon-artifacts.md` (Layout, Naming, Format Version); `references/slice-contract.md` (Required Gates, Promotion to CURRENT); `references/verification.md` (Manifest Shape)

## S02 New session takes over

When: an agent session starts in a project that already has `.beacon/`, and the task is to continue the work.

1. Read the project rules, then `.beacon/CURRENT.md`.
2. Read the active PART's DESIGN and TODO, and the incident CURRENT links; if CURRENT disagrees with them, reconcile it before coding, using `done/` and incidents as evidence.
3. If CURRENT is `recovering` → S06 step 2.
4. If Waiting On User has an open `[manual-qa]` item → S09 step 3.
5. If Waiting On User has an open `[approval]` item → S14 step 5.
6. If CURRENT is `blocked` and Waiting On User has another open item → S08 step 5.
7. If CURRENT is `blocked` → S16 step 2, then step 8.
8. If CURRENT is `planning-only`, work only on PLAN, DESIGN, and TODO until a SLICE is ready, then promote it.
9. Work only inside CURRENT's Allowed Scope → S03.

Done when: the session knows the active SLICE and works inside its scope.
Rules: `SKILL.md` (Read Order, State Rules); `references/workflow-structure.md` (Resume Rules)

## S03 Finish a slice

When: the work inside CURRENT's Allowed Scope is done.

1. Run the UnitTestCore target from CURRENT's Verification Plan.
2. If a check fails and the fix is obvious → S05.
3. If a check fails → S06.
4. If the Verification Plan has manual QA that has not passed → S09.
5. If CURRENT links an open incident, record the passing result in it and set it to `resolved`.
6. Archive CURRENT as `done/<part folder>/part-XXX-slice-YYY-done-current.md`, starting with `Completed: YYYY-MM-DD`, with the verification evidence, the manual QA status, and links to its incidents.
7. Set the SLICE to `done — YYYY-MM-DD, <commit>` in TODO.
8. If every SLICE in the TODO is `done`, `abandoned`, or `deferred` → S04.
9. Promote the next ready SLICE: set it to `active` in TODO and carry open Waiting On User items into the new CURRENT; if none is ready, set CURRENT to `planning-only` and complete the next SLICE's gates first.

Done when: the snapshot is in `done/`, TODO says `done`, and CURRENT holds the next SLICE or is `planning-only`.
Rules: `references/workflow-structure.md` (Closure Rules); `references/verification.md` (Manual QA Reporting); `references/beacon-artifacts.md` (done/, Waiting On User); `references/recovery-protocol.md` (Recovery Rules); `references/slice-contract.md` (Promotion to CURRENT)

## S04 Close a PART

When: every SLICE in the PART's TODO is `done`, `abandoned`, or `deferred`.

1. Move each `deferred` SLICE to BACKLOG.
2. Archive the full TODO as `done/<part folder>/part-XXX-done-todo.md`, starting with `Completed: YYYY-MM-DD`, and keep `TODO.md` as a compact final index.
3. Write `verification-report.md` in the same `done/` folder.
4. Set the PART to `done — YYYY-MM-DD` in PLAN.
5. If no `planned` PART remains → step 9.
6. If the next PART in PLAN order is unclear → S08, then step 7.
7. Set the next PART to `designing`, set CURRENT to `planning-only`, and start the PART's DESIGN.
8. → done.
9. Set CURRENT to `planning-only` and tell the user the project is complete.

Done when: PLAN shows the PART as `done`, and either the next PART is `designing` or the project is reported complete.
Rules: `references/workflow-structure.md` (Closure Rules); `references/beacon-artifacts.md` (done/)

## S05 Verification fails, fix is obvious

When: a UnitTestCore check fails, and the cause and the fix are clear and inside CURRENT's Allowed Scope.

1. Fix it inside the Allowed Scope.
2. Rerun the UnitTestCore target.
3. If it still fails → S06.
4. → S03.

Done when: the target passes without an incident.
Rules: `SKILL.md` (Workflow); `references/recovery-protocol.md` (Open an Incident When)

## S06 Unclear failure or wrong assumption

When: a check fails for an unclear reason, a design assumption is wrong, the user rejects the outcome, or the work becomes unsafe, invalid, or unstable.

1. Stop expanding scope.
2. Open an incident from the template, or read the open one; record the evidence and the last known good state, set CURRENT and the TODO SLICE to `recovering`, and link the incident from CURRENT.
3. Choose a recovery path: fix-forward, reslice, redesign, block-for-user, or abandon.
4. If the path is abandon or a rollback → S14.
5. If the path is reslice → S13.
6. If the path is block-for-user, or a redesign that changes the PART's direction → S08, then step 3.
7. Fix forward; for a redesign, update DESIGN, TODO, and CURRENT first; then rerun the UnitTestCore target.
8. If it still fails → step 3.
9. Record the result in the incident, and set CURRENT and the TODO SLICE back to `active` → S03.

Done when: CURRENT is `active` again; S03 resolves the incident once verification, and any manual QA, pass.
Rules: `references/recovery-protocol.md` (Open an Incident When, Incident Template, Recovery Rules, Recovery Paths, Resolution Checklist)

## S07 Work drifts outside the scope

When: the work needs a change outside CURRENT's Allowed Scope, or a risky or unrelated diff appears.

1. Stop before making the change.
2. If files outside the scope are already changed → S06.
3. If the change can wait for a later SLICE → S10.
4. Question for the user: may the scope widen to include it? → S08, then step 5.
5. If the user declined → S10.
6. Add the change to CURRENT's Allowed Scope and the TODO SLICE, then make it.

Done when: the change is recorded for later, or the user allowed it and CURRENT's Allowed Scope and TODO show it.
Rules: `SKILL.md` (Hard Stops); `references/recovery-protocol.md` (Open an Incident When)

## S08 The user must decide

When: the work cannot go on safely without the user's choice: several reasonable readings, a stop-loss choice, or a change of direction.

1. If the decision comes from a failing check, drift, a wrong assumption, or a stop-loss choice in the active SLICE, and no incident is open, open one as in S06 step 2.
2. Write the question in Waiting On User as `[decision]`, with the options, your recommendation, and where to come back, for example `(return: S04 step 7)`.
3. Do the work in scope that does not depend on the answer.
4. Set CURRENT to `blocked`, name the decision in Current Blockers, and ask the user.
5. If the user has not answered → stop.
6. Check the item and add the answer: `- [x] [decision] question → answer (YYYY-MM-DD)`.
7. Record the outcome where it belongs: DESIGN, TODO, or the done evidence; update CURRENT's scope if it changed.
8. Remove the decision from Current Blockers and give CURRENT back the status it had before step 4.

Done when: the answer is recorded and CURRENT has its earlier status again; continue at the step that sent you here, or, in a new session, at the return point in the item.
Rules: `SKILL.md` (Hard Stops); `references/beacon-artifacts.md` (Waiting On User); `references/recovery-protocol.md` (Open an Incident When)

## S09 Waiting for the user's manual QA

When: automated verification passed and the Verification Plan has a manual QA item that has not passed.

1. Add `[manual-qa] <what to check, and where>` to Waiting On User.
2. Set CURRENT to `blocked`, name the check in Current Blockers, and ask the user.
3. If the user has not checked it yet, or put it off → stop.
4. Check the item with the user's answer and the date.
5. If the user asks for changes within the SLICE's goal → step 8.
6. If the user rejects the outcome → step 9.
7. Record the manual QA as `passed`, empty Current Blockers, and set CURRENT back to `active` → S03.
8. Add the changes to CURRENT's Allowed Scope and the TODO SLICE, set CURRENT back to `active`, and make them → S03.
9. Record the manual QA as `failed` → S06.

Done when: the manual QA is recorded as `passed` and S03 can archive the SLICE, or a rejection has opened an incident.
Rules: `references/verification.md` (Manual QA Reporting); `references/beacon-artifacts.md` (Waiting On User)

## S10 A new idea or a small problem

When: an idea, a bug, or follow-up work comes up that is outside CURRENT's scope.

1. If it blocks or breaks the active SLICE → S06.
2. If it cannot be reproduced reliably → S11.
3. Add a BACKLOG item with `Type:`, `Status: triage`, `Raised: YYYY-MM-DD · part-XXX-slice-YYY`, and a summary.
4. Go on with CURRENT without working on it.

Done when: the item is in BACKLOG as `triage`, and CURRENT's scope is unchanged.
Rules: `SKILL.md` (State Rules); `references/beacon-artifacts.md` (BACKLOG.md)

## S11 A bug that cannot be reproduced

When: a problem shows up without a stable way to trigger it.

1. Add or update a BACKLOG item with `Type: bug`, `Status: observing`, `Seen:`, and `Escalate when:`.
2. Append each new occurrence, with its date, to `Seen:`.
3. If it starts to affect the active SLICE → S06.
4. If the `Escalate when:` condition is not met → done.
5. Set the item back to `triage`.
6. Question for the user: fix it, keep observing it, or drop it? → S08, then step 7.
7. If the user wants it fixed → S12.
8. Record the answer in the item: back to `observing` with a new `Escalate when:`, or `dropped`.

Done when: the item keeps being observed, is dropped, or has become planned work.
Rules: `references/beacon-artifacts.md` (BACKLOG.md, Status Vocabulary)

## S12 A BACKLOG item becomes work

When: a BACKLOG item should become planned work.

1. If its priority or its place in the plan is unclear → S08, then step 2.
2. If it needs a new PART → step 6.
3. Update the PART's DESIGN if the design changes, then add a SLICE with all Required Gates to its TODO and declare its commands in `.beacon/verification/manifest.json`.
4. Set the item to `promoted` and note the SLICE it went into.
5. → done.
6. Add a PART row to PLAN as `planned`, set the item to `promoted`, and note the PART.

Done when: the item is `promoted` and the work is in PLAN or a TODO; it runs only after normal promotion into CURRENT.
Rules: `references/beacon-artifacts.md` (BACKLOG.md, Status Vocabulary); `references/slice-contract.md` (Required Gates, Promotion to CURRENT)

## S13 A slice is too big or split wrong

When: a SLICE has several independent outcomes, keeps growing, or cannot be verified on its own; or it is too thin to stand alone.

1. If the SLICE is the one in CURRENT and no incident is open for it → S06.
2. Choose the new boundaries with the Split Rules or Merge Rules; each SLICE needs one outcome and its own done gate.
3. Rewrite the TODO: keep the old id for the first SLICE, give the others the next free ids, note why, and update the manifest to match.
4. If the SLICE is not the one in CURRENT → done.
5. Record the new boundaries in the incident; add no `done/` snapshot for an id that stays open.
6. Promote the first ready SLICE into CURRENT as in S03 step 9, and link the incident from it.

Done when: TODO holds right-sized SLICEs, and CURRENT holds one of them; S03 resolves the incident when that SLICE passes.
Rules: `references/slice-contract.md` (Right Size, Split Rules, Merge Rules); `references/recovery-protocol.md` (Recovery Paths, Resolution Checklist)

## S14 Abandon or roll back

When: a SLICE should be dropped, or work should be rolled back.

1. Stop, and do not run destructive commands.
2. If no incident is open for it → S06.
3. Write in the incident what would be lost, what is kept, and the exact rollback steps.
4. Add an `[approval]` item to Waiting On User, set CURRENT to `blocked`, and ask the user.
5. If the user has not answered → stop.
6. Check the item with the answer and the date, empty Current Blockers, and set CURRENT to `recovering`.
7. If the user declines → S06 step 3.
8. If only a rollback was approved → step 10.
9. Set the SLICE to `abandoned` with the reason in TODO, archive CURRENT under `done/`, set the incident to `abandoned`, and put replacement work in TODO or BACKLOG → S03 step 8.
10. Roll back as approved and record it in the incident → S06 step 7.

Done when: the approval is recorded, and either the SLICE and the incident are `abandoned`, or the rollback is done and the SLICE goes on.
Rules: `references/recovery-protocol.md` (Stop-loss Rules, Recovery Paths, Resolution Checklist); `SKILL.md` (Hard Stops)

## S15 A design-only slice

When: the next step is a design result rather than code: options to compare, a design to accept, or open questions to settle.

1. Promote it like any SLICE; its done gate is a reviewable design result.
2. Write the options and your recommendation in the PART's DESIGN.
3. If the user must choose → S08, then step 4.
4. Update DESIGN with the accepted design and the settled Open Questions, then add or adjust the TODO SLICEs that follow from it, with their manifest commands.
5. → S03.

Done when: the design is accepted, its Open Questions are settled, and TODO holds the next SLICEs; implementation still needs its own promoted SLICE.
Rules: `references/slice-contract.md` (Design-only SLICEs, Promotion to CURRENT); `references/beacon-artifacts.md` (parts/part-XXX-<slug>/DESIGN.md)

## S16 Blocked by something outside

When: the work waits on something the agent cannot do or speed up: a CI run, a review, a release, access, or another person.

1. Set CURRENT to `blocked` and write in Current Blockers what it waits for and since when.
2. If the user can remove the blocker or the wait will be long, and the user has not been asked yet → S08, then step 3.
3. If the user chose to set the SLICE aside → step 7.
4. If it has not cleared → stop.
5. Empty Current Blockers and give CURRENT back the status it had before step 1.
6. → done.
7. Archive CURRENT under `done/` and set the SLICE to `deferred` in TODO → S03 step 8.

Done when: CURRENT has its earlier status again and the work goes on, or the SLICE is `deferred` and S03 has moved CURRENT on.
Rules: `references/beacon-artifacts.md` (Status Vocabulary, CURRENT.md); `references/workflow-structure.md` (Resume Rules)

## S17 Several agents in parallel

When: more than one agent or session should work on the same repository at the same time.

1. Give each agent its own worktree or branch, each with its own `.beacon/`.
2. If the lines of work need one shared plan or depend on each other → S08, then step 3.
3. Run each line as its own Beacon project, and merge code through the normal branch flow.

Done when: every agent has exactly one CURRENT of its own; no CURRENT holds two active SLICEs.
Rules: `references/workflow-structure.md` (Closure Rules)

## S18 An older project

When: PLAN has no `Beacon format: 2` line, or the artifacts drift from the templates.

1. Read it leniently, and do not rewrite older files unless the user asks.
2. Write new or changed files with the current templates, but leave `Beacon format: 2` out of PLAN until the project is migrated.
3. If the project still has `verification/UnitTestCore.ps1`, run it as described in `references/verification.md` until the project is migrated.
4. If the user does not want a full migration → done.
5. Between SLICEs, while CURRENT is `planning-only`, run `python <skill folder>/scripts/migrate_beacon.py --root <project root>`. It lists the automatic changes and the items for the user to decide, and changes nothing.
6. Question for the user: apply the automatic changes, and how to settle each listed item? → S08, then step 7.
7. If the user declined → done.
8. Run it again with `--apply`; it backs up `.beacon/` first unless git holds a clean copy.
9. Settle each listed item as the user decided, then run the script once more: it should list no automatic change.

Done when: the work goes on with new files on the current templates, or the project is on format 2 and every listed item is settled.
Rules: `references/beacon-artifacts.md` (Format Version); `references/verification.md` (Runner Modes); `references/progress-pages.md` (Format Warnings, Dates)

## S19 See where the project stands

When: the user wants an overview: the current PART and SLICE, what waits on them, the history, and BACKLOG.

1. Run `python <skill folder>/scripts/beacon_view.py --root <project root>`.
2. Point the user to `.beacon/view/index.html`; do not read the pages yourself.
3. For your own overview, read CURRENT, PLAN, and the active TODO.
4. If the run reports format warnings, fix them the next time you touch those files, except `format-1`, which only a migration fixes (S18).

Done when: the pages are current and the user knows where to look.
Rules: `references/progress-pages.md` (Run, Rules, Format Warnings)
