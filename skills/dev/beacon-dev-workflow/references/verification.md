# Verification

Every SLICE must have a verification target before implementation. UnitTestCore is a lightweight runner, not a replacement for project tests or CI.

## Locations

```txt
.beacon/verification/manifest.json      declared commands (the authority)
.beacon/verification/unit_test_core.py  runner, copied by scripts/init_beacon.py
.beacon/verification/results.json       latest result per SLICE, written by the runner, ignored by git
```

## Manifest Shape

```json
{
  "parts": {
    "part-001": {
      "slices": {
        "slice-001": {
          "type": "implementation",
          "commands": [
            "pytest tests/test_feature_a.py -q",
            { "run": "cargo test -p core", "cwd": "crates/core", "timeout": 600 },
            { "run": "npx vitest run", "cwd": "web", "env": { "CI": "1" }, "shell": "bash" }
          ],
          "dependsOn": [],
          "manualQa": [
            "Check feature A visible behavior."
          ]
        },
        "slice-002": {
          "type": "design",
          "commands": [],
          "dependsOn": [
            "slice-001"
          ],
          "manualQa": [
            "Review DESIGN.md and TODO.md updates."
          ]
        }
      }
    }
  }
}
```

A command is a string, run with the default shell, or an object:

- `run` (required): the command line.
- `cwd`: a folder relative to the project root. Commands run from the project root by default.
- `shell`: `powershell`, `pwsh`, `cmd`, `bash`, `sh`, or `none` (split into arguments, no shell). Default: `powershell` on Windows, `sh` elsewhere.
- `env`: extra environment variables, as strings.
- `timeout`: seconds before the command is stopped and counted as failed.

Unknown fields are errors. The runner checks the whole manifest before it runs anything.

## Runner Modes

```bash
python .beacon/verification/unit_test_core.py --part part-001
python .beacon/verification/unit_test_core.py --part part-001 --slice slice-001
python .beacon/verification/unit_test_core.py --part part-001 --slice slice-002 --include-dependencies
python .beacon/verification/unit_test_core.py --all
python .beacon/verification/unit_test_core.py --list
```

Behavior:

- default slice mode runs only the selected SLICE commands
- `--include-dependencies` runs declared dependency SLICE commands first
- PART mode runs all SLICE commands for that PART
- ALL mode runs every PART in manifest order
- manual QA is reported, not executed
- `--list` checks the manifest and prints what each SLICE declares; nothing runs and `results.json` is left alone
- missing commands for non-design slices are warnings by default and failures with `--strict`
- the runner must not invent commands
- exit codes: `0` all passed, `1` a check failed, `2` usage or manifest error
- each run updates `results.json` with the latest result per SLICE; done evidence still belongs in `done/`

Format 1 projects may still have `.beacon/verification/UnitTestCore.ps1`. The migration (`scripts/migrate_beacon.py`, S18 in `references/scenarios.md`) replaces it with the Python runner. Until then, run it with `powershell -NoProfile -ExecutionPolicy Bypass -File .beacon/verification/UnitTestCore.ps1 -Part part-001 -Slice slice-001`.

## Verification Target Rules

Each SLICE must state:

- automatic commands when available
- manual QA when needed
- when verification cannot be automated
- dependencies on previous SLICEs
- whether full PART verification is required

Design-only work may use a design review gate instead of automated commands, but must still name the review target and expected evidence.

## Manual QA Reporting

Manual QA must be listed separately from automated command results.

Allowed statuses:

- `not-run`
- `passed`
- `failed`
- `blocked`

Do not claim manual QA was executed unless a human or explicit browser/test interaction actually performed it. UnitTestCore only reports manual QA items.

## Evidence Summary Template

```md
## Verification Evidence

UnitTestCore command:

Automated commands:
- command:
- result:

Manual QA:
- item:
- status:
- evidence:

Incidents:
- none
```
