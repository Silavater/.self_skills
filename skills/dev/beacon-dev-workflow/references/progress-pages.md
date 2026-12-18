# Progress Pages

`scripts/beacon_view.py` turns `.beacon/` into read-only HTML pages for the user: where the work stands, what waits on them, and what happened when. The Markdown stays the authority; the pages only show it.

## Run

```txt
python <skill folder>/scripts/beacon_view.py --root <project root>
```

- Run it from the skill folder. Do not copy it into the project.
- It writes `.beacon/view/` with one HTML file per tab (overview, history, events, PARTs, backlog, talk) and a `.gitignore` that keeps the folder out of git. It prints the PART and SLICE counts, the number of items waiting on the user, and the number of format warnings.
- Run it after every step that changes `.beacon/`: promote, verification result, Waiting On User change, archive, incident, PLAN or BACKLOG update.
- If it fails, say so and continue; the pages never block Beacon work.

## Rules

- Do not edit anything in `.beacon/view/`; the next run replaces it.
- Do not read `.beacon/view/` to learn the state. Read the Markdown, which is shorter and is the authority.
- The pages are local files: no server, no JavaScript, no external resources.

## What the Pages Read

| Shown | Written in |
| --- | --- |
| Waiting on the user | CURRENT `## Waiting On User`; `## User Approval Required` of open incidents |
| Finished work on the timeline | `done/` snapshots, PART closing files, TODO `Status: done — YYYY-MM-DD` |
| Below the timeline | incidents (`Opened:`, `Resolved:`), BACKLOG `Raised:`, archived SLICEs that were deferred or abandoned |
| Now and next | CURRENT `Part:`, `Slice:`, `Status:` and Allowed Scope checkboxes; TODO statuses; the PLAN table |
| Talk tab | open and answered Waiting On User items; `## Open Questions` in the DESIGN of unfinished PARTs, except questions that are checked or struck through |
| Side panel of an item | the Markdown it comes from: the archive, incident, BACKLOG entry, TODO section, PART archive or DESIGN |

Status lines are read by their first word, so keep it from the Status Vocabulary in `references/beacon-artifacts.md`. Any other text after it is fine.

## Dates

The finish date of an archived SLICE or PART comes from, in order:

1. `Completed:` (or another labelled date) at the top of the archive
2. the archive's own `Status: done …` date
3. the date in the TODO or PLAN status
4. for a PART, the date its last SLICE was finished
5. another date near the top of the archive, skipping start, promote and ruling dates
6. the first git commit of the archive

Dates from steps 4–6 are marked as guesses. Write `Completed: YYYY-MM-DD` and they never are; a `Completed:` line that says `estimated` (the migration writes those) stays marked as a guess.

## Format Warnings

The overview ends with the places that drift from the templates. They never stop the pages. Fix them when you touch the file.

| Code | Meaning | Fix |
| --- | --- | --- |
| `unknown-status` | A status does not start with a word from the Status Vocabulary. | Start it with a vocabulary word; keep notes after it. |
| `current-mismatch` | CURRENT points at a SLICE that its TODO does not show as live. | Update the TODO status, or promote the right SLICE. |
| `archived-not-done` | `done/` has a snapshot of a SLICE that the TODO still shows as open. | Set the TODO status to `done`. |
| `done-not-archived` | A SLICE of an unfinished PART is `done` in its TODO but has no snapshot in `done/` (format 2). | Archive its CURRENT snapshot. |
| `open-slice-in-done-part` | A PART is `done` but one of its SLICEs is still open. | Close the SLICE as `done`, `deferred`, or `abandoned`. |
| `part-not-in-plan` | A `parts/` folder has no row in the PLAN table. | Add the row. |
| `part-folder-missing` | An active PART has no `parts/` folder. | Create its DESIGN and TODO. |
| `done-missing-completed` | An archive lacks `Completed: YYYY-MM-DD` at the top (format 2). | Add the line. |
| `done-missing-completed-many` | The same, counted once for a format 1 project. | Migrate the project; it adds the dates it can work out. |
| `current-long`, `backlog-long` | CURRENT is over 250 lines, or BACKLOG over 500. | Move history to `done/` or `incidents/`. |
| `format-1` | PLAN has no `Beacon format: 2` line. | Migrate the project. |
