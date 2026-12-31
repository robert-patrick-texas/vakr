"""A device's hardware, observed and declared, for the API, the lists and the CLI (ADR-038).

One place builds what the read side shows of the hardware: ``read_hardware``
answers ``GET /api/v1/devices/{uuid}/hardware`` and ``vakr device
hardware``; ``hardware_rows`` adds the device list's columns (E.46 #44 to
#53, E.49). The rules that derive the hardware from the stored values are
``vakr.domain.observed_identity``'s; ``hardware_ports`` names a stack's ports
(E.46 #65).

A missing value is ``null`` with its reason (DISC-008). A difference between
what hirdir declares and what the device reports is listed only where both
sides hold a value, compared without case. The form is compared where hirdir
records a single device or a stack (E.46 #50). The model and the vendor are
compared with what vakr recognizes from the catalog (``hardware_model``, E.47).
The maker's name follows one rule for every place (``vakr.domain.maker``, E.76).

Dependencies:
    vakr.domain: The derivation, the declared hardware and the reasons.
    vakr.ports.metadata: The store of object-set values.
    vakr.query.detail, hardware_model, hardware_ports, hardware_views: The device
        lookup, the recognized model, the stack ports and the shapes.

Safety:
    Read-only and blocking: async callers use a worker thread. Each read is
    bounded: one device, or one page of at most 500 rows (E.19, E.46).

Example:
    >>> read_hardware(metadata, "core1.example.net")  # doctest: +SKIP
"""

from collections.abc import Mapping

from vakr.domain.enums import DeviceForm
from vakr.domain.hardware import DeclaredHardware, StackRole
from vakr.domain.inventory import Device
from vakr.domain.model_catalog import ModelCatalog, ModelIndex, Recognized, fold
from vakr.domain.object_sets import ENTITY_SET
from vakr.domain.observed import ObservedHardware, value_reason
from vakr.domain.observed_identity import HARDWARE_SETS, DeviceHardware, device_hardware
from vakr.domain.set_values import MissingReason, StoredSet
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.query.detail import find_device
from vakr.query.hardware_identity_views import IdentityOut
from vakr.query.hardware_model import model_differences, seen_maker, seen_model
from vakr.query.hardware_ports import interface_names, stack_port_rows
from vakr.query.hardware_views import (
    DeclaredMemberOut,
    DeclaredOut,
    EntryOut,
    HardwareDifference,
    HardwareView,
    MemberOut,
    SetReadOut,
    SystemOut,
)

_ENTRY_OBJECTS = (("descr", "descr"), ("name", "name"), ("model_name", "model_name"),
                  ("serial_number", "serial_num"), ("software_rev", "software_rev"),
                  ("hardware_rev", "hardware_rev"), ("mfg_name", "mfg_name"),
                  ("vendor_type", "vendor_type"))  # fmt: skip
"""Each text field of an entry with its object in the ``entity-physical`` set."""


def _entries(found: ObservedHardware, stored: StoredSet | None) -> tuple[EntryOut, ...]:
    """Return the entries, each with the reasons for its missing text.

    Args:
        found: The chassis and stack entries.
        stored: The ``entity-physical`` set, for the raw answers.

    Returns:
        tuple[EntryOut, ...]: The entries, by index.

    Raises:
        None
    """
    raw = {(v.row_index, v.object_name): v.value for v in (stored.values if stored else ())}
    out = []
    for e in found.entries:
        reasons = {key: value_reason(stored, name, raw.get((str(e.index), name)))
                   for key, name in _ENTRY_OBJECTS if getattr(e, key) is None}  # fmt: skip
        out.append(EntryOut(e.index, e.entity_class.name.lower(), e.descr, e.name, e.model_name,
                            e.serial_number, e.software_rev, e.hardware_rev, e.mfg_name,
                            e.contained_in, e.position, e.vendor_type, reasons))  # fmt: skip
    return tuple(out)


def _members(seen: DeviceHardware) -> tuple[MemberOut, ...]:
    """Return a stack's members with the reasons for their missing values.

    A member's chassis values are ``blank`` when its chassis row is there,
    and ``not_found`` when it is not, such as a provisioned switch that is gone.

    Args:
        seen: The derived hardware.

    Returns:
        tuple[MemberOut, ...]: The members, by switch number.

    Raises:
        None
    """
    rows = {e.index for e in seen.hardware.entries}
    out = []
    for m in seen.members:
        gone = MissingReason.BLANK if m.entity_index in rows else MissingReason.NOT_FOUND
        values = {"model": m.model, "serial_number": m.serial_number, "vendor": m.vendor,
                  "role": m.role, "state": m.state, "mac": m.mac}  # fmt: skip
        reasons = {k: gone if k in ("model", "serial_number", "vendor") else MissingReason.NOT_FOUND
                   for k, v in values.items() if v is None}  # fmt: skip
        out.append(MemberOut(m.switch_number, m.entity_index, m.role, m.state, m.active, m.model,
                             m.serial_number, m.vendor, m.mac, reasons))  # fmt: skip
    return tuple(out)


