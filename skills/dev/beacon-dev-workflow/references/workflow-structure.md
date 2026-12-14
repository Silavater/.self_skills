# Workflow Structure

Use this reference when the agent needs the Beacon process shape. It is the
runtime rule card, not the pretty architecture document.

## Core Flow

```mermaid
flowchart LR
    Plan["PLAN.md<br/>project map"] --> Design["PART DESIGN.md<br/>design authority"]
    Design --> Todo["PART TODO.md<br/>slice map"]
    Todo --> Current["CURRENT.md<br/>one executable slice"]
    Current --> Work["Implement<br/>allowed scope only"]
    Work --> Verify["UnitTestCore<br/>manual QA report"]
    Verify --> Done["done/<br/>evidence archive"]
    Done --> More{"More slices<br/>in this PART?"}
    More -->|yes| Todo
    More -->|no| PartDone["PART done<br/>archive TODO, update PLAN"]
    PartDone -->|next PART| Plan
    PartDone -->|none left| Finish["CURRENT planning-only<br/>project complete"]
    Verify -.->|failure or drift| Incident["incidents/<br/>recovery record"]
    Incident -.->|fix-forward| Current
    Incident -.->|reslice| Todo
    Incident -.->|redesign| Design
```

## Resume Rules

- Missing `.beacon/`: initialize planning-only state before coding.
- `CURRENT.md` status `planning-only`: update only PLAN, DESIGN, or TODO.
- `CURRENT.md` status `active`: read active DESIGN and TODO, then execute only
  CURRENT scope.
- `CURRENT.md` status `recovering`: read the linked incident first.
- `CURRENT.md` status `blocked`: read Current Blockers and Waiting On User, and
  the linked incident when there is one.
- Missing content is a user question only when product or design intent cannot
  be inferred.

## Closure Rules

- Finish a slice by verifying, archiving completed CURRENT plus evidence,
  marking the TODO slice done, then promoting the next ready slice if one exists.
- Finish a PART when every slice in its TODO is `done` or `abandoned` (move
  `deferred` slices to BACKLOG first):
  1. Archive the full TODO under `done/` (see `beacon-artifacts.md`) and keep the
     PART's `TODO.md` as a compact final index.
  2. Set the PART to `done` in PLAN.
  3. If a `planned` PART remains, take the next one in PLAN order (ask through
     CURRENT's Waiting On User when the order is unclear), set it to
     `designing`, and start its DESIGN. Otherwise set CURRENT to
     `planning-only` and report the project complete.
- Cross-slice handoff does not need `HANDOFF.md` in V1. Use TODO status, done
  evidence, and the next CURRENT.
- Multi-agent work uses separate worktrees or branches. Do not represent
  multiple active slices in one `.beacon/CURRENT.md`.
