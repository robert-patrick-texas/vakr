"""A network of two collectors in which some devices are read by West alone (MPOS-009, E.87).

``two_sites`` has 40 devices with a WAN port each, on the node East. ``Counted`` counts what an
answer asks of the store, so that a test can say what a choice costs.

Dependencies:
    tests.unit.query.history_testkit, query_testkit: The fleet, the samples, and the services.

Example:
    >>> fleet, ports = two_sites(few=0, many=2)
    >>> sorted(ports)
    ['sw0', 'sw1']
"""

from collections import Counter
from collections.abc import Callable
from datetime import timedelta
from typing import Any

from tests.contract import contract_samples as samples
from tests.unit.query.history_testkit import ETHERNET
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.domain.collector_choice import CollectorChoice, CollectorMode
from vakr.domain.enums import IfAdminStatus, IfOperStatus
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.domain.inventory import Device
from vakr.query import QuerySettings

EAST = QuerySettings(timezone="UTC", local_collector="east")
"""The settings of the node East."""
LONG_AGO = NOW - timedelta(days=60)
WAN = InterfaceAnnotation(is_wan_circuit=True)
UP: dict[str, Any] = {"admin_status": IfAdminStatus.UP, "oper_status": IfOperStatus.UP}


def choices(
    fleet: Fleet, since: Any = LONG_AGO, **modes: CollectorMode
) -> tuple[CollectorChoice, ...]:
    """Return a device's choices, all made at one time.

    Args:
        fleet: The fleet.
        since: When they were made.
        **modes: The mode of each position.

    Returns:
        tuple[CollectorChoice, ...]: The choices.

    Raises:
        None
    """
    return tuple(CollectorChoice(fleet.collectors[p].id, m, since) for p, m in modes.items())


def seen(fleet: Fleet, port: Interface, position: str, bps: float, minutes: range) -> None:
    """Write a poll and a sample for each minute, as one collector does.

    Args:
        fleet: The fleet.
        port: The port; 1 Gbit/s.
        position: The collector.
        bps: The rate in both directions.
        minutes: Minutes before ``NOW``.

    Returns:
        None

    Raises:
        None
    """
    collector, device = fleet.collectors[position].id, port.device_id
    rows: list[Any] = []
    for m in minutes:
        at = NOW - timedelta(minutes=m)
        rows += [
            samples.poll(device, collector, at),
            samples.sample(device, port.id, collector, at, in_bps=bps, out_bps=bps,
                           in_error_delta=1, out_error_delta=0, **UP),
        ]  # fmt: skip
    fleet.write(*rows)


def two_sites(few: int = 2, many: int = 40) -> tuple[Fleet, dict[str, Interface]]:
    """Build the network; the first devices are Off at East, and West alone reads them.

    Args:
        few: How many devices West alone reads.
        many: How many devices there are.

    Returns:
        tuple[Fleet, dict[str, Interface]]: The fleet, and the one port of each device by its name.
        East reads 100 Mbit/s and one more for each device, and West 500 Mbit/s likewise.

    Raises:
        None
    """
    fleet = Fleet(("east", "west"))
    ports = {}
    for n in range(many):
        alone = n < few
        choice = choices(fleet, east=CollectorMode.OFF) if alone else ()
        device: Device = fleet.device(f"sw{n}", collector_choices=choice)
        port = fleet.interface(device, "Gi1/0/1", if_type=ETHERNET, if_high_speed=1000,
                               annotation=WAN)  # fmt: skip
        ports[device.name] = port
        if not alone:
            seen(fleet, port, "east", 100e6 + n * 1e6, range(15, 0, -1))
        seen(fleet, port, "west", 500e6 + n * 1e6, range(15, 0, -1))
    for position in ("east", "west"):
        fleet.health(position=position)
    return fleet, ports


class Counted:
    """A store that counts the questions that it is asked."""

    def __init__(self, opened: Callable[[], Any]) -> None:
        """Bind the store.

        Args:
            opened: Opens a telemetry view.

        Returns:
            None

        Raises:
            None
        """
        self._opened = opened
        self.asked: Counter[str] = Counter()

    def __call__(self) -> Any:
        """Open a view that counts.

        Args:
            None

        Returns:
            Any: The view.

        Raises:
            None
        """
        return _Port(self._opened(), self.asked, "")


class _Port:
    """One port of a store, or the store itself."""

    def __init__(self, real: Any, asked: Counter[str], name: str) -> None:
        """Bind the port.

        Args:
            real: What answers.
            asked: The counts.
            name: The name of the port; empty for the store.

        Returns:
            None

        Raises:
            None
        """
        self._real, self._asked, self._name = real, asked, name

    def __getattr__(self, name: str) -> Any:
        """Return a port, or a method that counts its calls.

        Args:
            name: Its name.

        Returns:
            Any: The port, the method, or a plain value.

        Raises:
            AttributeError: If the store has none.
        """
        found = getattr(self._real, name)
        if not self._name:
            return _Port(found, self._asked, name)
        if not callable(found):
            return found

        def asked(*args: Any, **kwargs: Any) -> Any:
            """Count a question, and pass it on.

            Args:
                *args: As given.
                **kwargs: As given.

            Returns:
                Any: The answer.

            Raises:
                StorageError: As the store raises it.
            """
            self._asked[f"{self._name}.{name}"] += 1
            return found(*args, **kwargs)

        return asked
