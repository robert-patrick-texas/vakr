"""Build a device's hardware facts from hirdir's declared fields and what it reports (ADR-038).

One place for the rule: hirdir's declared vendor, PID, catalog entry, kind,
type, function and form; the device's ``sysObjectID`` and its enterprise
number from the system group; the observed form from ENTITY-MIB; and the
model that vakr recognizes from what the device reports, by E.47 #3's rule
(``observed_catalog_entry_hid``, E.49 #3). Each field has one meaning: a
declared one stays ``None`` without hirdir, the recognized one is never filled
from hirdir's, and a set for a device that hirdir does not describe matches on
``enterprise_number``, ``sys_object_id``, ``observed_form`` or
``observed_catalog_entry_hid`` (E.46 #14).

Dependencies:
    collections.abc: The stored sets.
    vakr.domain: The device's source fields, the derivations and the recognition.
    vakr.policy.facts_parts: ``HardwareFacts``.

Safety:
    Pure.

Example:
    >>> hardware_facts(FromSource(), {}).observed_form is None
    True
"""

from collections.abc import Mapping

from vakr.domain.model_catalog import ModelIndex, recognized
from vakr.domain.observed_identity import device_hardware
from vakr.domain.set_values import StoredSet
from vakr.domain.source import FromSource
from vakr.policy.facts_parts import HardwareFacts


def hardware_facts(said: FromSource, sets: Mapping[str, StoredSet],
                   models: ModelIndex | None = None) -> HardwareFacts:  # fmt: skip
    """Return the facts an object set or a policy rule matches a device's hardware on.

    Args:
        said: What the device's source says of it (``Device.from_source``).
        sets: The device's stored sets by name (``InventoryValueRepository.sets``).
        models: The catalog, indexed; ``None`` recognizes no model.

    Returns:
        HardwareFacts: The facts; ``None`` where nothing is known.

    Raises:
        None
    """
    seen = device_hardware(sets)
    declared = said.hardware
    entry = declared.catalog_entry_hid
    model = None if models is None else recognized(models, seen).entry
    return HardwareFacts(
        vendor=declared.vendor,
        enterprise_number=seen.identity.enterprise_number,
        pid=declared.pid,
        catalog_entry_hid=None if entry is None else str(entry),
        kind=declared.kind,
        type=declared.type,
        function=declared.function,
        form=said.form,
        observed_form=seen.form,
        sys_object_id=seen.system.object_id,
        observed_catalog_entry_hid=None if model is None else str(model.hid),
    )
