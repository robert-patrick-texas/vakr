"""E.51: the device form learns each SNMP credential's version and level, never a secret (SNMP-016).

``GET /api/v1/credentials`` lists what the edit checks read from the
credentials file: names, versions, security levels, ports, and contexts. An
operator is refused (AUTH-001 covers the whole matrix).

Dependencies:
    pytest; tests.unit.api.api_testkit.

Example:
    $ uv run pytest tests/unit/api/test_api_credentials.py
"""

from tests.unit.api.api_testkit import ApiKit
from vakr.api.routes_credentials import MAX_LISTED, CredentialList
from vakr.credentials.summary import CredentialSummary
from vakr.credentials.vocabulary import SecurityLevel
from vakr.domain.enums import SnmpVersion
from vakr.domain.users import Role
from vakr.inventory.validate import Checks

V3 = CredentialSummary("core-v3", "snmp", SnmpVersion.V3, SecurityLevel.AUTH_PRIV, True, 1161,
                       "vlan-10")  # fmt: skip
V2C = CredentialSummary("edge-v2c", "snmp", SnmpVersion.V2C, None, False)


def test_e51_an_admin_sees_each_credentials_version_and_level() -> None:
    """SNMP-016, SEC-001, E.51: SNMPv3 with its level, v2c without; no field holds a secret.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = ApiKit.create()
    kit.context.inventory_checks = lambda: Checks(frozenset({"core-v3", "edge-v2c"}),
                                                  summaries=(V3, V2C))  # fmt: skip
    kit.add_user("adam", Role.ADMIN)
    kit.add_user("olivia", Role.OPERATOR)
    admin, operator = kit.client(), kit.client()
    assert kit.login(admin, "adam").status_code == 200
    answer = admin.get("/api/v1/credentials")
    assert answer.status_code == 200
    assert answer.json() == {"items": [
        {"name": "core-v3", "version": "3", "security_level": "authPriv", "port": 1161,
         "context": "vlan-10"},
        {"name": "edge-v2c", "version": "2c", "security_level": None, "port": None,
         "context": None},
    ]}  # fmt: skip
    CredentialList(**answer.json())
    assert kit.login(operator, "olivia").status_code == 200
    assert operator.get("/api/v1/credentials").status_code == 403
    kit.context.inventory_checks = lambda: Checks(None, "no credentials file")
    assert admin.get("/api/v1/credentials").json() == {"items": []}
    many = tuple(CredentialSummary(f"c{n:04d}", "snmp", SnmpVersion.V2C) for n in range(1001))
    kit.context.inventory_checks = lambda: Checks(frozenset(), summaries=many)
    assert len(admin.get("/api/v1/credentials").json()["items"]) == MAX_LISTED
