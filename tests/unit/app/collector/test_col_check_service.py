"""The running collector answers a check with its own settings, and asks the other node (E.85).

A real service on a relocated install takes a check from its own metadata
database. The device has a multicast address, which the target guardrails
refuse, so nothing leaves the host. The node has a peer and no token yet, so
the other half says what is missing here.

Dependencies:
    tests.integration.collector.collector_lab; vakr.app.collector.service.

Example:
    $ uv run pytest tests/unit/app/collector/test_col_check_service.py
"""

import asyncio
from pathlib import Path

from tests.contract import contract_samples as s
from tests.integration.collector.collector_lab import make_root
from vakr.app.collector.build import build_parts
from vakr.app.collector.service import CollectorService
from vakr.app.collector.timings import ServiceTimings
from vakr.domain.operations import Operation, OperationKind, OperationState
from vakr.operations import OperationService

FAST = ServiceTimings(checkpoint_interval_s=5, health_interval_s=5, change_poll_s=0.1)
PEER = '\n[node]\nrole = "primary"\nposition = "east"\npeer_url = "https://vakr-west.example.net"\n'


def test_e85_the_service_checks_with_its_guardrails_and_its_own_files(tmp_path: Path) -> None:
    """MPOS-011, SEC-015: this collector's answer and the other node's trouble, side by side.

    Args:
        tmp_path: Test directory.

    Returns:
        None

    Raises:
        None
    """
    paths = make_root(tmp_path, 161, PEER)

    async def scenario() -> tuple[Operation, CollectorService]:
        """Run the service until it has answered one check.

        Args:
            None

        Returns:
            tuple[Operation, CollectorService]: The check as it ended, and the service.

        Raises:
            AssertionError: If it does not end in 20 s.
        """
        service = CollectorService(await build_parts(paths), FAST)
        uow = service.parts.uow_factory
        edge, west = s.device("edge1", poll_address="224.0.0.9"), s.collector("west")
        with uow() as tx:
            tx.devices.add(edge)
            tx.collectors.add(west)
            tx.commit()
        requests = OperationService(uow, service.clock)
        batch = requests.request_many([edge.id], actor="olivia", kind=OperationKind.CHECK)
        task = asyncio.create_task(service.run())
        try:
            for _ in range(200):
                found = requests.get(batch.queued[0][0].id)
                if found is not None and not found.active:
                    return found, service
                await asyncio.sleep(0.1)
            raise AssertionError("the check did not end")
        finally:
            service.request_stop()
            assert await asyncio.wait_for(task, 20) == 0

    done, service = asyncio.run(scenario())
    assert done.state is OperationState.SUCCEEDED
    own, other = done.answer
    assert own.collector_id == service.parts.collector.id
    assert own.ping is not None
    assert own.ping.error is not None
    assert "never a poll target" in own.ping.error
    assert own.snmp is not None
    assert own.snmp.error is not None
    assert other.ping is None
    assert other.error is not None
    assert other.error.startswith("this node can't ask the other one: ")
    assert "replication.token" in other.error
