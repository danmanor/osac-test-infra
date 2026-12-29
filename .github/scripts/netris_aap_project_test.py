#!/usr/bin/env python3
"""Packs an AAP project with prep-osac's own command and unpacks it the way AAP does.

AAP writes every archive member as a plain file: a symbolic link breaks the project
update, and a hard link becomes an empty file. tar stores a dereferenced link as a
hard link when its target is in the archive too, so a role could silently turn empty.

Run: python3 -I .github/scripts/netris_aap_project_test.py
"""

from __future__ import annotations

import base64
import io
import os
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

import yaml

ROLE = Path(__file__).resolve().parents[2] / "infra/netris/roles/prep-osac"
PLAYBOOK = "osac-aap/playbook_osac_network_task.yml"
CSI_CHART = "osac-csi-driver/charts/csi-driver/Chart.yaml"
ROLES = "osac-aap/collections/ansible_collections/osac/templates/roles"


def unpack_like_aap(archive: bytes) -> dict[str, bytes]:
    """awx/playbooks/action_plugins/project_archive.py: strip a single top directory, write each member's content."""
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        members = tar.getmembers()
        tops = {member.name.split("/")[0] for member in members}
        start = len(tops.pop()) + 1 if len(tops) == 1 else 0
        return {
            member.name[start:]: tarfile.ExFileObject(tar, member).read()
            for member in members
            if member.name[start:] and not member.isdir()
        }


class AapProjectTest(unittest.TestCase):
    def test_links_are_files_and_unneeded_directories_are_left_out(self) -> None:
        tasks = yaml.safe_load((ROLE / "tasks/aap-project.yml").read_text())
        command = tasks[0]["ansible.builtin.shell"]["cmd"]
        with tempfile.TemporaryDirectory() as directory:
            checkout = Path(directory)
            for name in (
                PLAYBOOK,
                CSI_CHART,
                f"{ROLES}/real/tasks/main.yml",
                f"{ROLES}/real/tests/test.yml",
                "osac-aap/vendor/a.yml",
                "osac-aap/tests/b.yml",
                "osac-aap/execution-environment/c.yml",
                "osac-csi-driver/main.go",
                "osac-ui/d.ts",
            ):
                (checkout / name).parent.mkdir(parents=True, exist_ok=True)
                (checkout / name).write_text(name)
            (checkout / ROLES / "linked").symlink_to("real")
            result = subprocess.run(
                ["bash", "-c", command],
                env={**os.environ, "OSAC_DIR": directory},
                capture_output=True,
                check=True,
            )
        files = unpack_like_aap(base64.b64decode(result.stdout))
        self.assertEqual(
            files,
            {
                PLAYBOOK: PLAYBOOK.encode(),
                CSI_CHART: CSI_CHART.encode(),
                f"{ROLES}/real/tasks/main.yml": f"{ROLES}/real/tasks/main.yml".encode(),
                f"{ROLES}/real/tests/test.yml": f"{ROLES}/real/tests/test.yml".encode(),
                f"{ROLES}/linked/tasks/main.yml": f"{ROLES}/real/tasks/main.yml".encode(),
                f"{ROLES}/linked/tests/test.yml": f"{ROLES}/real/tests/test.yml".encode(),
            },
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
