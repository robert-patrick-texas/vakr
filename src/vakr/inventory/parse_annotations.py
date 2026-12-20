"""Parse one ``[[interface_annotations]]`` table into a checked entry (META-007, META-011).

Interest and its alias ``high_priority``, the circuit fields, the capacity
override, and the kiosk flags. CSV import rows go through the same parser
(E.38). An entry that ignores an interface and gives it a circuit is refused
(E.45 #19).

Dependencies:
    vakr.inventory.parse_fields: Field readers.

Safety:
    Pure: no I/O.

Example:
    >>> issues, at = [], "interface_annotations[0]"
    >>> row = {"device": "r1", "ifname": "Gi1", "high_priority": True}
    >>> parse_annotation(row, at, issues).interest.value
    'primary'
"""

from collections.abc import Collection

from vakr.domain.circuits import (
    MAX_CIRCUIT_TYPE,
    MAX_ENTERPRISE_CIRCUIT_ID,
    RATE_FIELDS,
    lone_rate,
)
from vakr.domain.enums import InterestClass
from vakr.domain.interest import MAX_DISPLAY_RANK, MIN_DISPLAY_RANK
from vakr.domain.interfaces import IGNORE_REFUSED
from vakr.inventory import parse_fields as fields
from vakr.inventory.errors import Issue
from vakr.inventory.model import AnnotationEntry
from vakr.policy.reader import TableReader

ANNOTATION_KEYS = frozenset({
    "device", "ifname", "tags", "interest", "high_priority", "wan_circuit", "not_wan_circuit",
    "sticky", "carrier",
    "carrier_circuit_id", "enterprise_circuit_id", "circuit_type", *RATE_FIELDS,
    "capacity_override_bps", "public_dashboard_eligible", "display_rank", "comment", "uuid",
})  # fmt: skip


def _interest(r: TableReader) -> InterestClass | None:
    """Read ``interest`` and ``high_priority`` (META-011), which must agree (E.42 #7).

    Args:
        r: The table reader.

    Returns:
        InterestClass | None: The mark, or ``None`` for not marked, which is also what
        ``high_priority = false`` alone means: a file states the result, not a change.

    Raises:
        None
    """
    interest, high = fields.enum_value(r, "interest", InterestClass), r.boolean("high_priority")
    if interest is None:
        return InterestClass.HIGH if high else None
    if high is not None and high is not (interest is InterestClass.HIGH):
        r.problem("high_priority", f"contradicts interest = {interest.value!r}")
    return interest


def _rates(r: TableReader, judge: bool) -> tuple[int | None, ...]:
    """Read the port speed and the two rates; one rate alone needs the port speed (E.41 #12).

    A blank rate takes the port speed, so without one the blank direction would have no
    capacity. A rate that is wrong is not judged.

    Args:
        r: The table reader.
        judge: Whether to judge one rate alone here. An import or an edit keeps the stored
            rates it leaves out, so its caller judges them (``import_interfaces``, ``edited``).

    Returns:
        tuple[int | None, ...]: The port speed, download and upload rates, in bit/s.

    Raises:
        None
    """
    before = len(r.issues)
    rates = tuple(r.mbps(key) for key in RATE_FIELDS)
    if judge and len(r.issues) == before and (lone := lone_rate(*rates)):
        r.problem(*lone)
    return rates


def parse_annotation(
    table: object, at: str, issues: list[Issue], *, keys: Collection[str] | None = None,
    partial: bool = False,
) -> AnnotationEntry | None:  # fmt: skip
    """Parse one ``[[interface_annotations]]`` table.

    Args:
        table: The table as loaded.
        at: Its location.
        issues: Problems are appended here.
        keys: Keys present, when the table omits empty values (a CSV row).
        partial: The table changes only what it gives (an import or an edit).

    Returns:
        AnnotationEntry | None: The entry, or ``None`` when it has problems.

    Raises:
        None
    """
    before, r = len(issues), TableReader(table, at, issues, ANNOTATION_KEYS)
    device, ifname = (
        fields.name(r, "device", required=True, refers=True),
        fields.name(r, "ifname", required=True, refers=True),
    )
    port, down, up = _rates(r, not partial)
    entry = AnnotationEntry(
        at, device or "", ifname or "", tags=fields.labels(r, "tags"), interest=_interest(r),
        wan_circuit=bool(r.boolean("wan_circuit")), sticky=bool(r.boolean("sticky")),
        not_wan_circuit=bool(r.boolean("not_wan_circuit")),
        carrier=fields.name(r, "carrier"),
        carrier_circuit_id=fields.name(r, "carrier_circuit_id"),
        enterprise_circuit_id=fields.name(r, "enterprise_circuit_id",
                                          limit=MAX_ENTERPRISE_CIRCUIT_ID),
        circuit_type=fields.name(r, "circuit_type", limit=MAX_CIRCUIT_TYPE),
        port_bps=port, down_bps=down, up_bps=up,
        capacity_override_bps=r.integer("capacity_override_bps", 1),
        public_dashboard=bool(r.boolean("public_dashboard_eligible")),
        display_rank=r.integer("display_rank", MIN_DISPLAY_RANK, MAX_DISPLAY_RANK),
        comment=fields.comment(r),
        uuid=fields.uuid_value(r, "uuid"), given=fields.given_fields(table, keys, ANNOTATION_KEYS),
    )  # fmt: skip
    if entry.interest is InterestClass.IGNORED and _carries_circuit(entry):
        r.problem("interest", IGNORE_REFUSED)
    return None if len(issues) > before else entry


def _carries_circuit(entry: AnnotationEntry) -> bool:
    """Tell whether an entry marks a WAN circuit or gives a circuit's fields (E.45 #19).

    Args:
        entry: The parsed entry.

    Returns:
        bool: ``True`` when it does, so it can't be ignored.

    Raises:
        None
    """
    texts = (entry.carrier, entry.carrier_circuit_id, entry.enterprise_circuit_id,
             entry.circuit_type, entry.port_bps, entry.down_bps, entry.up_bps)  # fmt: skip
    return entry.wan_circuit or any(t is not None for t in texts)
