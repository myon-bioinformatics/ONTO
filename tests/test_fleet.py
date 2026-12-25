"""🚢 Fleet contracts through the parent's shared checks (vendor/fleet_check.py): its locked bytes, and scripts."""
import unittest
from pathlib import Path

from _cli import cli_args

ROOT = Path(__file__).resolve().parents[1]
fleet = cli_args.load_vendored("onto_fleet_check", ROOT / "vendor/fleet_check.py")


class VendorLock(unittest.TestCase):
    def test_fleet_check_is_the_accepted_parent_commit(self):
        sources = {
            "vendor/fleet_check.py": (fleet.PARENT, "tools/fleet_check.py"),
            "AGENTS.md": (fleet.PARENT, "templates/agents/ONTO.md"),
            "vendor/cli_args.py": ("myon-bioinformatics/cli_args", "cli_args.py"),
            "vendor/cli_args-LICENSE": ("myon-bioinformatics/cli_args", "LICENSE"),
            "vendor/branch_trace.py": ("myon-bioinformatics/xprobe", "scripts/branch_trace.py"),
            "vendor/xprobe-LICENSE": ("myon-bioinformatics/xprobe", "LICENSE"),
            "vendor/pythdragoras_conditions.py": ("myon-bioinformatics/PythDRagoras", "pythlib/conditions.py"),
            "vendor/pythdragoras-LICENSE": ("myon-bioinformatics/PythDRagoras", "LICENSE"),
            "formal/lean-toolchain": (fleet.PARENT, "tests/fixtures/lean/lean-toolchain"),
            # 📜 Ironmate's JSON/TOON reader-writer and the codec it finds beside its ironlib (onto._ironmate)
            "vendor/ironmate/ironlib/json_structure.py": ("myon-bioinformatics/Ironmate", "ironlib/json_structure.py"),
            "vendor/ironmate/LICENSE": ("myon-bioinformatics/Ironmate", "LICENSE"),
            **{f"vendor/ironmate/toon_format/{name}": ("toon-format/toon-python", f"src/toon_format/{name}")
               for name in ("__init__.py", "_api.py", "_decoder.py", "_encoder.py", "_errors.py", "_text.py")},
            "vendor/ironmate/toon_format/LICENSE": ("toon-format/toon-python", "LICENSE"),
            # 🕸️ DRAgoWing's Mermaid relation diagrams (onto.py mermaid)
            "ontolib/relation_mermaid.py": ("myon-bioinformatics/DRAgoWing", "dragolib/relation_mermaid.py"),
            "vendor/DRAgoWing-LICENSE": ("myon-bioinformatics/DRAgoWing", "LICENSE"),
        }
        self.assertEqual(set(fleet.check_lock(ROOT, sources=sources)), set(sources))
        self.assertIs(cli_args.load_vendored("onto_fleet_check", ROOT / "vendor/fleet_check.py"), fleet)


# 🧰 Scripts: 📝 each one describes itself and ⌨️ one that reads sys.argv declares its arguments (argparse /
# cli_args). Read with ast, never run; the portfolio's script catalog reads the same facts.

class ScriptsDescribeThemselves(unittest.TestCase):
    def test_every_script_has_a_description_and_declared_arguments(self):
        fleet.check_scripts(ROOT)

    def test_pull_request_ci_stays_quick(self):
        # ⏱ push limited to branches, superseded PR runs cancelled, every job timed (fleet_check.check_ci)
        fleet.check_ci(fleet.repo_root(__file__))

    def test_no_top_level_vendor_package_imports(self):
        # 📦 vendored modules load by path under a repo-unique name (cli_args README: Loading a vendored copy)
        self.assertEqual(fleet.check_no_vendor_package_imports(ROOT), [])


