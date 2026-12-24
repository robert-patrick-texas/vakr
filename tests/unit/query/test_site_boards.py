"""Every site at a glance: counts by state and by kind, and the trouble by name (E.60 #15 to #18).

Dependencies:
    pytest; tests.unit.query.query_testkit, test_query_model_list.

Example:
    $ uv run pytest tests/unit/query/test_site_boards.py
"""

from dataclasses import replace
from datetime import timedelta
from typing import Any

import pytest

from tests.unit.query.hardware_testkit import count_reads
from tests.unit.query.history_testkit import overview
from tests.unit.query.query_testkit import NOW, Fleet
from tests.unit.query.test_query_model_list import _fleet
from vakr.domain.enums import AdminState, IcmpState, StatusBucket
from vakr.domain.site_order import DevicePlace
from vakr.query.site_views import TROUBLE_SHOWN

DOWN: dict[str, Any] = {"icmp": IcmpState.UNREACHABLE, "snmp": None}


def test_e60_15_each_site_counts_its_devices_by_state_and_names_the_trouble() -> None:
    """E.60 #15, #16, UI-008: an empty site, a retired one, no site; states; at most 12 names.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.health()
    big, _, closed = (fleet.site(n, c) for n, c in
                          (("Big", "BIG1"), ("Empty", "EMP1"), ("Closed", "CLS1")))  # fmt: skip
    with fleet.uow() as uow:
        uow.sites.update(replace(closed, retired=True), writer=closed.managed_by)
        uow.commit()
    downs = [fleet.device(f"b{n}", site_id=big.id) for n in range(TROUBLE_SHOWN + 2)]
    for device in downs:
        fleet.poll(device, ago=90)
        fleet.poll(device, **DOWN)
    well = fleet.device("ok", site_id=big.id)
    fleet.poll(well)
    fleet.device("mnt", site_id=big.id, own_admin_state=AdminState.MAINTENANCE)
    fleet.device("gone", site_id=big.id, own_admin_state=AdminState.RETIRED)
    fleet.device("loose")
    with fleet.uow() as uow:
        uow.places.put([DevicePlace(downs[-1].id, big.id, None, True),
                        DevicePlace(downs[5].id, big.id, 1)])  # fmt: skip
        uow.commit()
    view = overview(fleet).boards.view()
    assert [(x.name, x.code, x.devices) for x in view.sites] == [
        ("Big", "BIG1", 16), ("Empty", "EMP1", 0), ("No site", None, 1)]  # fmt: skip
    first, nothing, loose = view.sites
    assert (first.counts.attention, first.counts.active, first.counts.offline) == (14, 1, 1)
    assert [(c.label, c.count) for c in first.states] == [
        ("Down", 14), ("OK", 1), ("Maintenance (collection continues)", 1)]  # fmt: skip
    assert (first.trouble_total, len(first.trouble)) == (14, TROUBLE_SHOWN)
    assert [t.name for t in first.trouble[:4]] == ["b13", "b5", "b0", "b1"]  # key, number, name
    lead = first.trouble[0]
    assert (lead.key_device, lead.place, lead.status.bucket) == (True, None, StatusBucket.ATTENTION)
    assert lead.status_since == NOW - timedelta(seconds=30)
    assert (nothing.states, nothing.kinds, nothing.trouble) == ((), (), ())
    assert (loose.site_id, loose.trouble[0].status_since) == (None, None)
    assert (view.devices, view.counts.attention) == (17, 15)


def test_e60_17_the_kind_comes_from_the_catalog_and_is_never_guessed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """E.60 #17, #18: the recognized model's type, else hirdir's; one read for all sites.

    Args:
        monkeypatch: Counts the reads of the stored hardware.

    Returns:
        None

    Raises:
        None
    """
    fleet, catalog = _fleet()
    fleet.health()
    fleet.poll(fleet.device("switch-by-name"), **DOWN)
    reads = count_reads(monkeypatch)
    (site,) = overview(fleet).boards.view().sites
    assert len(reads) == 1
    types = {e.type for e in catalog.entries}
    kinds = {k.kind: (k.known, k.devices, k.trouble) for k in site.kinds}
    assert {k for k, (known, *_) in kinds.items() if known} <= types
    assert kinds["switch"][1] == 2  # a stack and a switch known by its sysObjectID
    assert kinds["Kind not known"][:2] == (False, 2)  # not read yet, and a telling name
    assert sum(devices for _, devices, _ in kinds.values()) == site.devices
    assert {t.kind for t in site.trouble} <= set(kinds)
