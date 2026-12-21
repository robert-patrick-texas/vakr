"""The system group in a device's summary: shown, escaped and bounded (DISC-004, TUI-004, E.52).

``vakr status DEVICE``, ``vakr tui``, ``GET /api/v1/devices/{uuid}`` and the
web device page show the ``system`` set that discovery stored (E.46 #2), in
place of the old "not kept in inventory yet".

Dependencies:
    pytest; tests.unit.query.query_testkit, tests.unit.api.api_testkit.

Example:
    $ uv run pytest tests/unit/query/test_system_facts.py
"""

from collections.abc import Mapping

from tests.unit.api.api_testkit import ApiKit
from tests.unit.query.query_testkit import NOW, Fleet
from vakr.cli.status_render import render_detail
from vakr.domain.enums import InterestClass
from vakr.domain.ids import DeviceId
from vakr.domain.interest import FromDescription
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.object_sets import SCALAR_INDEX, SYSTEM_SET
from vakr.domain.set_values import ReadOutcome, SetRead, SetValue
from vakr.domain.users import Role
from vakr.ports.metadata import MetadataUnitOfWorkFactory
from vakr.query.system_facts import NOT_DISCOVERED, SHOWN_CHARS
from vakr.query.views import Reading
from vakr.tui.device_screen import summary_lines

SYSTEM = ("System name", "System description", "Object ID", "Contact", "Location")
DESCR = "Cisco IOS XE Software, Version 17.12.04\r\nTechnical Support: https://example.com/support"


def store_system(factory: MetadataUnitOfWorkFactory, device_id: DeviceId,
                 values: Mapping[str, str], unsupported: tuple[str, ...] = ()) -> None:  # fmt: skip
    """Store a device's system group as discovery does, and commit.

    Args:
        factory: Opens units of work.
        device_id: The device.
        values: Each object's text, such as ``{"sys_name": "core-1"}``.
        unsupported: Objects the agent does not have.

    Returns:
        None

    Raises:
        None
    """
    read = SetRead(device_id, SYSTEM_SET, NOW, ReadOutcome.COMPLETE, unsupported=unsupported)
    stored = [SetValue(device_id, SYSTEM_SET, name, SCALAR_INDEX, text, NOW)
              for name, text in values.items()]  # fmt: skip
    with factory() as uow:
        uow.inventory_values.replace_set(read, stored, source="discovery")
        uow.commit()


def system_of(fleet: Fleet, key: str = "core-1") -> dict[str, Reading]:
    """Return the five system readings of a device's summary.

    Args:
        fleet: The fleet.
        key: The device's name.

    Returns:
        dict[str, Reading]: The readings by label.

    Raises:
        LookupError: If the device does not exist.
    """
    view = fleet.queries().device_detail(key)
    if view is None:
        raise LookupError(key)
    return {label: reading for label, reading in view.facts if label in SYSTEM}


def test_disc004_the_summary_shows_the_stored_system_group_on_one_line() -> None:
    """DISC-004, TUI-004, E.52: each value, its reason when missing, never zero.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    device = fleet.device("core-1")
    store_system(fleet.uow, device.id, {
        "sys_name": "core-1.example.net", "sys_descr": DESCR,
        "sys_object_id": "1.3.6.1.4.1.9.1.2494", "sys_contact": "",
    }, unsupported=("sys_location",))  # fmt: skip
    found = system_of(fleet)
    assert list(found) == list(SYSTEM)
    assert found["System name"] == Reading("core-1.example.net", "core-1.example.net")
    assert found["System description"].text == (
        "Cisco IOS XE Software, Version 17.12.04 Technical Support: https://example.com/support"
    )
    assert found["Object ID"].text == "1.3.6.1.4.1.9.1.2494"
    assert (found["Contact"].text, found["Contact"].reason) == ("—", "left blank")
    assert (found["Location"].value, found["Location"].reason) == (None, "not supported")


def test_tui004_the_device_screen_shows_the_system_group() -> None:
    """TUI-004, TUI-T02, E.52: one summary line, with Rich markup in a value shown as text.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    device = fleet.device("core-1")
    store_system(fleet.uow, device.id, {
        "sys_name": "core-1.example.net", "sys_descr": DESCR,
        "sys_object_id": "1.3.6.1.4.1.9.1.2494", "sys_location": "[b]Lab[/b]",
    })  # fmt: skip
    view = fleet.queries().device_detail("core-1")
    assert view is not None
    (line,) = [line for line in summary_lines(view) if line.startswith("system ")]
    assert line.startswith("system core-1.example.net · 1.3.6.1.4.1.9.1.2494 · location ")
    assert "\\[b]Lab\\[/b]" in line  # escaped: Rich shows the agent's brackets as text
    assert line.endswith("Technical Support: https://example.com/support")


