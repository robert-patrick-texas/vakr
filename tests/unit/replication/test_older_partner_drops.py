"""A pair in the middle of its update: dropped packets and a partner on the older release (E.57).

The older release refuses an envelope with a key that it does not know, and
a query parameter that it does not declare. Both directions keep copying:
the updated node leaves the drops out unless it is asked, and asks only a
partner whose state says that it takes the parameter (MPOS-004, API-004).

Dependencies:
    pytest; tests.unit.replication.obs_testkit.

Example:
    $ uv run pytest tests/unit/replication/test_older_partner_drops.py
"""

from pathlib import Path
from typing import Any

import pytest

from tests.contract import contract_samples as s
from tests.unit.replication import obs_testkit as k
from vakr.domain.codec_fields import DISCARD_KEYS, SPECS
from vakr.domain.enums import ObservationType
from vakr.domain.envelope import envelope_from_dict, open_envelope
from vakr.domain.ids import BatchId, CollectorId, InterfaceId, new_id
from vakr.domain.observations import InterfaceObservation
from vakr.domain.paging import PageRequest
from vakr.domain.series import TimeWindow
from vakr.ports.clock import ManualClock
from vakr.replication.observation_pull import ObservationPuller

DROPS: dict[str, Any] = {
    "in_discards": 3, "out_discards": 70, "in_discard_delta": 0, "out_discard_delta": 12,
    "in_discard_rate": 0.0, "out_discard_rate": 0.2,
}  # fmt: skip


@pytest.mark.parametrize("asks", [False, True], ids=["older partner", "partner of this release"])
def test_mpos004_only_a_partner_that_asks_gets_the_drops(tmp_path: Path, asks: bool) -> None:
    """E.57 #12, MPOS-004: with no parameter, the envelope has the older form, sealed for it.

    Args:
        tmp_path: Directory for the store.
        asks: Whether the partner sends ``discards=true``.

    Returns:
        None

    Raises:
        None
    """
    east = new_id(CollectorId)
    store = k.store_at(tmp_path)
    sample = s.sample(s.device().id, new_id(InterfaceId), east, k.T0, **DROPS)
    rows = [sample, *k.minutes(east, 1)[1:]]  # every other family beside it
    k.backend(store).writer.write_batch(new_id(BatchId), rows)
    page = k.source_for(store, east).page(east, 0, 100, *([True] if asks else []))
    assert len(page["observations"]) == 5
    known = {f.key for f in SPECS[ObservationType.INTERFACE].payload} - DISCARD_KEYS
    for item in page["observations"]:
        wire = item["envelope"]
        back = open_envelope(envelope_from_dict(wire))  # the checksum fits what was sent
        if isinstance(back, InterfaceObservation):
            assert (set(wire["payload"]) == known) is not asks
            assert (back == sample) is asks
            assert (back.in_bps, back.out_discards) == (sample.in_bps, 70 if asks else None)
        else:
            assert back in rows
    store.close()


@pytest.mark.parametrize("older", [False, True], ids=["partner of this release", "older partner"])
def test_mpos004_a_node_asks_only_a_partner_that_takes_the_parameter(
    tmp_path: Path, older: bool
) -> None:
    """E.57 #12, API-004: the pull never fails on an older partner; its samples have no drops.

    Args:
        tmp_path: Directory for the stores.
        older: Whether the partner is on the release before.

    Returns:
        None

    Raises:
        None
    """
    east, west = new_id(CollectorId), new_id(CollectorId)
    source, target = k.store_at(tmp_path / "east"), k.store_at(tmp_path / "west")
    iface = new_id(InterfaceId)
    sample = s.sample(s.device().id, iface, east, k.T0, **DROPS)
    k.backend(source).writer.write_batch(new_id(BatchId), [sample])
    partner = k.FakePartner(k.source_for(source, east), older=older)
    puller = ObservationPuller(
        partner, k.backend(target).writer, tmp_path / "pull.json", ManualClock(k.T0), west
    )
    assert puller.pull_once(100) == 1
    window = TimeWindow(k.T0, k.T0 + k.MINUTE)
    page = k.backend(target).query.read_raw(
        ObservationType.INTERFACE, iface, window, PageRequest(), collector_id=east
    )
    (got,) = page.items
    assert isinstance(got, InterfaceObservation)
    assert (got.in_octets, got.in_bps) == (sample.in_octets, sample.in_bps)
    assert got.out_discards == (None if older else 70)
    source.close()
    target.close()