def _declared(said: DeclaredHardware) -> DeclaredOut:
    """Copy hirdir's declared hardware into its shape.

    Args:
        said: What hirdir declares.

    Returns:
        DeclaredOut: The shape.

    Raises:
        None
    """
    members = tuple(DeclaredMemberOut(m.hid, m.position, m.role, m.serial_number, m.pid, m.name)
                    for m in said.members)  # fmt: skip
    return DeclaredOut(said.vendor, said.pid, said.model_name, said.catalog_entry_hid, said.kind,
                       said.type, said.function, said.serial_number, said.expected_members,
                       members)  # fmt: skip


def differences(
    said: DeclaredHardware, seen: DeviceHardware, form: DeviceForm | None, model: Recognized
) -> tuple[HardwareDifference, ...]:
    """List what hirdir declares and the device reports otherwise (E.46, E.47 #4).

    Compared without case: the form, where hirdir records ``single`` or
    ``stack`` (clusters come later); the vendor and the model that vakr
    recognizes from the catalog (``model_differences``); the PID and serial
    number of the device; the count of a stack's members (a ``not_member``
    switch is not counted); and the PID and serial number of each member that
    hirdir records at a position. A missing value on either side is no difference,
    and nor are two spellings of the recognized model's PID, such as an alias.

    Args:
        said: What hirdir declares.
        seen: What the device reports.
        form: The form that hirdir records.
        model: The vendor and the model that vakr recognizes.

    Returns:
        tuple[HardwareDifference, ...]: The differences, the device's first.

    Raises:
        None
    """
    declared_form = form.value if form in (DeviceForm.SINGLE, DeviceForm.STACK) else None
    observed_form = seen.form.value if seen.form is not None else None
    pairs = [("form", None, declared_form, observed_form),
             ("pid", None, said.pid, seen.identity.pid),
             ("serial_number", None, said.serial_number, seen.identity.serial_number)]  # fmt: skip
    if said.expected_members is not None and seen.members:
        present = [m for m in seen.members if m.role is not StackRole.NOT_MEMBER]
        pairs.append(("members", None, str(said.expected_members), str(len(present))))
    e = model.entry
    alike = {fold(p) for p in (e.pid, *e.pid_aliases)} if e else set()
    numbered = {m.switch_number: m for m in seen.members}
    for m in said.members:
        if m.position is not None and (found := numbered.get(m.position)) is not None:
            serial = found.serial_number
            pairs += [("pid", m.position, m.pid, found.model),
                      ("serial_number", m.position, m.serial_number, serial)]  # fmt: skip
    return (*model_differences(said, seen, model),
            *(HardwareDifference(field, member, declared, observed)
              for field, member, declared, observed in pairs
              if declared is not None and observed is not None
              and fold(declared) != fold(observed)
              and not (field == "pid" and {fold(declared), fold(observed)} <= alike)))  # fmt: skip


def hardware_view(device: Device, stored: Mapping[str, StoredSet], seen: DeviceHardware,
                  names: Mapping[int, str], catalog: ModelCatalog) -> HardwareView:  # fmt: skip
    """Build a device's hardware view from its stored sets.

    Args:
        device: The device, with hirdir's declared hardware.
        stored: Its stored sets by name; a set never read is absent.
        seen: What the stored sets show (``device_hardware``).
        names: Interface names by ``ifIndex``, for the stack ports.
        catalog: vakr's copy of the model catalog (E.47).

    Returns:
        HardwareView: Observed and declared, with the differences.

    Raises:
        None
    """
    s, i = seen.system, seen.identity
    system = SystemOut(s.descr, s.object_id, s.name, s.contact, s.location, dict(s.reasons))
    identity = IdentityOut(i.vendor, i.pid, i.serial_number, i.enterprise_number,
                           i.chassis_number, i.software, dict(i.reasons))  # fmt: skip
    reads = tuple(SetReadOut(n, stored[n].read.read_at, stored[n].read.outcome)
                  for n in HARDWARE_SETS if n in stored)  # fmt: skip
    gone = seen.hardware.reason
    reasons = {} if gone is None else {"entries": gone, "observed_form": gone}
    source = device.managed_by.label if device.managed_by.is_source else None
    said, form = device.from_source.hardware, device.from_source.form
    index = ModelIndex(catalog)
    found, model = seen_model(index, seen)
    return HardwareView(device.id, device.name, source, form, seen.form,
                        system, _entries(seen.hardware, stored.get(ENTITY_SET)), _members(seen),
                        stack_port_rows(seen, names), identity, seen_maker(index, seen), model,
                        _declared(said), differences(said, seen, form, found), reads,
                        reasons)  # fmt: skip


def read_hardware(metadata: MetadataUnitOfWorkFactory, key: str) -> HardwareView | None:
    """Read one device's hardware view.

    Args:
        metadata: Opens a metadata unit of work; only reads are made.
        key: The device's exact name, UUID, or key in hirdir.

    Returns:
        HardwareView | None: The view; ``None`` when no device matches.

    Raises:
        StorageError: If the metadata store cannot be read.
    """
    with metadata() as uow:
        device = find_device(uow, key)
        if device is None:
            return None
        stored = uow.inventory_values.sets([device.id], HARDWARE_SETS).get(device.id, {})
        seen = device_hardware(stored)
        names = interface_names(uow, device.id, {i for i, _ in seen.stack_ports})
        catalog = uow.model_catalog.load()
    return hardware_view(device, stored, seen, names, catalog)
