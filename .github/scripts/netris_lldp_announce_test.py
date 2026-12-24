#!/usr/bin/env python3
"""Tests for infra/netris/scripts/lldp_announce.py, the LLDP neighbor of the bare metal hosts.

Run: python3 -I .github/scripts/netris_lldp_announce_test.py
"""

from __future__ import annotations

import importlib.util
import struct
import unittest
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "infra/netris/scripts/lldp_announce.py"
SPEC = importlib.util.spec_from_file_location("lldp_announce", SCRIPT)
assert SPEC and SPEC.loader
lldp_announce = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(lldp_announce)

HEADER = " Interface   Type      Source    Model    MAC\n-----------------------------------------------\n"
DOMAINS = {
    "hgx-pod00-su0-h01": " vnet7       bridge    br-mgmt   virtio   52:54:09:00:00:02\n"
    " vnet8       network   bmc-net   virtio   52:54:00:c6:0d:21\n"
    " -           udp       -         virtio   52:24:89:38:44:11\n",
    "ns-leaf-0": " vnet1       bridge    br-mgmt   virtio   52:54:09:00:00:09\n",
}


class PortsTest(unittest.TestCase):
    def ports(self, domains: dict[str, str]) -> set[str]:
        def virsh(*args: str) -> str:
            if args == ("list", "--name"):
                return "\n".join(domains) + "\n\n"
            if domains[args[1]] == "gone":
                raise lldp_announce.subprocess.CalledProcessError(1, "virsh")
            if domains[args[1]] == "hangs":
                raise lldp_announce.subprocess.TimeoutExpired("virsh", 30)
            return HEADER + domains[args[1]] + "\n"

        with mock.patch.object(lldp_announce, "virsh", virsh):
            return lldp_announce.ports("bmc-net")

    def test_only_the_bridged_ports_of_bare_metal_hosts(self) -> None:
        # Not the switch, which reports its neighbors to the controller, and not the fabric tunnels.
        self.assertEqual(self.ports(DOMAINS), {"vnet7", "vnet8"})

    def test_a_vm_that_stops_meanwhile_does_not_hide_the_others(self) -> None:
        self.assertEqual(self.ports({"hgx-pod00-su0-h02": "gone", **DOMAINS}), {"vnet7", "vnet8"})

    def test_a_vm_that_does_not_answer_does_not_hide_the_others(self) -> None:
        self.assertEqual(self.ports({"hgx-pod00-su0-h02": "hangs", **DOMAINS}), {"vnet7", "vnet8"})


class FrameTest(unittest.TestCase):
    def test_the_mandatory_fields_in_order(self) -> None:
        mac = bytes.fromhex("fe5409000002")
        data = lldp_announce.frame(mac, "vnet7")
        self.assertEqual(data[:14], bytes.fromhex("0180c200000e") + mac + b"\x88\xcc")
        self.assertGreaterEqual(len(data), 60)
        at, fields = 14, []
        while True:
            head = struct.unpack("!H", data[at : at + 2])[0]
            kind, size = head >> 9, head & 0x1FF
            if kind == 0:
                break
            fields.append((kind, data[at + 2 : at + 2 + size]))
            at += 2 + size
        self.assertEqual(fields, [(1, b"\x04" + mac), (2, b"\x05vnet7"), (3, b"\x00\x78")])


class ServiceTest(unittest.TestCase):
    def test_the_lab_starts_it_and_its_removal_stops_it(self) -> None:
        tasks = yaml.safe_load((ROOT / "infra/netris/roles/setup-bmc/tasks/main.yml").read_text(encoding="utf-8"))
        start = next(str(task) for task in tasks if "lldp_announce.py" in str(task))
        self.assertIn("--unit osac-lldp-announce", start)
        self.assertIn("{{ bmc_net_name }}", start)
        destroy = ROOT / "infra/netris/netris-lab/roles/lab_destroy/tasks/main.yml"
        self.assertIn("systemctl stop osac-lldp-announce", destroy.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
