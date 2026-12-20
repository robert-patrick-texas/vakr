"""What people do in hirdir, for the system test of vakr with hirdir (CFG-025, blueprint E.43).

The harness runs this inside hirdir's container with the interpreter of
hirdir's package, ``inv.py WHAT ...``. It signs in as the Admin that the
harness made, and asks hirdir's API on the loopback address:

- ``seed PREFIX``: an inventory of two sites, two circuits and the devices
  of ``DEVICES``, each with vakr's box ticked but for one; vakr as an
  external system; and two service accounts. It prints their two tokens, as
  lines of ``[secrets]``;
- ``tick NAME``, ``untick NAME``: vakr's box on a device;
- ``rename NAME NEW``, ``retire NAME``: a change of a device;
- ``watch NAME full|ping``: how a tool is to watch a device (hirdir 0.9.27 on);
- ``model PID``: a model of the catalog with this PID, of a vendor with enterprise number 9;
- ``replace NAME ADDRESS``: other hardware takes the place of a device, at
  another address;
- ``seen``: per registration with vakr, tab-separated, ``name form status
  external_id observed_status observed_at own_admin_state``; the last is
  vakr's own state, ``None`` where hirdir has none or keeps none (before 0.9.27);
- ``hardware NAME``: the hardware that hirdir holds as seen on a device (P-336):
  for an item ``pid serial_number``, and for a stack a line ``position
  serial_number pid role`` for each member seen, by position; ``None`` for no value;
- ``hid NAME``: the key of a device, a circuit, a site or a region in use;
- ``interrupt``: wait until hirdir applies an import, and kill the process that does.

Dependencies:
    json, sqlite3, urllib: Standard library only. ``fleet.py`` reads ``DEVICES`` on the host.

Safety:
    For a throwaway hirdir. Only ``seed`` prints a token, and the harness
    sends that into the nodes' credentials files and shows it nowhere.

Example:
    $ /opt/hirdir/venv/bin/python /lab/inv.py seen
"""

import json
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from contextlib import closing
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlencode

API = "http://127.0.0.1:8715/api/v1"
CODE_FILE = Path("/root/lab-access-code")


class Device(NamedTuple):
    """A device in hirdir.

    Attributes:
        name: Its host name in hirdir.
        host: The last octet of its address.
        site: The code of its site.
        stack: Whether it is a stack of two units.
        ticked: Whether vakr's box is ticked from the start.
    """

    name: str
    host: int
    site: str = "lba"
    stack: bool = False
    ticked: bool = True


DEVICES = (
    Device("lab-rtr-01", 40),  # vakr polls it already, as edge1
    Device("lab-rtr-02", 41),  # vakr polls it already, under this name
    Device("lab-rtr-03", 42, "lbb"),  # is replaced later, by hardware at REPLACEMENT
    Device("lab-rtr-04", 43),
    Device("lab-stk-01", 45, stack=True),
    Device("lab-dead-01", 200),  # nothing answers there
    Device("lab-spare-01", 201, ticked=False),  # not vakr's
)
REPLACEMENT = 44
"""The last octet of the new hardware's address."""
SOLO = 46
"""The last octet of the device that vakr polls and hirdir doesn't have."""