def test_disc004_an_agent_s_text_is_escaped_and_bounded() -> None:
    """DISC-004, E.52: no character that a terminal acts on; at most 255 characters.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    device = fleet.device("core-1")
    hostile = "Lab" + chr(27) + "[2J<script>alert(1)</script>" + chr(7)
    store_system(fleet.uow, device.id, {"sys_location": hostile, "sys_contact": "x" * 1024})
    found = system_of(fleet)
    assert found["Location"].text == "Lab?[2J<script>alert(1)</script>?"
    contact = found["Contact"].text
    assert len(contact) == SHOWN_CHARS
    assert contact.endswith("…")
    view = fleet.queries().device_detail("core-1")
    assert view is not None
    text = render_detail(view)
    assert chr(27) not in text
    assert chr(7) not in text


def test_disc004_a_device_never_discovered_says_so() -> None:
    """DISC-004, E.52: no stored system group: "not discovered yet" on each line.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    fleet = Fleet()
    fleet.device("core-1")
    found = system_of(fleet)
    assert {(r.text, r.value, r.reason) for r in found.values()} == {("—", None, NOT_DISCOVERED)}


def test_disc004_the_api_gives_the_system_group_and_a_rule_s_tier() -> None:
    """DISC-004, META-012, E.52: the device answer's facts, and the tier a rule gives.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    device = kit.fleet.device("core-1")
    store_system(kit.fleet.uow, device.id, {"sys_name": "core-1" + chr(27) + "[0m"})
    ruled = kit.fleet.interface(device, "Te1/0/1", rule_interest=InterestClass.HIGH)
    client = kit.socket_client(Role.VIEWER)
    answer = client.get(f"/api/v1/devices/{device.id}").json()
    facts = dict(answer["facts"])
    assert facts["System name"]["text"] == "core-1?[0m"
    assert facts["Location"]["reason"] == "not found"  # a complete read gave none (E.46 #6)
    assert client.get("/api/v1/high-priority").json()["page"]["total"] == 1
    admin = kit.socket_client(Role.ADMIN)
    answer = admin.get(f"/api/v1/interfaces/{ruled.id}/annotation").json()
    assert (answer["interest"], answer["rule_interest"], answer["effective_interest"]) == (
        None, "high", "high")  # fmt: skip
    assert answer["unmarked_interest"] == "high"


def test_e52_not_marked_on_a_circuit_is_the_rule_s_tier_not_the_keyword_s() -> None:
    """META-012, E.48 #21, E.52: the form's "Not marked" hint comes from the one rule.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    device = kit.fleet.device("edge-1")
    wan = kit.fleet.interface(
        device, "Gi0/0/1", rule_interest=InterestClass.PRIMARY,
        from_description=FromDescription(InterestClass.IGNORED),
        annotation=InterfaceAnnotation(interest=InterestClass.SECONDARY, carrier="Example Carrier"),
    )  # fmt: skip
    answer = kit.socket_client(Role.ADMIN).get(f"/api/v1/interfaces/{wan.id}/annotation").json()
    assert (answer["keyword_interest"], answer["unmarked_interest"]) == ("ignored", "primary")
