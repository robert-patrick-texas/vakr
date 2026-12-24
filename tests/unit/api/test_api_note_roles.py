"""Operators change the comment and the tags, and no other field (E.56 #15 to #17, SEC-006).

Dependencies:
    pytest; tests.unit.api.test_api_inventory_edits.

Example:
    $ uv run pytest tests/unit/api/test_api_note_roles.py
"""

from pathlib import Path
from typing import Any

import pytest

from tests.unit.api.test_api_inventory_edits import fields_of, setup
from tests.unit.policy.policy_fixtures import rules
from vakr.domain.enums import AdminState, InterestClass
from vakr.domain.interfaces import InterfaceAnnotation
from vakr.domain.paging import PageRequest
from vakr.domain.source import HIRDIR, FromSource
from vakr.domain.users import Role
from vakr.inventory.model import FILE_OWNER
from vakr.inventory.planning import device_context, stored_facts, tag_names
from vakr.policy.engine import decide
from vakr.policy.keywords import KeywordSet
from vakr.ports.metadata import AuditFilter

DOCS = Path(__file__).resolve().parents[3] / "docs"

NOTE = {"comment": "carrier called, ticket 77", "tags": ["wan", "ticket"]}


def signed_in(kit: Any, name: str) -> tuple[Any, dict[str, str]]:
    """Sign a person in.

    Args:
        kit: The API kit.
        name: The username.

    Returns:
        tuple: The client and its CSRF header.

    Raises:
        None
    """
    client = kit.client()
    assert kit.login(client, name).status_code == 200
    token = client.get("/api/v1/auth/session").json()["csrf_token"]
    return client, {"X-CSRF-Token": token}


def test_e56_15_an_operator_writes_the_notes_and_the_audit_names_them() -> None:
    """E.56 #15, SEC-006, SEC-018: comment and tags of a device and an interface, audited.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, _, _ = setup()
    device = kit.fleet.device("edge1", poll_address="192.0.2.10", credential_ref="network-v2c")
    port = kit.fleet.interface(device, "Gi0/0/0")
    operator, csrf = signed_in(kit, "olivia")
    for url in (f"/api/v1/devices/{device.id}", f"/api/v1/interfaces/{port.id}/annotation"):
        done = operator.patch(url, json={"version": 1, **NOTE}, headers=csrf)
        assert done.status_code == 200, done.text
        assert (done.json()["comment"], sorted(done.json()["tags"])) == (
            NOTE["comment"], ["ticket", "wan"])  # fmt: skip
        stale = operator.patch(url, json={"version": 1, "comment": "x"}, headers=csrf)
        assert stale.status_code == 409  # DB-003 holds for an operator too
    state = {"version": 2, "admin_state": "maintenance", "comment": ""}
    both = operator.patch(f"/api/v1/devices/{device.id}", headers=csrf, json=state)
    assert (both.status_code, both.json()["maintenance"], both.json()["comment"]) == (200, True, "")
    with kit.fleet.uow() as uow:
        events = uow.audit.list_page(PageRequest(), AuditFilter(actor="olivia")).items
    changes = [e.action for e in events if not e.action.startswith("auth.")]
    assert sorted(changes) == ["device.update", "device.update", "interface.annotate"]


@pytest.mark.parametrize(
    ("change", "named"),
    [
        ({"name": "edge9"}, ["body.name"]),
        ({"comment": "x", "address": "192.0.2.99"}, ["body.address"]),
        ({"tags": [], "site": None, "credential": None}, ["body.credential", "body.site"]),
    ],
)
def test_e56_16_another_field_refuses_the_whole_body(
    change: dict[str, Any], named: list[str]
) -> None:
    """E.56 #16: 403 names each field, and nothing of the body is stored.

    Args:
        change: The body's fields.
        named: The fields that the answer names.

    Returns:
        None

    Raises:
        None
    """
    kit, _, _ = setup()
    device = kit.fleet.device("edge1", poll_address="192.0.2.10", credential_ref="network-v2c")
    operator, csrf = signed_in(kit, "olivia")
    url = f"/api/v1/devices/{device.id}"
    refused = operator.patch(url, json={"version": 1, **change}, headers=csrf)
    assert (refused.status_code, refused.json()["code"]) == (403, "forbidden")
    assert fields_of(refused) == named
    record = operator.get(f"{url}/record").json()
    assert (record["version"], record["comment"], record["name"]) == (1, "", "edge1")


def test_e56_16_an_interface_keeps_its_other_fields_for_admins() -> None:
    """E.56 #16, SEC-006: tier, circuit and sticky stay admin; a viewer writes no note at all.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, _, _ = setup()
    kit.add_user("vera", Role.VIEWER)
    port = kit.fleet.interface(kit.fleet.device("edge1"), "Gi0/0/0")
    url = f"/api/v1/interfaces/{port.id}/annotation"
    operator, csrf = signed_in(kit, "olivia")
    for field, value in (("interest", "high"), ("sticky", True), ("carrier", "ACME")):
        body = {"version": 1, "comment": "x", field: value}
        refused = operator.patch(url, json=body, headers=csrf)
        assert (refused.status_code, fields_of(refused)) == (403, [f"body.{field}"])
    assert operator.get(url).json()["version"] == 1
    tags = {"interfaces": [str(port.id)], "add": ["wan"]}
    assert operator.post("/api/v1/interfaces/tags", json=tags, headers=csrf).status_code == 403
    viewer, viewer_csrf = signed_in(kit, "vera")
    for path in (url, f"/api/v1/devices/{port.device_id}"):
        note = viewer.patch(path, json={"version": 1, "comment": "x"}, headers=viewer_csrf)
        assert (note.status_code, note.json()["message"]) == (403, "this needs the operator role")


