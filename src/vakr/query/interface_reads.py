"""The rows that one list request has read, so that it reads no interface twice (12.5, E.59 #7).

An order that looks at current values reads many interfaces before it knows
which ones the page shows. Those rows are kept, and the page reads only what
is still missing. What the reads say of the telemetry is kept too: a list that
is empty because nothing could be read must say so, and not look as if every
port were well (UI-014, invariant 2).

Dependencies:
    vakr.query.catalog_index, catalog_views, views: The inventory, the rows, readings.

Safety:
    Bounded by the interfaces in scope (E.29). Lives for one request.

Example:
    >>> RowsRead(None, lambda index, interfaces: ([], Reading("ok", "ok"))).telemetry().value
    'ok'
"""

from collections.abc import Callable, Sequence

from vakr.domain.ids import InterfaceId
from vakr.domain.interfaces import Interface
from vakr.query.catalog_index import CatalogIndex
from vakr.query.catalog_views import InterfaceListRow
from vakr.query.views import Reading

type RowReader = Callable[
    [CatalogIndex, Sequence[Interface]], tuple[list[InterfaceListRow], Reading]
]


class RowsRead:
    """The rows that one request has read, so that it reads none of them twice."""

    def __init__(self, index: CatalogIndex, read: RowReader) -> None:
        """Start with no row.

        Args:
            index: The inventory.
            read: Builds rows with current values.

        Returns:
            None

        Raises:
            None
        """
        self._index, self._read = index, read
        self._found: dict[InterfaceId, InterfaceListRow] = {}
        self._telemetry: Reading | None = None

    def of(self, interfaces: Sequence[Interface]) -> list[InterfaceListRow]:
        """Return rows, and read those that are still missing.

        Args:
            interfaces: The interfaces, in output order.

        Returns:
            list[InterfaceListRow]: Their rows, in the same order.

        Raises:
            None
        """
        missing = [i for i in interfaces if i.id not in self._found]
        if missing:
            rows, telemetry = self._read(self._index, missing)
            self._found |= {r.ref.interface_id: r for r in rows}
            # Trouble that one read met stays: a later read that needed nothing is no cure.
            if self._telemetry is None or self._telemetry.value == "ok":
                self._telemetry = telemetry
        return [self._found[i.id] for i in interfaces]

    def telemetry(self) -> Reading:
        """Say whether current values could be read.

        Args:
            None

        Returns:
            Reading: What the reads said; with no read so far, what an empty one says.

        Raises:
            None
        """
        return self._telemetry or self._read(self._index, ())[1]