class SharedJUnitHandoffTests(unittest.TestCase):
    def test_api_roles_share_one_full_suite_and_real_junit(self):
        job = fleet.workflow_job(ROOT, "consumer")
        for expected in ("uv run --no-project python -S scripts/ci_checks.py consumer-build",
                         "uv run --no-project python -S scripts/ci_checks.py consumer-query",
                         "uv run --no-project python -S scripts/ci_checks.py consumer-junit"):
            self.assertIn(expected, job)
        script = (ROOT / "scripts/ci_checks.py").read_text(encoding="utf-8")
        self.assertIn('"pytest==9.1.1"', script)
        self.assertIn("--junitxml={junit}", script)
        self.assertNotIn("consumer-unittest", job)
        self.assertNotIn("consumer-unittest", script)
        self.assertNotIn("def _run(", script)
        self.assertIn("check=True", script)
        self.assertEqual(job.count("scripts/ci_checks.py consumer-junit"), 1)
        # 🐺🎭 the suite runs under the sentinel and its observation is gated on declared propositions
        self.assertIn("--report-json build/sentinel/sentinel.json --facts-json build/sentinel/sentinel-facts.json\n"
                      '          --require "finishes=timed_out == false" --require "not_hung=hung == false"\n'
                      '          --expect "keeps_talking=longest_silence_seconds < 300" --\n'
                      "          uv run --no-project python -S scripts/ci_checks.py consumer-junit\n", job)
        self.assertEqual(job.count("myon-bioinformatics/myon-bioinformatics/.github/actions/sentinel@main"), 2)
        gate = job.split("name: Gate and preserve the suite observation", 1)[1].split("- name:", 1)[0]
        for expected in ("if: ${{ !cancelled() && hashFiles('build/sentinel/sentinel-facts.json') != '' }}",
                         "stage: gate", "artifact: sentinel-py${{ matrix.python }}"):
            self.assertIn(expected, gate)
        self.assertNotIn("continue-on-error", gate)
        self.assertNotIn("always()", gate)
        self.assertNotIn("--exit-mode", job)
        self.assertNotIn("|| true", job)
        self.assertEqual(script.count('"-m", "pytest"'), 1)
        self.assertIn('"-I", "-m", "pytest", "--import-mode=append"', script)
        self.assertNotIn("unittest discover", job)
        self.assertNotIn("python -m pytest", job)
        self.assertNotIn("steps.stdlib", job)
        self.assertNotIn("reports/junit.xml", job)
        self.assertIn("if: ${{ !cancelled() && steps.consumer_build.outcome == 'success' }}", job)
        self.assertIn("if: ${{ !cancelled() && steps.consumer_query.outcome == 'success' }}", job)
        self.assertNotIn("continue-on-error: true", job)
        self.assertIn("      fail-fast: false\n      matrix:", job)
        upload = job.split("name: Preserve raw JUnit (including failed tests)", 1)[1]
        for expected in ("if: ${{ !cancelled() }}", "name: junit-py${{ matrix.python }}",
                         "path: reports/", "if-no-files-found: error", "retention-days: 14"):
            self.assertIn(expected, upload)
        parity = fleet.workflow_job(ROOT, "python-result-parity")
        self.assertIn("github.event_name == 'pull_request' || github.event_name == 'push'", parity)
        self.assertIn('candidate-versions: "3.12"', parity)
        self.assertIn("compare-python-results@main", parity)
        lint = fleet.workflow_job(ROOT, "actionlint")
        self.assertIn("reusable-actionlint.yml@main", lint)
        self.assertIn("enforce-rfp: true", lint)
        collector = fleet.workflow_job(ROOT, "failure-identity")
        for expected in ("needs: [consumer, actionlint, python-result-parity]",
                         "if: ${{ !cancelled() && (github.event.schedule != '43 0-19,21-23 * * *' || contains(needs.*.result, 'failure')) }}",
                         "producer-failed: ${{ contains(needs.*.result, 'failure') }}",
                         "commit-sha: ${{ github.sha }}", "reusable-junit-identity.yml@main",
                         "contents: read", "actions: read"):
            self.assertIn(expected, collector)
        for version in ("3.12", "3.15"):
            self.assertIn(f"junit-py{version}/consumer.xml", collector)
            self.assertNotIn(f"junit-py{version}/junit.xml", collector)
        self.assertNotIn(": write", collector)


class SharedCommandTests(unittest.TestCase):
    def test_checked_consumer_runner_reports_exit_and_stdin(self):
        from runpy import run_path
        import subprocess
        import sys
        module = run_path(str(ROOT / "scripts/ci_checks.py"))
        command, run = module["Command"], module["run_command"]
        result = run(command([sys.executable, "-c", "import sys; print(sys.stdin.read())"]),
                     stdin="exact", check=True, capture=True)
        self.assertEqual(result.stdout.strip(), "exact")
        with self.assertRaises(subprocess.CalledProcessError) as failure:
            run(command([sys.executable, "-c", "raise SystemExit(7)"]), check=True)
        self.assertEqual(failure.exception.returncode, 7)

    def test_consumer_junit_requires_fresh_resolver_evidence(self):
        from runpy import run_path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch

        run_junit = run_path(str(ROOT / "scripts/ci_checks.py"))["cmd_consumer_junit"]
        for payload in (None, "", '{"schema":"onto-resolver-coverage/1"}'):
            with self.subTest(payload=payload), TemporaryDirectory() as directory:
                root = Path(directory)
                report = root / "reports/onto-resolver-coverage.json"
                report.parent.mkdir()
                report.write_text("stale evidence", encoding="utf-8")
                calls = []

                def run(command, **kwargs):
                    calls.append(command)
                    self.assertFalse(report.exists())
                    if "env" in kwargs:
                        self.assertEqual(kwargs["env"]["ONTO_RESOLVER_COVERAGE"], str(report))
                        if payload is not None:
                            report.write_text(payload, encoding="utf-8")

                with patch.dict(run_junit.__globals__, {
                    "run_command": run, "_temp_dir": lambda: root,
                    "_consumer_python": lambda: root / "python",
                }):
                    if payload:
                        self.assertEqual(run_junit(root), 0)
                        self.assertEqual(report.read_text(encoding="utf-8"), payload)
                    else:
                        with self.assertRaisesRegex(SystemExit, "Missing fresh ONTO resolver coverage evidence"):
                            run_junit(root)
                self.assertEqual(len(calls), 2)
