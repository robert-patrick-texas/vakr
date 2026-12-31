"""``vakr device hardware DEVICE``: a device's hardware, beside what hirdir declares (ADR-038).

Prints the same facts as ``GET /api/v1/devices/{uuid}/hardware``: the form,
the maker and where its name comes from (E.76), the PID and serial number as the
device reports them, each beside hirdir's, the software version, each difference,
the system group, a stack's members and ports, and the chassis and stack
entries. The device page's Hardware part
shows them too, except the system group, which its Summary has (E.55 #18).
A missing value prints as "—" with its reason (DISC-008). ``--history``
prints the changes instead, newest first, in the master time zone (E.46 #64).
``--json`` prints the API's JSON. ``DEVICE`` is a name, a UUID, or a key in
hirdir.

Exit status: 0 success; 1 no such device; 4 the metadata database is unavailable.

Dependencies:
    vakr.query.hardware, hardware_history, hardware_ports: The reads, the reasons
        in words and the ports' names.
    vakr.cli.inventory_support, times: Storage, exit codes and the time zone.

Safety:
    Read-only. Text a device reports is untrusted: control characters print
    as "?", so it cannot move the terminal's cursor.

Example:
    $ vakr device hardware core1.example.net
    core1.example.net (hirdir)
    Form: stack (hirdir: stack)
"""

import argparse
import json
import sys
from collections.abc import Mapping
from datetime import tzinfo

from vakr.adapters.sqlite.metadata import sqlite_uow_factory
from vakr.cli.inventory_support import EXIT_INVALID, EXIT_OK, guarded, require_store
from vakr.cli.times import cli_zone
from vakr.domain.model_catalog import model_label
from vakr.domain.set_values import MissingReason
from vakr.inventory.source.render import plain
from vakr.query.hardware import read_hardware
from vakr.query.hardware_history import HardwareHistory, read_hardware_history
from vakr.query.hardware_ports import port_label
from vakr.query.hardware_views import HardwareView
from vakr.query.jsonable import to_jsonable
from vakr.query.labels import REASON_WORDS
from vakr.query.text import shown

DASH = "—"
_SYSTEM = (("Name", "name"), ("Description", "descr"), ("Object ID", "object_id"),
           ("Contact", "contact"), ("Location", "location"))  # fmt: skip


def _value(value: object, reasons: Mapping[str, MissingReason], key: str) -> str:
    """Return a value, or "—" and its reason in words.

    Args:
        value: The value, or ``None``.
        reasons: Why each missing value is missing.
        key: The field's name.

    Returns:
        str: Such as ``C9300-48P`` or ``— (left blank)``.

    Raises:
        None
    """
    if value is not None:
        return plain(str(getattr(value, "value", value)))
    reason = reasons.get(key)
    return f"{DASH} ({REASON_WORDS[reason]})" if reason else DASH


def _said(value: object) -> str:
    """Return a value that hirdir declares, or "—".

    Args:
        value: The value, or ``None``.

    Returns:
        str: The text.

    Raises:
        None
    """
    return DASH if value is None else plain(str(getattr(value, "value", value)))


def _identity_lines(view: HardwareView, by: str) -> list[str]:
    """Render what the device is: its maker, PID, serial number, model and software (E.76).

    Args:
        view: The hardware.
        by: Who declares the values beside it, such as ``hirdir``.

    Returns:
        list[str]: One line for each.

    Raises:
        None
    """
    i, d, made, m = view.identity, view.declared, view.maker, view.model
    note = f", {plain(made.note)}" if made.note else ""
    label = model_label(m.model_name, m.pid)
    model = plain(label) if label else _value(None, m.reasons, "pid")
    return [
        f"Vendor: {_value(made.name, made.reasons, 'name')} ({by}: {_said(d.vendor)}){note}",
        f"PID: {_value(i.pid, i.reasons, 'pid')} ({by}: {_said(d.pid)})",
        f"Serial: {_value(i.serial_number, i.reasons, 'serial_number')} "
        f"({by}: {_said(d.serial_number)})",
        f"Model: {model} ({by}: {_said(model_label(d.model_name, d.pid))})",
        f"Software: {_value(i.software, i.reasons, 'software')}",
    ]


