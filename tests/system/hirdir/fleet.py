"""Write the simulated devices for the system test with hirdir, on the host (CFG-025).

``python -m tests.system.hirdir.fleet OUT`` writes into ``OUT``:

- ``sim/data/COMMUNITY/…``: one IOS XE device per address, from the
  simulator dataset (ADR-034). Every device has the same community, as in a
  network where vakr gives each new device one default credential, so
  snmpsim picks the file by the address that was asked. ``lab-stk-01`` is a
  Catalyst 9300 stack of three and ``lab-rtr-01`` a router with ENTITY-MIB
  and no stack table (ADR-038); the others have no ENTITY-MIB;
- ``seen/NAME``: what ``inv.py hardware NAME`` prints once hirdir holds the
  hardware that vakr saw on the device (P-336);
- ``addresses.txt``: those addresses, in the order snmpsim must listen on them;
- ``credentials.toml``: the community, generated for this run (mode 0600);
- ``inventory.toml``: what vakr polled before it joined hirdir;
- ``after.toml``: the same file once hirdir has taken its part;
- ``wheels.txt``: as the two-position harness writes it.

Dependencies:
    tests.simulators.snmp: The dataset, its hardware, the community, and the
        ``.snmprec`` writer.
    tests.system.hirdir.inv: The devices that hirdir has.
    tests.system.mpos.simdata: The wheels of the simulator.

Safety:
    The community is in ``credentials.toml`` and in a folder's name, and is never printed.

Example:
    $ uv run python -m tests.system.hirdir.fleet dist/hirdir-test/<run>/work/fleet
"""

import sys
from collections.abc import Sequence
from pathlib import Path

from tests.simulators.snmp.hardware_dataset import (
    PID,
    ROUTER_PID,
    ROUTER_SERIAL,
    STACK_SERIALS,
    hardware_records,
)
from tests.simulators.snmp.iosxe_dataset import device_records, router, switch
from tests.simulators.snmp.simkit import fake_community
from tests.simulators.snmp.snmprec import write_snmprec
from tests.system.hirdir.inv import DEVICES, REPLACEMENT, SOLO
from tests.system.mpos.simdata import REPO, SIM_WHEELS, locked_wheel

SILENT = 200
"""From this last octet on, nothing answers."""
ROUTER = DEVICES[0]
"""The router with ENTITY-MIB: one chassis, two modules, no stack table."""
PLAIN = DEVICES[3]
"""A router with no ENTITY-MIB, as every other device."""
ROLES = ("master", "standby", "member")
"""The roles of switches 1 to 3 of the stack ``stack3``, in the words of hirdir (P-336)."""

_SITE = """config_version = 5

[[regions]]
name = "Lab"

[[sites]]
name = "Alpha"
code = "LBA"
region = "Lab"
"""
_DEVICE = """
[[devices]]
name = "{name}"
address = "{prefix}{host}"
site = "{site}"
credential = "lab"
comment = "typed in vakr"
"""


def write_fleet(out: Path, prefix: str) -> None:
    """Write every file.

    Args:
        out: The directory; made if it is missing.
        prefix: The first three octets of the device network, with a dot.

    Returns:
        None

    Raises:
        OSError: If a file can't be written.
    """
    community = fake_community("hirdir")
    data = out / "sim" / "data" / community
    data.mkdir(parents=True)
    stacks = {one.host for one in DEVICES if one.stack}
    hosts = [*(one.host for one in DEVICES if one.host < SILENT), REPLACEMENT, SOLO]
    for index, host in enumerate(hosts):
        spec = switch(1) if host in stacks else router(index + 1)
        shape = "stack3" if host in stacks else "router" if host == ROUTER.host else "none"
        # snmpsim numbers its addresses in the order it is given them.
        write_snmprec(data / f"1.3.6.1.6.1.1.{index}.snmprec",
                      device_records(spec) + hardware_records(shape))  # fmt: skip
    write_seen(out / "seen", next(one.name for one in DEVICES if one.stack))
    (out / "addresses.txt").write_text("".join(f"{prefix}{host}\n" for host in hosts))
    secret = out / "credentials.toml"
    secret.touch(mode=0o600)
    secret.write_text(f'[credentials.lab]\nversion = "2c"\ncommunity = "{community}"\n')
    ours = {"edge1": DEVICES[0].host, "lab-rtr-02": DEVICES[1].host, "solo-rtr": SOLO}
    blocks = {name: _DEVICE.format(name=name, host=host, prefix=prefix, site="Alpha")
              for name, host in ours.items()}  # fmt: skip
    (out / "inventory.toml").write_text(_SITE + "".join(blocks.values()))
    # hirdir names the site from now on. By its code, the file finds it under both names.
    (out / "after.toml").write_text("config_version = 5\n"
                                    + blocks["solo-rtr"].replace('"Alpha"', '"LBA"'))  # fmt: skip
    wheels = [locked_wheel(REPO / "uv.lock", name) for name in SIM_WHEELS]
    (out / "wheels.txt").write_text("".join(f"{url} {digest}\n" for url, digest in wheels))


def write_seen(seen: Path, stack: str) -> None:
    """Write what hirdir is to hold as seen, in the lines of ``inv.py hardware``.

    Args:
        seen: The directory; made if it is missing.
        stack: The name of the stack of three.

    Returns:
        None

    Raises:
        OSError: If a file can't be written.
    """
    seen.mkdir(parents=True, exist_ok=True)
    (seen / ROUTER.name).write_text(f"{ROUTER_PID} {ROUTER_SERIAL}\n")
    members = (f"{n} {STACK_SERIALS[n]} {PID} {role}\n" for n, role in enumerate(ROLES, 1))
    (seen / stack).write_text("".join(members))
    # vakr reports no PID and no serial number of it, never "".
    (seen / PLAIN.name).write_text("None None\n")


def main(argv: Sequence[str]) -> int:
    """Write the fleet.

    Args:
        argv: The output directory, and the device network's first three octets.

    Returns:
        int: 0, or 2 for a usage error.

    Raises:
        OSError: As ``write_fleet``.
    """
    if len(argv) != 2:
        print("usage: fleet.py OUT PREFIX", file=sys.stderr)
        return 2
    write_fleet(Path(argv[0]), argv[1])
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
