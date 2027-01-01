"""Write an export as CSV: the devices, or the annotations (META-010, E.38).

The cells hold the same values as the TOML of ``export_render``, with every
state written out, so ``vakr inventory import`` reads the file back to "no
changes".

Dependencies:
    vakr.inventory.export_render: The values of each record.
    vakr.inventory.csv_codec, csv_columns: Rows and columns.

Safety:
    Pure. Names credentials, never secrets; ``write_rows`` guards formulas.

Example:
    >>> _cell(("wan", "isp")), _cell(None), _cell(True)
    ('wan;isp', '', 'true')
"""

from vakr.inventory.collectors import ON
from vakr.inventory.csv_codec import write_rows
from vakr.inventory.csv_columns import ANNOTATION_COLUMNS, DEVICE_COLUMNS, DEVICES
from vakr.inventory.export_data import ExportSet
from vakr.inventory.export_render import annotation_pairs, device_pairs, said_state


def _cell(value: object) -> str:
    """Render one CSV cell: empty for none, ``true``/``false``, ``;``-joined lists.

    Args:
        value: The value.

    Returns:
        str: The cell text, before the formula guard.

    Raises:
        None
    """
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return ";".join(value) if isinstance(value, tuple) else str(value)


def export_csv(found: ExportSet, kind: str) -> str:
    """Write the devices or the annotations of an export as CSV.

    Args:
        found: What to export.
        kind: ``devices`` or ``annotations``.

    Returns:
        str: The CSV text: header, then one row per record.

    Raises:
        None
    """
    if kind == DEVICES:
        # Its column comes only with a collector that does not start On (MPOS-013).
        some = any(d.collectors_on for d in found.devices)
        header = [c for c in DEVICE_COLUMNS if some or c != ON]
        records = [dict(device_pairs(d)) | {"managed_by": str(d.managed_by),
                                             "admin_state": said_state(d).value}
                   | found.observed.get(d.device.id, {}) for d in found.devices]  # fmt: skip
    else:
        header = [c for c in ANNOTATION_COLUMNS if c != "high_priority"]
        records = [dict(annotation_pairs(i)) | {
            "managed_by": str(i.interface.managed_by), "alias": i.interface.if_alias,
        } for i in found.interfaces]  # fmt: skip
    return write_rows(header, [[_cell(r.get(c)) for c in header] for r in records])
