"""The model that vakr recognizes from the catalog, beside hirdir's (ADR-038 phase 1b, E.47).

``recognized_model`` gives the device page, the API and the CLI the model that
vakr recognizes, and ``model_differences`` what differs from hirdir's record:
the catalog entry, compared by key, and the vendor, compared with the catalog
vendor's name and its other names. A missing value on either side is no
difference (invariant 1). ``seen_maker`` gives them the maker (E.76).

Dependencies:
    vakr.domain: The catalog, the recognition and the reasons.
    vakr.query.hardware_views, hardware_identity_views, labels: The shapes and the note.

Safety:
    Pure.

Example:
    >>> from vakr.domain.model_catalog import ModelCatalog, ModelIndex
    >>> recognized_model(ModelIndex(ModelCatalog()).recognize(None, None), True).reasons["pid"]
    <MissingReason.NOT_FOUND: 'not_found'>
"""

from vakr.domain.hardware import DeclaredHardware
from vakr.domain.maker import maker
from vakr.domain.model_catalog import ModelIndex, Recognized, fold, model_label, recognized
from vakr.domain.observed_identity import DeviceHardware
from vakr.domain.set_values import MissingReason
from vakr.query.hardware_identity_views import MakerOut, ModelOut
from vakr.query.hardware_views import HardwareDifference
from vakr.query.labels import maker_note


def recognized_model(found: Recognized, seen: bool, why: MissingReason | None = None) -> ModelOut:
    """Return the recognized model in its shape, with a reason for each missing field.

    Args:
        found: What the catalog gave.
        seen: Whether the device gave a PID or a ``sysObjectID`` to look up.
        why: Why it gave neither, such as ``not_read``.

    Returns:
        ModelOut: The model.

    Raises:
        None
    """
    e, v = found.entry, found.vendor
    hid, vendor = (e.hid if e else None), (v.name if v else None)
    pid, name = (e.pid, e.model_name) if e else (None, None)
    values = {"catalog_entry_hid": hid, "vendor": vendor, "pid": pid, "model_name": name,
              "matched_by": found.matched_by}  # fmt: skip
    gone = MissingReason.NOT_FOUND if seen else (why or MissingReason.NOT_FOUND)
    reasons = {key: gone for key, value in values.items() if value is None}
    return ModelOut(hid, vendor, pid, name, found.matched_by, reasons)


def seen_model(index: ModelIndex, seen: DeviceHardware) -> tuple[Recognized, ModelOut]:
    """Recognize a device's model from what it reports, with its shape (E.47 #3).

    Args:
        index: The catalog, indexed.
        seen: What the device's stored sets show.

    Returns:
        tuple[Recognized, ModelOut]: What the catalog gave, and the model in its shape.

    Raises:
        None
    """
    found, i = recognized(index, seen), seen.identity
    looked = i.pid is not None or seen.system.object_id is not None
    return found, recognized_model(found, looked, i.reasons.get("pid"))


def seen_maker(index: ModelIndex | None, seen: DeviceHardware) -> MakerOut:
    """Name a device's maker, in its shape (E.76).

    Args:
        index: The catalog, indexed.
        seen: What the device's stored sets show.

    Returns:
        MakerOut: The name, where it comes from, and the note for people.

    Raises:
        None
    """
    m = maker(seen, index)
    return MakerOut(m.name, m.source, m.confirmed, maker_note(m, seen.identity),
                    {} if m.reason is None else {"name": m.reason})  # fmt: skip


def model_differences(
    said: DeclaredHardware, seen: DeviceHardware, found: Recognized
) -> list[HardwareDifference]:
    """List where hirdir's model or vendor is not the one that vakr recognizes (E.47 #4).

    With two enterprise numbers that disagree vakr names no maker, so the vendor is
    not compared. Nor is a vendor with another number than the device's: the PID alone
    would be a guess, as in ``maker`` (E.76).

    Args:
        said: What hirdir declares.
        seen: What the device reports.
        found: What vakr recognizes.

    Returns:
        list[HardwareDifference]: The vendor's, then the model's; empty when they agree.

    Raises:
        None
    """
    out = []
    i, v, named = seen.identity, found.vendor, said.vendor
    other = v is not None and i.number is not None and v.enterprise_number not in (None, i.number)
    if i.two_makers or other:
        v = None
    if v is not None and named is not None and fold(named) not in map(fold, (v.name, *v.aliases)):
        out.append(HardwareDifference("vendor", None, named, v.name))
    e, hid = found.entry, said.catalog_entry_hid
    if e is not None and hid is not None and e.hid != hid:
        declared = model_label(said.model_name, said.pid) or str(hid)
        out.append(
            HardwareDifference("model", None, declared, model_label(e.model_name, e.pid) or e.pid)
        )
    return out