def hardware_lines(view: HardwareView) -> list[str]:
    """Render the view as text.

    Args:
        view: The hardware.

    Returns:
        list[str]: The lines.

    Raises:
        None
    """
    by = view.source or "declared"
    lines = [f"{plain(view.name)} ({view.source or 'no inventory source'})",
             f"Form: {_value(view.observed_form, view.reasons, 'observed_form')} "
             f"({by}: {_said(view.form)})", *_identity_lines(view, by)]  # fmt: skip
    lines.append("Differences:" if view.differences else "Differences: none")
    for f in view.differences:
        where = f"member {f.member} " if f.member is not None else ""
        lines.append(f"  {where}{f.field}: {by} {plain(f.declared)}, device {plain(f.observed)}")
    lines += ["System:"] + [f"  {label}: {_value(getattr(view.system, key), view.system.reasons,
                                                      key)}" for label, key in _SYSTEM]  # fmt: skip
    if view.members:
        lines.append("Members: switch, role, state, model, serial, active")
    for m in view.members:
        cells = [_value(getattr(m, k), m.reasons, k) for k in ("role", "state", "model",
                                                               "serial_number")]  # fmt: skip
        lines.append(f"  {m.switch_number}: {', '.join(cells)}, {'yes' if m.active else 'no'}")
    if view.stack_ports:
        lines.append("Stack ports: switch, port, state")
    for p in view.stack_ports:
        where = _value(p.member, p.reasons, "member")
        lines.append(f"  {where}: {plain(port_label(p))}, {_value(p.state, p.reasons, 'state')}")
    lines.append(
        "Entries:" if view.entries else f"Entries: {_value(None, view.reasons, 'entries')}"
    )
    for e in view.entries:
        cells = [_value(getattr(e, k), e.reasons, k) for k in ("name", "model_name",
                                                               "serial_number")]  # fmt: skip
        lines.append(f"  {e.index} {e.entity_class}: {', '.join(cells)}")
    return lines


def add_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the device argument.

    Args:
        parser: The ``hardware`` subcommand.

    Returns:
        None

    Raises:
        None
    """
    parser.add_argument("device", metavar="DEVICE", help="device name, UUID, or key in hirdir")
    parser.add_argument("--history", action="store_true",
                        help="print the changes of the hardware, newest first")  # fmt: skip


def history_lines(history: HardwareHistory, zone: tzinfo) -> list[str]:
    """Render the changes as text, newest first.

    Args:
        history: The changes.
        zone: The master time zone.

    Returns:
        list[str]: The lines; device text with control characters as "?".

    Raises:
        None
    """
    lines = [f"{plain(history.name)}: changes, newest first"]
    for c in history.changes:
        before, after = _changed(c.old_value), _changed(c.new_value)
        lines.append(f"  {shown(c.changed_at, zone)}  {c.set_name} {c.object_name}."
                     f"{plain(c.row_index)}: {before} -> {after} ({c.source})")  # fmt: skip
    return lines if history.changes else [*lines, "  none"]


def _changed(value: str | None) -> str:
    """Return one side of a change: "—" for none, and a blank answer in words.

    Args:
        value: The stored value; ``None`` before it appeared or after it went.

    Returns:
        str: The value with control characters as "?", "—", or "— (left blank)".

    Raises:
        None
    """
    if value is None:
        return DASH
    return plain(value) if value else f"{DASH} ({REASON_WORDS[MissingReason.BLANK]})"


@guarded
def run_hardware(args: argparse.Namespace) -> int:
    """Print a device's hardware.

    Args:
        args: ``device``, ``history`` and ``json``.

    Returns:
        int: Exit status.

    Raises:
        None
    """
    store = require_store()
    read = read_hardware_history if args.history else read_hardware
    try:
        view = read(sqlite_uow_factory(store), args.device)
    finally:
        store.close()
    if view is None:
        print(f"vakr: no device named {plain(args.device)!r}", file=sys.stderr)
        return EXIT_INVALID
    if args.json:
        print(json.dumps(to_jsonable(view), indent=2, sort_keys=True))
    elif isinstance(view, HardwareHistory):
        print("\n".join(history_lines(view, cli_zone())))
    else:
        print("\n".join(hardware_lines(view)))
    return EXIT_OK