class Hirdir:
    """hirdir's API, as its Admin."""

    def __init__(self) -> None:
        """Sign in.

        Args:
            None

        Returns:
            None

        Raises:
            urllib.error.HTTPError: If hirdir refuses the access code.
        """
        self.token = ""
        code = CODE_FILE.read_text().strip()
        self.token = self.ask(
            "POST", "/auth/sign-in", {"username": "ada", "access_code": code})["token"]  # fmt: skip

    def ask(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        """Send one request.

        Args:
            method: The HTTP method.
            path: The path under ``/api/v1``.
            body: The JSON body, if any.

        Returns:
            Any: The JSON answer, or ``None`` when it is empty.

        Raises:
            SystemExit: If hirdir refuses it, with its answer.
        """
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {self.token}"}
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(API + path, data, headers, method=method)  # noqa: S310
        try:
            with urllib.request.urlopen(request, timeout=60) as answer:  # noqa: S310
                text = answer.read()
        except urllib.error.HTTPError as exc:
            raise SystemExit(f"inv: {method} {path}: {exc.code} {exc.read().decode()}") from None
        return json.loads(text) if text else None

    def make(self, path: str, **fields: Any) -> dict[str, Any]:
        """Create a record.

        Args:
            path: The route of its kind.
            **fields: Its fields.

        Returns:
            dict[str, Any]: The record.

        Raises:
            SystemExit: As ``ask``.
        """
        return self.ask("POST", path, fields)

    def registrations(self) -> list[dict[str, Any]]:
        """Return the registrations with vakr.

        Args:
            None

        Returns:
            list[dict[str, Any]]: Each as hirdir writes it, also those that ended.

        Raises:
            SystemExit: As ``ask``.
        """
        return self.ask("GET", "/registrations?limit=1000&include_archived=true")["items"]

    def find(self, name: str) -> tuple[str, dict[str, Any]]:
        """Find a device or a place in use by its name.

        Args:
            name: The host name of an item, or the name of a stack, a circuit, a site or a region.

        Returns:
            tuple[str, dict[str, Any]]: Its route, such as ``/items``, and the record.

        Raises:
            SystemExit: If there is not exactly one.
        """
        for route, field in (("/device-groups", "name"), ("/items", "hostname"),
                             ("/circuits", "name"), ("/sites", "name"),
                             ("/regions", "name")):  # fmt: skip
            condition = json.dumps({"field": field, "op": "eq", "value": name})
            found = self.ask("GET", f"{route}?{urlencode({'filter': condition})}")["items"]
            if len(found) == 1:
                return route, self.ask("GET", f"{route}/{found[0]['hid']}")
        raise SystemExit(f"inv: nothing is named {name}")


def seed(hirdir: Hirdir, prefix: str) -> None:
    """Fill an empty hirdir, and print the two tokens for vakr.

    Args:
        hirdir: The API.
        prefix: The first three octets of the device network, with a dot.

    Returns:
        None

    Raises:
        SystemExit: If hirdir refuses a record.
    """
    vakr = hirdir.make("/external-systems", name="vakr", short_name="vakr", kind="monitoring",
                       integration="registered")  # fmt: skip
    operator = hirdir.make("/operators", label="Lab operations")["hid"]
    carrier = hirdir.make("/vendors", name="Example Carrier")["hid"]
    region = hirdir.make("/regions", name="Lab region", code="lab")["hid"]
    rooms = {}
    for code, name in (("lba", "Lab Alpha"), ("lbb", "Lab Beta")):
        site = hirdir.make("/sites", name=name, code=code, region_hid=region,
                           time_zone="America/Chicago")  # fmt: skip
        rooms[code] = hirdir.make("/locations", name=f"{name} room", site_hid=site["hid"])["hid"]
    hids = {}
    for device in DEVICES:
        hids[device.name] = _device(hirdir, device, prefix, rooms[device.site], operator)
        if device.ticked:
            key = "group_hid" if device.stack else "item_hid"
            hirdir.make("/registrations", system_hid=vakr["hid"], status="pending",
                        **{key: hids[device.name]})  # fmt: skip
    _circuit(hirdir, carrier, "EXC-0001", ("200", "50"), {
        "a": (rooms["lbb"], hids["lab-rtr-03"], "Gi0/0/0"),
        "z": (rooms["lba"], hids["lab-rtr-04"], "GigabitEthernet0/0/0")})  # fmt: skip
    _circuit(hirdir, carrier, "EXC-0002", ("300", "30"),
             {"a": (rooms["lba"], hids["lab-rtr-01"], "Gi0/0/0")})  # fmt: skip
    print("\n[secrets]")
    for name, role in (("hirdir", "viewer"), ("hirdir-report", "inventory")):
        user = hirdir.make("/users", username=f"vakr-{name}", kind="service", role=role)["user"]
        secret = hirdir.make(f"/users/{user['hid']}/service-tokens", name="lab")["secret"]
        print(f'{name} = "{secret}"')


def _device(hirdir: Hirdir, device: Device, prefix: str, room: str, operator: str) -> str:
    """Create a device with its address.

    Args:
        hirdir: The API.
        device: What to make.
        prefix: The first three octets of its address.
        room: The key of its location.
        operator: The key of its operator.

    Returns:
        str: The key of the item, or of the stack.

    Raises:
        SystemExit: If hirdir refuses it.
    """
    unit = {"name": f"{device.name} unit 1"} if device.stack else {}
    item = hirdir.make("/items", hostname=device.name, location_hid=room, operator_hid=operator,
                       lifecycle_state="Prod", serial_number=f"SIM{device.host:05d}",
                       **unit)  # fmt: skip
    hirdir.make("/addresses", address=f"{prefix}{device.host}", item_hid=item["hid"],
                is_primary=True)  # fmt: skip
    if not device.stack:
        return item["hid"]
    second = hirdir.make("/items", name=f"{device.name} unit 2", location_hid=room,
                         serial_number=f"SIM{device.host:05d}B")  # fmt: skip
    version = hirdir.ask("GET", f"/items/{item['hid']}")["row_version"]
    made = hirdir.make(f"/items/{item['hid']}/make-stack", name=device.name, row_version=version,
                       members=[{"item_hid": second["hid"], "position": 2}])  # fmt: skip
    return made["hid"]


def _circuit(hirdir: Hirdir, carrier: str, name: str, rates: tuple[str, str],
             sides: dict[str, tuple[str, str, str]]) -> None:  # fmt: skip
    """Create a circuit and say where it lands.

    Args:
        hirdir: The API.
        carrier: The key of its carrier.
        name: Its name, from which its IDs are made.
        rates: The download and upload rates, in Mb/s: what each end receives and sends.
        sides: Per side, ``a`` or ``z``, the keys of the location and the item, and the interface.

    Returns:
        None

    Raises:
        SystemExit: If hirdir refuses it.
    """
    made = hirdir.make("/circuits", name=name, enterprise_circuit_id=name, carrier_hid=carrier,
                       carrier_circuit_id=f"CKT/{name}", circuit_type="point_to_point",
                       port_mbps="1000", down_mbps=rates[0], up_mbps=rates[1],
                       z_note=None if "z" in sides else "the carrier's hub",
                       **{f"{side}_location_hid": room for side, (room, _, _) in sides.items()},
                       )  # fmt: skip
    hirdir.make(f"/circuits/{made['hid']}/devices", devices=[
        {"side": side, "item_hid": item, "interface": interface}
        for side, (_, item, interface) in sides.items()])  # fmt: skip


def tick(hirdir: Hirdir, name: str, ticked: bool) -> None:
    """Tick vakr's box on a device, or clear it.

    Args:
        hirdir: The API.
        name: The device.
        ticked: Whether vakr should watch it.

    Returns:
        None

    Raises:
        SystemExit: If a box is to be cleared that was never ticked.
    """
    route, record = hirdir.find(name)
    key = "group_hid" if route == "/device-groups" else "item_hid"
    for one in hirdir.registrations():
        if one[key] == record["hid"]:
            status = "pending" if ticked else "removed"
            hirdir.ask("PATCH", f"/registrations/{one['hid']}",
                       {"row_version": one["row_version"], "status": status})  # fmt: skip
            return
    if not ticked:
        raise SystemExit(f"inv: {name} has no registration")
    vakr = hirdir.ask("GET", "/external-systems")["items"][0]["hid"]
    hirdir.make("/registrations", system_hid=vakr, status="pending", **{key: record["hid"]})


def replace(hirdir: Hirdir, name: str, address: str) -> None:
    """Put other hardware in the place of a device.

    Args:
        hirdir: The API.
        name: The device. The new item gets its host name.
        address: The address of the new item.

    Returns:
        None

    Raises:
        SystemExit: If hirdir refuses it.
    """
    _, old = hirdir.find(name)
    new = {"hostname": name, "serial_number": "SIMNEW", "lifecycle_state": "Prod",
           "location_hid": old["location_hid"], "operator_hid": old["operator_hid"]}  # fmt: skip
    left = {"hostname": f"{name}-old", "lifecycle_state": "Pending-Removal"}
    done = hirdir.make(f"/items/{old['hid']}/replace", row_version=old["row_version"],
                       reason="rma", new_item=new, old_item=left)  # fmt: skip
    hirdir.make("/addresses", address=address, item_hid=done["new_item_hid"], is_primary=True)


def seen(hirdir: Hirdir) -> None:
    """Print what hirdir knows of each device from vakr.

    Args:
        hirdir: The API.

    Returns:
        None

    Raises:
        SystemExit: If hirdir refuses a request.
    """
    for one in hirdir.registrations():
        route = "/device-groups" if one["group_hid"] else "/items"
        record = hirdir.ask("GET", f"{route}/{one['group_hid'] or one['item_hid']}")
        print("\t".join(str(value) for value in (
            record.get("hostname") or record.get("name") or record["hid"],
            "stack" if one["group_hid"] else "single", one["status"], one["external_id"],
            record["observed_status"], record["observed_at"],
            one.get("own_admin_state"))))  # fmt: skip


def hardware(hirdir: Hirdir, name: str) -> None:
    """Print the hardware that hirdir holds as seen on a device (P-336).

    Args:
        hirdir: The API.
        name: The host name of an item, or the name of a stack.

    Returns:
        None

    Raises:
        SystemExit: If hirdir refuses a request, or nothing has the name.
    """
    route, record = hirdir.find(name)
    if route == "/items":
        print(record.get("observed_pid"), record.get("observed_serial_number"))
        return
    for one in sorted(record.get("observed_members") or [], key=lambda m: m["position"]):
        print(one["position"], one["serial_number"], one["pid"], one["role"])


def model(hirdir: Hirdir, pid: str) -> None:
    """Add a model to the catalog, of a vendor with enterprise number 9 (E.47).

    Args:
        hirdir: The API.
        pid: Its PID.

    Returns:
        None

    Raises:
        SystemExit: If hirdir refuses a record.
    """
    vendor = hirdir.make("/vendors", name="Cisco", enterprise_number=9)["hid"]
    hirdir.make("/catalog-entries", vendor_hid=vendor, pid=pid)


def key(hirdir: Hirdir, name: str) -> None:
    """Print the key of a device or a place in use.

    Args:
        hirdir: The API.
        name: Its name, as ``Hirdir.find`` takes it.

    Returns:
        None

    Raises:
        SystemExit: If hirdir refuses a request, or nothing has the name.
    """
    print(hirdir.find(name)[1]["hid"])


def interrupt() -> int:
    """Kill hirdir's background work in the middle of an apply, within a minute.

    Args:
        None

    Returns:
        int: 0, or 1 if no import was applied in that time.

    Raises:
        sqlite3.Error: If hirdir's database can't be read.
    """
    end = time.monotonic() + 60
    with closing(sqlite3.connect("file:/var/lib/hirdir/hirdir.db?mode=ro", uri=True,
                                 isolation_level=None)) as db:  # fmt: skip
        while time.monotonic() < end:
            if db.execute("SELECT 1 FROM import_jobs WHERE status = 'applying'").fetchone():
                subprocess.run(["systemctl", "kill", "--signal=KILL", "hirdir-worker"], check=True)  # noqa: S607
                return 0
            time.sleep(0.002)
    return 1


def main(argv: Sequence[str]) -> int:
    """Run one command.

    Args:
        argv: The command and its values, as the module says.

    Returns:
        int: 0, or 2 for a usage error.

    Raises:
        SystemExit: If hirdir refuses a request.
    """
    hirdir = Hirdir()
    match list(argv):
        case ["seed", prefix]:
            seed(hirdir, prefix)
        case ["tick" | "untick" as what, *names] if names:
            for name in names:
                tick(hirdir, name, what == "tick")
        case ["rename" | "watch" as what, name, value]:
            route, record = hirdir.find(name)
            field = "hostname" if what == "rename" else "watch"
            hirdir.ask("PATCH", f"{route}/{record['hid']}",
                       {"row_version": record["row_version"], field: value})  # fmt: skip
        case ["retire", name]:
            route, record = hirdir.find(name)
            hirdir.ask("POST", f"{route}/{record['hid']}/retire",
                       {"row_version": record["row_version"]})  # fmt: skip
        case ["replace", name, address]:
            replace(hirdir, name, address)
        case ["seen"]:
            seen(hirdir)
        case ["hardware" | "hid" | "model" as what, name]:
            {"hardware": hardware, "hid": key, "model": model}[what](hirdir, name)
        case ["interrupt"]:
            return interrupt()
        case _:
            print(__doc__, file=sys.stderr)
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
