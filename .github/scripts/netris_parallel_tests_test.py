#!/usr/bin/env python3
"""What the Netris jobs run at the same time.

Run: python3 -I .github/scripts/netris_parallel_tests_test.py
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]


def workers(target: str) -> list[int]:
    """The -n value of every pytest command of the make target."""
    recipe = subprocess.run(["make", "-n", target], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [int(count) for count in re.findall(r"uv run pytest .*? -n (\d+) ", recipe)]


def sanity_regression_commands(**lab: str) -> list[str]:
    """The pytest commands that test-bmaas-sanity-regression runs with these lab facts."""
    with tempfile.TemporaryDirectory() as tmp:
        uv = Path(tmp) / "uv"
        uv.write_text(f'#!/bin/sh\necho "$*" >> {tmp}/calls\n', encoding="utf-8")
        uv.chmod(0o755)
        subprocess.run(
            ["make", "test-bmaas-sanity-regression", f"OSAC_MONO_DIR={tmp}", f"REPORTS_DIR={tmp}/r"],
            cwd=ROOT,
            env={"PATH": f"{tmp}:{os.environ['PATH']}", **lab},
            capture_output=True,
            check=True,
        )
        return (Path(tmp) / "calls").read_text(encoding="utf-8").splitlines()


class WorkersTest(unittest.TestCase):
    def test_sanity_runs_one_worker_per_test(self) -> None:
        # Three of its four tests hold one of the three hosts, the fourth holds none.
        self.assertEqual(workers("test-bmaas-sanity"), [4])

    def test_osac_does_not_undo_the_sanity_workers(self) -> None:
        # Its pyproject.toml keeps the tests of a file on one worker, and two of the long ones share a file.
        # Its conftest.py runs everything serially when the path is tests/e2e/bmaas/.
        recipe = subprocess.run(
            ["make", "-n", "test-bmaas-sanity"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout
        for command in (recipe, sanity_regression_commands()[0]):
            self.assertRegex(command, r"run pytest tests/e2e/bmaas/sanity/ .*-n 4 --dist load ")

    def test_regression_runs_alone_after_the_sanity_tests(self) -> None:
        # One of its tests takes every host, another checks that the inventory did not change.
        regression = sanity_regression_commands()[1]
        self.assertIn("tests/e2e/bmaas/ -m regression and not sanity -x -n 0 ", regression)

    def test_both_tiers_share_the_hosts_when_the_exhaustion_test_has_its_own(self) -> None:
        both, alone = sanity_regression_commands(
            OSAC_BMI_EXHAUSTION_HOST_LABEL="osac.openshift.io/host-type=exhaustion", OSAC_BMI_TEST_WORKERS="4"
        )
        self.assertIn(
            "tests/e2e/bmaas/ -m (sanity or regression) and not runs_alone -x -n 4 --dist load ", both
        )
        self.assertIn("tests/e2e/bmaas/ -m runs_alone -x -n 0 ", alone)

    def test_the_event_store_outlasts_the_parallel_tests(self) -> None:
        # At its default of 1000 the billing test lost its own events (run 51577373383).
        values = (ROOT / "infra/netris/roles/prep-osac/tasks/generate-values.yml").read_text(encoding="utf-8")
        self.assertIn("'metering': {'echoAdapter': {'maxEvents': 10000}}", values)

    def test_both_tiers_run_and_either_can_fail_the_suite(self) -> None:
        # (sanity, regression, TEST filter) -> exit code; pytest exits with 5 when the filter leaves no test.
        cases = {(0, 0, ""): 0, (1, 0, ""): 1, (0, 1, ""): 1, (5, 0, ""): 5, (5, 0, "cpu"): 0, (5, 5, "typo"): 5}
        for (sanity, regression, test), wanted in cases.items():
            with tempfile.TemporaryDirectory() as tmp:
                uv = Path(tmp) / "uv"
                uv.write_text(
                    f"""#!/bin/sh