def test_e56_17_a_managed_record_keeps_its_rules() -> None:
    """E.56 #17, META-008, META-020: the file keeps its notes; hirdir leaves them open.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, _, _ = setup()
    filed = kit.fleet.device("f1", poll_address="192.0.2.2", managed_by=FILE_OWNER,
                             from_source=FromSource(admin_state=AdminState.ENABLED))  # fmt: skip
    theirs = kit.fleet.device("h1", poll_address="192.0.2.3", managed_by=HIRDIR)
    claimed = kit.fleet.interface(filed, "Gi0/0/9", managed_by=FILE_OWNER,
                                  annotation=InterfaceAnnotation(sticky=True))  # fmt: skip
    operator, csrf = signed_in(kit, "olivia")
    note = {"version": 1, "comment": "x"}
    for url in (f"/api/v1/devices/{filed.id}", f"/api/v1/interfaces/{claimed.id}/annotation"):
        refused = operator.patch(url, json=note, headers=csrf)
        assert (refused.status_code, refused.json()["code"]) == (409, "managed_by_file"), url
    opened = operator.patch(f"/api/v1/devices/{theirs.id}", json=note, headers=csrf)
    assert (opened.status_code, opened.json()["comment"]) == (200, "x"), opened.text


def test_e56_15_a_tag_can_change_what_vakr_polls_and_the_guides_say_so() -> None:
    """E.56 #15, POLICY-003: a rule that matches a tag follows an operator's change of it.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit, _, _ = setup()
    device = kit.fleet.device("edge1", poll_address="192.0.2.10", credential_ref="network-v2c")
    port = kit.fleet.interface(device, "Gi0/0/0")
    policy = rules({"name": "quiet-lab", "tags": ["lab"], "action": "exclude"},
                   {"name": "core", "match": {"device_tags": ["core"]},
                    "annotations": {"interest": "primary"}})  # fmt: skip

    def decided() -> tuple[bool, InterestClass]:
        """Judge the port by the rules, as the collector's next plan does.

        Args:
            None

        Returns:
            tuple[bool, InterestClass]: Whether its traffic is polled, and its tier.

        Raises:
            None
        """
        with kit.fleet.uow() as uow:
            now, host = uow.interfaces.get(port.id), uow.devices.get(device.id)
            assert now is not None
            assert host is not None
            facts = stored_facts(device_context(uow, host), now, tag_names(uow, now.tags))
        found = decide(facts, policy, KeywordSet())
        return found.monitored, found.interest

    assert decided() == (True, InterestClass.SECONDARY)
    operator, csrf = signed_in(kit, "olivia")
    for url, tag in ((f"/api/v1/devices/{device.id}", "core"),
                     (f"/api/v1/interfaces/{port.id}/annotation", "lab")):  # fmt: skip
        done = operator.patch(url, json={"version": 1, "tags": [tag]}, headers=csrf)
        assert done.status_code == 200, done.text
    assert decided() == (False, InterestClass.PRIMARY)
    users = (DOCS / "operations/users.md").read_text(encoding="utf-8")
    blueprint = (DOCS.parent / "tool-blueprint.md").read_text(encoding="utf-8")
    note = "A tag can change what vakr polls"
    assert note in users
    assert note in blueprint.partition("### E.56")[2]
