"""Tests for skills/dev/beacon-dev-workflow/scripts/unit_test_core.py (UnitTestCore v2).

Run from the repository root:
  python -m unittest discover -s tests/beacon-dev-workflow -v
"""
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "skills" / "dev" / "beacon-dev-workflow" / "scripts" / "unit_test_core.py"
PY = sys.executable.replace("\\", "/")


def py_command(code):
    """A shell-free command that runs the current Python with inline code."""
    return f'"{PY}" -c "{code}"'


class UnitTestCoreTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.verification = self.root / ".beacon" / "verification"
        self.verification.mkdir(parents=True)
        self.manifest = self.verification / "manifest.json"

    def tearDown(self):
        self._tmp.cleanup()

    def write_manifest(self, slices, bom=False, extra_parts=None):
        parts = {"part-001": {"slices": slices}}
        parts.update(extra_parts or {})
        data = json.dumps({"parts": parts}, ensure_ascii=False, indent=2).encode("utf-8")
        self.manifest.write_bytes((b"\xef\xbb\xbf" if bom else b"") + data)

    def run_core(self, *args):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--manifest", str(self.manifest), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=str(self.root),
        )

    def results(self):
        return json.loads((self.verification / "results.json").read_text(encoding="utf-8"))["parts"]

    def test_string_commands_pass_and_results_are_written(self):
        self.write_manifest({"slice-001": {"commands": ["exit 0", "echo hello"]}})
        proc = self.run_core("--part", "part-001", "--slice", "slice-001")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(proc.stdout.count("PASS"), 2)
        record = self.results()["part-001"]["slice-001"]
        self.assertEqual(record["status"], "passed")
        self.assertEqual([c["status"] for c in record["commands"]], ["passed", "passed"])
        self.assertIn("results.json", (self.verification / ".gitignore").read_text(encoding="utf-8"))

    def test_list_shows_what_is_declared_and_runs_nothing(self):
        marker = self.root / "ran.txt"
        self.write_manifest({
            "slice-001": {"commands": [py_command(f"open(r'{marker}', 'w').write('x')")], "manualQa": ["打開頁面看一眼"]},
            "slice-002": {"type": "design"},
        })
        proc = self.run_core("--list")
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        for text in ("== part-001", "slice-001 (implementation)", "> ", "manual QA: 打開頁面看一眼", "slice-002 (design)",
                     "(nothing declared)", "Manifest OK: 2 slice(s) in 1 part(s). Nothing was run."):
            self.assertIn(text, proc.stdout)
        self.assertFalse(marker.exists())
        self.assertFalse((self.verification / "results.json").exists())
        self.assertEqual(self.run_core("--list", "--part", "part-009").returncode, 2)

    def test_failing_command_exits_1_and_records_the_exit_code(self):
        self.write_manifest({"slice-001": {"commands": ["exit 3"]}})
        proc = self.run_core("--part", "part-001", "--slice", "slice-001")
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertIn("FAIL: command exited with 3", proc.stdout)
        record = self.results()["part-001"]["slice-001"]
        self.assertEqual((record["status"], record["commands"][0]["exitCode"]), ("failed", 3))

    def test_dependencies_run_first(self):
        self.write_manifest({
            "slice-001": {"commands": ["echo one"]},
            "slice-002": {"commands": ["echo two"], "dependsOn": ["slice-001"]},
        })
        proc = self.run_core("--part", "part-001", "--slice", "slice-002", "--include-dependencies")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertLess(proc.stdout.index("== part-001/slice-001 =="), proc.stdout.index("== part-001/slice-002 =="))

    def test_missing_commands_warn_and_fail_in_strict_mode_except_design(self):
        self.write_manifest({
            "slice-001": {"type": "implementation", "commands": []},
            "slice-002": {"type": "design", "commands": []},
        })
        self.assertEqual(self.run_core("--part", "part-001", "--slice", "slice-001").returncode, 0)
        strict = self.run_core("--part", "part-001", "--slice", "slice-001", "--strict")
        self.assertEqual(strict.returncode, 1)
        self.assertIn("FAIL: No automated commands", strict.stdout)
        self.assertEqual(self.run_core("--part", "part-001", "--slice", "slice-002", "--strict").returncode, 0)

    def test_object_command_uses_cwd_and_env(self):
        (self.root / "sub").mkdir()
        code = ("import os,sys; sys.exit(0 if os.path.basename(os.getcwd())=='sub' "
                "and os.environ.get('BEACON_T')=='1' else 5)")
        self.write_manifest({"slice-001": {"commands": [
            {"run": py_command(code), "shell": "none", "cwd": "sub", "env": {"BEACON_T": "1"}},
        ]}})
        proc = self.run_core("--part", "part-001", "--slice", "slice-001")
        self.assertEqual(proc.returncode, 0, proc.stdout)

    def test_timeout_fails_the_command(self):
        self.write_manifest({"slice-001": {"commands": [
            {"run": py_command("import time; time.sleep(30)"), "shell": "none", "timeout": 1},
        ]}})
        started = time.monotonic()
        proc = self.run_core("--part", "part-001", "--slice", "slice-001")
        self.assertLess(time.monotonic() - started, 20)
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertEqual(self.results()["part-001"]["slice-001"]["commands"][0]["status"], "timeout")

    def test_chinese_manual_qa_in_a_utf8_manifest_without_bom(self):
        self.write_manifest({"slice-001": {"commands": ["exit 0"], "manualQa": ["檢查中文顯示"]}})
        proc = self.run_core("--part", "part-001", "--slice", "slice-001")
        self.assertIn("- not-run: 檢查中文顯示", proc.stdout)
        self.assertEqual(self.results()["part-001"]["slice-001"]["manualQa"],
                         [{"item": "檢查中文顯示", "status": "not-run"}])

    def test_manifest_with_bom_is_read(self):
        self.write_manifest({"slice-001": {"commands": ["exit 0"]}}, bom=True)
        self.assertEqual(self.run_core("--part", "part-001", "--slice", "slice-001").returncode, 0)

    def test_unknown_command_field_is_a_manifest_error(self):
        self.write_manifest({"slice-001": {"commands": [{"run": "exit 0", "workdir": "x"}]}})
        proc = self.run_core("--part", "part-001", "--slice", "slice-001")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("unknown field", proc.stdout)
        self.assertFalse((self.verification / "results.json").exists())

    def test_unknown_dependency_is_a_manifest_error(self):
        self.write_manifest({"slice-001": {"commands": ["exit 0"], "dependsOn": ["slice-404"]}})
        proc = self.run_core("--part", "part-001", "--slice", "slice-001")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("slice-404", proc.stdout)

    def test_all_runs_every_part(self):
        self.write_manifest({"slice-001": {"commands": ["exit 0"]}},
                            extra_parts={"part-002": {"slices": {"slice-001": {"commands": ["exit 0"]}}}})
        proc = self.run_core("--all")
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertIn("== part-001/slice-001 ==", proc.stdout)
        self.assertIn("== part-002/slice-001 ==", proc.stdout)

    def test_results_keep_the_other_slices(self):
        self.write_manifest({"slice-001": {"commands": ["exit 0"]}, "slice-002": {"commands": ["exit 0"]}})
        self.run_core("--part", "part-001", "--slice", "slice-001")
        self.run_core("--part", "part-001", "--slice", "slice-002")
        self.assertEqual(set(self.results()["part-001"]), {"slice-001", "slice-002"})

    def test_completes_when_output_is_closed_early(self):
        # Agents often pipe output into `head`; the run must still finish and record its results.
        self.write_manifest({"slice-001": {"commands": ["echo one", "echo two"]}})
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPT), "--manifest", str(self.manifest), "--part", "part-001", "--slice", "slice-001"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=str(self.root),
        )
        proc.stdout.close()
        self.assertEqual(proc.wait(timeout=120), 0)
        self.assertEqual(self.results()["part-001"]["slice-001"]["status"], "passed")

    def test_usage_errors_exit_2(self):
        self.write_manifest({"slice-001": {"commands": ["exit 0"]}})
        self.assertEqual(self.run_core("--slice", "slice-001").returncode, 2)
        self.assertEqual(self.run_core("--all", "--part", "part-001").returncode, 2)
        self.assertEqual(self.run_core("--part", "part-009").returncode, 2)


if __name__ == "__main__":
    unittest.main()