echo "$*" >> {tmp}/calls
case "$*" in *'bmaas/sanity/ '*) exit {sanity} ;; *) exit {regression} ;; esac
""",
                    encoding="utf-8",
                )
                uv.chmod(0o755)
                run = subprocess.run(
                    [
                        "make",
                        "test-bmaas-sanity-regression",
                        f"OSAC_MONO_DIR={tmp}",
                        f"REPORTS_DIR={tmp}/r",
                        f"TEST={test}",
                    ],
                    cwd=ROOT,
                    env={"PATH": f"{tmp}:{os.environ['PATH']}"},
                    capture_output=True,
                    text=True,
                )
                said = f"sanity {sanity}, regression {regression}, TEST={test}: {run.stdout}"
                self.assertEqual(run.returncode, 0 if wanted == 0 else 2, said)
                if wanted:
                    self.assertIn(f"Error {wanted}", run.stderr, said)
                self.assertEqual(len((Path(tmp) / "calls").read_text().splitlines()), 2, said)

    def test_caas_references_run_alone_after_the_clusters_and_either_can_fail(self) -> None:
        # (caas, references, TEST filter) -> exit code
        cases = {(0, 0, ""): 0, (1, 0, ""): 1, (0, 1, ""): 1, (5, 0, ""): 5, (5, 0, "iam"): 0, (0, 5, "create"): 0}
        for (caas, references, test), wanted in cases.items():
            with tempfile.TemporaryDirectory() as tmp:
                uv = Path(tmp) / "uv"
                uv.write_text(
                    f"""#!/bin/sh
echo "$*" >> {tmp}/calls
case "$*" in *'e2e/caas/ '*) exit {caas} ;; *) exit {references} ;; esac
""",
                    encoding="utf-8",
                )
                uv.chmod(0o755)
                run = subprocess.run(
                    ["make", "test-caas-sanity-regression", f"OSAC_MONO_DIR={tmp}", f"REPORTS_DIR={tmp}/r", f"TEST={test}"],
                    cwd=ROOT,
                    env={"PATH": f"{tmp}:{os.environ['PATH']}"},
                    capture_output=True,
                    text=True,
                )
                said = f"caas {caas}, references {references}, TEST={test}: {run.stdout}{run.stderr}"
                self.assertEqual(run.returncode, 0 if wanted == 0 else 2, said)
                clusters, after = (Path(tmp) / "calls").read_text(encoding="utf-8").splitlines()
                self.assertIn("run pytest tests/e2e/caas/ ", clusters)
                self.assertIn(" -n 3 --dist loadgroup ", clusters)
                self.assertIn("run pytest tests/e2e/references/ ", after)
                self.assertIn(" -n 0 ", after)

    def test_networking_stays_serial(self) -> None:
        # One ordered module that holds all three hosts at once.
        self.assertEqual(workers("test-bmaas"), [0])


class InstallOrderTest(unittest.TestCase):
    def plan(self, *variables: str, suite: str = "bmaas") -> str:
        command = ["make", "-n", "-C", str(ROOT / "infra/netris"), "run-osac-setup", f"DEPLOY_SUITE={suite}", *variables]
        env = {"PATH": os.environ["PATH"]}
        return subprocess.run(command, capture_output=True, text=True, check=True, env=env).stdout

    def test_ci_waits_for_the_images_only_before_the_application_chart(self) -> None:
        plan = self.plan("RUNNER_TEMP=/runner/temp")
        script = ROOT / "scripts/ec2-runner/build-components.sh"
        wait = f"COMPONENT_STATE_DIR='/runner/temp/component-build' {script}"
        order = [plan.index(step) for step in ("make install-infra \\", f"{wait} wait", "make install-osac \\")]
        self.assertEqual(order, sorted(order))
        self.assertIn(f"|| {{ {wait} abort; exit 1; }}", plan)

    def test_a_deploy_outside_ci_has_no_images_to_wait_for(self) -> None:
        self.assertNotIn("build-components.sh", self.plan())

    def test_mce_starts_early_only_where_the_profile_installs_it(self) -> None:
        for suite, early in {"caas": True, "maas": True, "full": True, "bmaas": False, "vmaas": False}.items():
            with self.subTest(suite=suite):
                self.assertEqual("start-mce-early.sh" in self.plan("KUBECONFIG=/dev/null", suite=suite), early)


class EarlyMceTest(unittest.TestCase):
    """start-mce-early.sh against a fake oc: the CSV succeeds on its second read."""

    def run_script(self, *, exists: bool, failing_creates: int) -> tuple[subprocess.CompletedProcess, int]:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "sleep").write_text("#!/bin/sh\n")
            (Path(tmp) / "oc").write_text(
                f"""#!/bin/sh
