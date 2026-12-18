#!/usr/bin/env python3
"""UnitTestCore v2: run the verification commands declared in a Beacon manifest.

Python 3.8+, standard library only. init_beacon.py copies this file into
<project>/.beacon/verification/, next to manifest.json.

  python .beacon/verification/unit_test_core.py --part part-001 --slice slice-001
  python .beacon/verification/unit_test_core.py --part part-001 --slice slice-002 --include-dependencies
  python .beacon/verification/unit_test_core.py --part part-001
  python .beacon/verification/unit_test_core.py --all [--strict]
  python .beacon/verification/unit_test_core.py --list [--part part-001]   read the manifest, run nothing

Commands run from the project root (the folder that holds .beacon/). A command is a
string, run with the default shell, or an object {"run", "cwd", "shell", "env", "timeout"}.
Manual QA items are reported, never executed, and the runner never invents commands.
Each run's results are merged into results.json next to the manifest.

Exit codes: 0 all passed, 1 a check failed, 2 usage or manifest error.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

COMMAND_FIELDS = ("run", "cwd", "shell", "env", "timeout")
SHELLS = ("powershell", "pwsh", "cmd", "bash", "sh", "none")


class ManifestError(Exception):
    """The manifest, or the requested part or slice, cannot be used."""


OUTPUT_OPEN = True


def say(line: str = "") -> None:
    """Print a line. If output was closed early (for example piped into `head`), keep working silently."""
    global OUTPUT_OPEN
    if not OUTPUT_OPEN:
        return
    try:
        print(line, flush=True)
    except (OSError, ValueError):
        OUTPUT_OPEN = False
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except (OSError, ValueError):
            pass


def now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def find_manifest(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)
    beside = Path(__file__).resolve().parent / "manifest.json"
    if beside.is_file():
        return beside
    return Path.cwd() / ".beacon" / "verification" / "manifest.json"


def project_root(manifest: Path) -> Path:
    folder = manifest.resolve().parent
    if folder.name == "verification" and folder.parent.name == ".beacon":
        return folder.parent.parent
    return Path.cwd()


def load_manifest(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise ManifestError(f"Manifest not found: {path}") from None
    except json.JSONDecodeError as error:
        raise ManifestError(f"Manifest is not valid JSON ({path}): {error}") from None
    if not isinstance(data, dict) or not isinstance(data.get("parts"), dict):
        raise ManifestError("Manifest must contain a 'parts' object.")
    return data


def normalize_command(raw, where: str) -> dict:
    if isinstance(raw, str):
        return {"run": raw}
    if not isinstance(raw, dict):
        raise ManifestError(f"{where}: a command must be a string or an object")
    unknown = sorted(set(raw) - set(COMMAND_FIELDS))
    if unknown:
        raise ManifestError(f"{where}: unknown field(s) {unknown}; allowed: {list(COMMAND_FIELDS)}")
    run = raw.get("run")
    if not isinstance(run, str) or not run.strip():
        raise ManifestError(f"{where}: 'run' must be a non-empty string")
    if raw.get("cwd") is not None and not isinstance(raw["cwd"], str):
        raise ManifestError(f"{where}: 'cwd' must be a string")
    shell = raw.get("shell")
    if shell is not None and shell not in SHELLS:
        raise ManifestError(f"{where}: 'shell' must be one of {', '.join(SHELLS)}")
    if shell == "none":
        try:
            shlex.split(run)
        except ValueError as error:
            raise ManifestError(f"{where}: cannot split 'run' into arguments: {error}") from None
    env = raw.get("env")
    if env is not None and not (
        isinstance(env, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in env.items())
    ):
        raise ManifestError(f"{where}: 'env' must map strings to strings")
    timeout = raw.get("timeout")
    if timeout is not None and (isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0):
        raise ManifestError(f"{where}: 'timeout' must be a positive number of seconds")
    return dict(raw)


def validate(manifest: dict) -> dict:
    """Check the whole manifest before anything runs; return the normalized slices per part."""
    plan: dict = {}
    for part, node in manifest["parts"].items():
        if not isinstance(node, dict) or not isinstance(node.get("slices"), dict):
            raise ManifestError(f"Part has no slices: {part}")
        plan[part] = {}
        for name, spec in node["slices"].items():
            if not isinstance(spec, dict):
                raise ManifestError(f"{part}/{name}: a slice must be an object")
            commands = [
                normalize_command(raw, f"{part}/{name} command {index}")
                for index, raw in enumerate(spec.get("commands") or [], 1)
                if raw
            ]
            depends = list(spec.get("dependsOn") or [])
            for dependency in depends:
                if dependency not in node["slices"]:
                    raise ManifestError(f"{part}/{name}: dependsOn names an unknown slice: {dependency}")
            plan[part][name] = {
                "type": spec.get("type") or "implementation",
                "commands": commands,
                "dependsOn": depends,
                "manualQa": [item for item in spec.get("manualQa") or [] if item],
            }
    return plan


def build_argv(command: dict) -> list:
    shell = command.get("shell") or ("powershell" if os.name == "nt" else "sh")
    run = command["run"]
    if shell == "powershell":
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", run]
    if shell == "pwsh":
        return ["pwsh", "-NoProfile", "-Command", run]
    if shell == "cmd":
        return ["cmd", "/d", "/c", run]
    if shell in ("bash", "sh"):
        return [shell, "-c", run]
    return shlex.split(run)


def describe(command: dict) -> str:
    extras = [f"{key}={command[key]}" for key in ("cwd", "shell") if command.get(key)]
    if command.get("timeout"):
        extras.append(f"timeout={command['timeout']}s")
    if command.get("env"):
        extras.append("env=" + ",".join(sorted(command["env"])))
    return command["run"] + (f"   ({'; '.join(extras)})" if extras else "")


def run_command(command: dict, root: Path) -> dict:
    result = {"run": command["run"], "exitCode": None, "seconds": 0.0, "status": "failed"}
    cwd = root / command["cwd"] if command.get("cwd") else root
    if not cwd.is_dir():
        say(f"FAIL: working folder not found: {cwd}")
        return result
    env = None
    if command.get("env"):
        env = dict(os.environ)
        env.update(command["env"])
    started = time.monotonic()
    try:
        completed = subprocess.run(
            build_argv(command), cwd=str(cwd), env=env, timeout=command.get("timeout"),
            stdout=None if OUTPUT_OPEN else subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        result["status"] = "timeout"
        say(f"FAIL: timed out after {command['timeout']}s")
    except OSError as error:
        say(f"FAIL: could not start the command: {error}")
    else:
        result["exitCode"] = completed.returncode
        if completed.returncode == 0:
            result["status"] = "passed"
            say("PASS")
        else:
            say(f"FAIL: command exited with {completed.returncode}")
    result["seconds"] = round(time.monotonic() - started, 2)
    return result


class Runner:
    def __init__(self, plan: dict, root: Path, strict: bool):
        self.plan = plan
        self.root = root
        self.strict = strict
        self.failures = 0
        self.visited: set = set()
        self.results: dict = {}

    def spec(self, part: str, name: str) -> dict:
        if part not in self.plan:
            raise ManifestError(f"Part not found in manifest: {part}")
        if name not in self.plan[part]:
            raise ManifestError(f"Slice not found in manifest: {part}/{name}")
        return self.plan[part][name]

    def run_slice(self, part: str, name: str, with_dependencies: bool) -> None:
        if (part, name) in self.visited:
            return
        self.visited.add((part, name))
        spec = self.spec(part, name)
        if with_dependencies:
            for dependency in spec["dependsOn"]:
                self.run_slice(part, dependency, True)
        say(f"== {part}/{name} ==")
        record = {"ranAt": now(), "type": spec["type"], "status": "passed", "commands": [], "manualQa": []}
        if not spec["commands"]:
            message = f"No automated commands declared for {part}/{name}. UnitTestCore will not invent commands."
            if self.strict and spec["type"] != "design":
                self.failures += 1
                record["status"] = "failed"
                say(f"FAIL: {message}")
            else:
                record["status"] = "warning"
                say(f"WARN: {message}")
        for command in spec["commands"]:
            say("> " + describe(command))
            outcome = run_command(command, self.root)
            record["commands"].append(outcome)
            if outcome["status"] != "passed":
                self.failures += 1
                record["status"] = "failed"
        if spec["manualQa"]:
            say("Manual QA (reported, not executed):")
            for item in spec["manualQa"]:
                say(f"- not-run: {item}")
                record["manualQa"].append({"item": item, "status": "not-run"})
        self.results.setdefault(part, {})[name] = record

    def run_part(self, part: str) -> None:
        if part not in self.plan:
            raise ManifestError(f"Part not found in manifest: {part}")
        for name in self.plan[part]:
            self.run_slice(part, name, False)


def write_results(folder: Path, results: dict) -> None:
    if not results:
        return
    path = folder / "results.json"
    data: dict = {}
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
    if not isinstance(data, dict) or not isinstance(data.get("parts"), dict):
        data = {"parts": {}}
    for part, slices in results.items():
        if not isinstance(data["parts"].get(part), dict):
            data["parts"][part] = {}
        data["parts"][part].update(slices)
    data["updatedAt"] = now()
    temporary = folder / "results.json.tmp"
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)
    ignore = folder / ".gitignore"
    if not ignore.exists():
        ignore.write_text("results.json\nresults.json.tmp\n", encoding="utf-8")


def list_plan(plan: dict, only: str | None) -> int:
    """Print the declared commands and manual QA; nothing runs and results.json is untouched."""
    if only and only not in plan:
        raise ManifestError(f"Part not found in manifest: {only}")
    parts = [only] if only else list(plan)
    for part in parts:
        say(f"== {part}")
        for name, spec in plan[part].items():
            say(f"  {name} ({spec['type']})")
            for command in spec["commands"]:
                say("    > " + describe(command))
            for item in spec["manualQa"]:
                say(f"    manual QA: {item}")
            if not spec["commands"] and not spec["manualQa"]:
                say("    (nothing declared)")
    say(f"Manifest OK: {sum(len(plan[part]) for part in parts)} slice(s) in {len(parts)} part(s). Nothing was run.")
    return 0


def main(argv: list | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Run the verification commands declared in a Beacon manifest.")
    parser.add_argument("--part", help="PART key in the manifest, such as part-001")
    parser.add_argument("--slice", help="SLICE key inside --part, such as slice-001")
    parser.add_argument("--include-dependencies", action="store_true", help="run the slice's dependsOn first")
    parser.add_argument("--all", action="store_true", help="run every part in manifest order")
    parser.add_argument("--strict", action="store_true", help="fail non-design slices that declare no commands")
    parser.add_argument("--manifest", help="manifest path; defaults to manifest.json next to this script")
    parser.add_argument("--list", action="store_true", help="check the manifest and list what each slice declares, without running anything")
    args = parser.parse_args(argv)
    try:
        if args.list:
            return list_plan(validate(load_manifest(find_manifest(args.manifest))), args.part)
        if args.all and (args.part or args.slice):
            raise ManifestError("Use --all without --part or --slice.")
        if args.slice and not args.part:
            raise ManifestError("--slice requires --part.")
        if not args.all and not args.part:
            raise ManifestError("Specify --all or --part.")
        manifest_path = find_manifest(args.manifest)
        plan = validate(load_manifest(manifest_path))
        runner = Runner(plan, project_root(manifest_path), args.strict)
        if args.all:
            for part in plan:
                runner.run_part(part)
        elif args.slice:
            runner.run_slice(args.part, args.slice, args.include_dependencies)
        else:
            runner.run_part(args.part)
    except ManifestError as error:
        say(f"ERROR: {error}")
        return 2
    write_results(manifest_path.resolve().parent, runner.results)
    if runner.failures:
        say(f"UnitTestCore completed with {runner.failures} failure(s).")
        return 1
    say("UnitTestCore completed. Manual QA items above are reports only, not executed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
