#!/usr/bin/env python3
"""Announce an LLDP neighbor to the bare metal hosts on their management and BMC ports.

    lldp_announce.py <libvirt network> [--interval SECONDS] [--rounds N]

The Ironic ramdisk collects LLDP on every NIC, three times per boot, and gives up
30 seconds after the last neighbor it heard. The switches announce themselves on
the fabric NICs, but nothing did on the bridged ones, so each boot lost 90 seconds.
A bare metal host is a running VM with a port on the given network (bmc-net). The
frames go to the ports of those VMs only: the switches share the management bridge
and report their neighbors to the Netris controller. setup-bmc starts it.
"""

from __future__ import annotations

import argparse
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

LLDP_MULTICAST = bytes.fromhex("0180c200000e")
LLDP_ETHERTYPE = 0x88CC
TTL_SECONDS = 120


def virsh(*args: str) -> str:
    return subprocess.run(["virsh", *args], capture_output=True, text=True, timeout=30, check=True).stdout


def ports(network: str) -> set[str]:
    """The host side of every bridged NIC of the running VMs that have a port on the network."""
    found: set[str] = set()
    for name in virsh("list", "--name").split():
        try:
            rows = [line.split() for line in virsh("domiflist", name).splitlines()[2:]]
        except subprocess.SubprocessError as error:  # it stopped between the two calls, or libvirt is busy with it
            print(f"{name}: {error}", file=sys.stderr, flush=True)
            continue
        rows = [row for row in rows if len(row) >= 3]  # interface, type, source, model, mac
        if any(row[1] == "network" and row[2] == network for row in rows):
            found |= {row[0] for row in rows if row[1] in ("network", "bridge") and row[0] != "-"}
    return found


def tlv(kind: int, value: bytes) -> bytes:
    return struct.pack("!H", kind << 9 | len(value)) + value


def frame(mac: bytes, port: str) -> bytes:
    """An LLDP frame with the mandatory fields: chassis (a MAC), port (an interface name), lifetime, end."""
    fields = tlv(1, b"\x04" + mac) + tlv(2, b"\x05" + port.encode()) + tlv(3, struct.pack("!H", TTL_SECONDS))
    return (LLDP_MULTICAST + mac + struct.pack("!H", LLDP_ETHERTYPE) + fields + tlv(0, b"")).ljust(60, b"\0")


def announce(port: str) -> None:
    with socket.socket(socket.AF_PACKET, socket.SOCK_RAW) as raw:
        raw.bind((port, 0))
        raw.send(frame(raw.getsockname()[4], port))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("network")
    parser.add_argument("--interval", type=float, default=2)
    parser.add_argument("--rounds", type=int, default=0, help="0 runs forever")
    args = parser.parse_args()
    known: set[str] = set()
    done = 0
    while not args.rounds or done < args.rounds:
        done += 1
        try:
            current = ports(args.network)
        except (OSError, subprocess.SubprocessError) as error:
            print(f"cannot list the ports: {error}", file=sys.stderr, flush=True)
            current = set()
        if current != known:
            print(f"announcing on {', '.join(sorted(current)) or 'no port'}", flush=True)
            known = current
        for port in sorted(current):
            try:
                announce(port)
            except OSError as error:  # its VM stopped, or is starting
                if Path(f"/sys/class/net/{port}").exists():
                    print(f"{port}: {error}", file=sys.stderr, flush=True)
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