echo "$1 $2" >> {tmp}/calls
case "$1 $2" in
"get csv") [ "$(grep -c 'get csv' {tmp}/calls)" -gt 1 ] && echo "multicluster-engine.v2.17.0   Succeeded" || echo "multicluster-engine.v2.17.0   Installing" ;;
"get multiclusterengine") exit {0 if exists else 1} ;;
"create --request-timeout=30s") grep -q '^kind: MultiClusterEngine$' && [ "$(grep -c 'create ' {tmp}/calls)" -gt {failing_creates} ] ;;
esac
"""
            )
            for name in ("sleep", "oc"):
                (Path(tmp) / name).chmod(0o755)
            run = subprocess.run(
                [str(ROOT / "infra/netris/scripts/start-mce-early.sh")],
                env={"PATH": f"{tmp}:{os.environ['PATH']}"},
                capture_output=True,
                text=True,
                timeout=30,
            )
            return run, (Path(tmp) / "calls").read_text().count("create --request-timeout=30s")

    def test_it_creates_mce_once_the_operator_is_ready(self) -> None:
        run, creates = self.run_script(exists=False, failing_creates=2)
        self.assertEqual((run.returncode, creates), (0, 3), run.stderr)
        self.assertIn("=== Started MCE", run.stdout)

    def test_it_leaves_an_existing_mce_alone(self) -> None:
        run, creates = self.run_script(exists=True, failing_creates=0)
        self.assertEqual((run.returncode, creates), (0, 0), run.stderr)

    def test_a_failure_is_reported_and_left_to_the_hook(self) -> None:
        run, creates = self.run_script(exists=False, failing_creates=99)
        self.assertEqual((run.returncode, creates), (1, 6))
        self.assertIn("the configure-mce hook creates it", run.stdout)


class GatherTest(unittest.TestCase):
    def test_both_diagnostics_run_and_either_can_fail_the_step(self) -> None:
        for suite in ("bmaas", "vmaas", "caas"):
            path = ROOT / f".github/workflows/e2e-{suite}-netris-full-install.yml"
            steps = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]["e2e"]["steps"]
            step = next(s for s in steps if s.get("name") == "Gather infra and management cluster diagnostics")
            for failing, code in (("none", 0), ("gather-infra", 1), ("gather-mgmt-cluster", 1)):
                with tempfile.TemporaryDirectory() as tmp:
                    make = Path(tmp) / "make"
                    make.write_text(f'#!/bin/sh\necho "ran $*"\ncase "$*" in *{failing}*) exit 2 ;; esac\n')
                    make.chmod(0o755)
                    env = {"PATH": f"{tmp}:{os.environ['PATH']}", "RUNNER_TEMP": tmp}
                    run = subprocess.run(
                        ["bash", "-eo", "pipefail", "-c", step["run"]], cwd=tmp, env=env, capture_output=True, text=True
                    )
                self.assertEqual(run.returncode, code, f"{suite}, {failing}: {run.stderr}")
                for target in ("gather-infra", "gather-mgmt-cluster"):
                    self.assertIn(target, run.stdout, f"{suite}, {failing}")


if __name__ == "__main__":
    unittest.main()
