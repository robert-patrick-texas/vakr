"""Recognizing a model from the catalog (ADR-038 phase 1b, E.47).

Requirement IDs: META-016, DISC-004; ADR-038 decision 2 ("Recognizing a model").

Dependencies:
    vakr.domain.model_catalog.

Example:
    $ uv run pytest tests/unit/domain/test_model_catalog.py
"""

from uuid import UUID

from vakr.domain.model_catalog import (
    CatalogEntry,
    CatalogVendor,
    MatchedBy,
    ModelCatalog,
    ModelIndex,
    model_label,
)

CISCO = CatalogVendor(UUID(int=1), "Cisco", ("Cisco Systems Inc",), 9)
ARISTA = CatalogVendor(UUID(int=2), "Arista", (), 30065)
C9300 = CatalogEntry(UUID(int=11), CISCO.hid, "C9300-48P", ("C9300-48P-A", "C9300-48P-E"),
                     "Catalyst 9300", sys_object_ids=("1.3.6.1.4.1.9.1.2494",))  # fmt: skip
C9200 = CatalogEntry(UUID(int=12), CISCO.hid, "C9200-24T", sys_object_ids=("1.3.6.1.4.1.9.1.2600",))
SAME_PID = CatalogEntry(UUID(int=13), ARISTA.hid, "C9300-48P")
CATALOG = ModelCatalog((CISCO, ARISTA), (C9300, C9200, SAME_PID))
OID = "1.3.6.1.4.1.9.1.2494"
INDEX = ModelIndex(CATALOG)


def test_e47_pid_first_without_case_within_the_vendor() -> None:
    """E.47 #3: the PID is found without case, among the models of the enterprise's vendor.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    found = INDEX.recognize(" c9300-48p ", "1.3.6.1.4.1.9.1.9999")
    assert (found.entry, found.vendor, found.matched_by) == (C9300, CISCO, MatchedBy.PID)


def test_e47_alias_then_sys_object_id() -> None:
    """E.47 #3: an alias is next, then the sysObjectID, which finds a model with no PID seen.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert INDEX.recognize("C9300-48P-E", OID).matched_by is MatchedBy.ALIAS
    by_oid = INDEX.recognize(None, "1.3.6.1.4.1.9.1.2600")
    assert (by_oid.entry, by_oid.matched_by) == (C9200, MatchedBy.SYS_OBJECT_ID)
    unknown_pid = INDEX.recognize("WS-C3850", OID)
    assert (unknown_pid.entry, unknown_pid.matched_by) == (C9300, MatchedBy.SYS_OBJECT_ID)


def test_e47_never_a_guess() -> None:
    """E.47 #3: a PID that two vendors hold, with no enterprise number, gives no model.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    found = INDEX.recognize("C9300-48P", None)
    assert (found.entry, found.vendor, found.matched_by) == (None, None, None)


def test_e47_vendor_by_arc_without_a_model() -> None:
    """E.47 #3: the vendor comes from the enterprise arc, also when no model fits.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    found = INDEX.recognize("DCS-7050", "1.3.6.1.4.1.30065.1.1")
    assert (found.vendor, found.entry) == (ARISTA, None)
    assert ModelIndex(ModelCatalog()).recognize("C9300-48P", OID) == INDEX.recognize(None, None)


def test_e47_vendor_of_model_where_arc_is_unknown() -> None:
    """E.47 #3: a model found without the arc brings its own vendor.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert INDEX.recognize("C9200-24T", None).vendor == CISCO


def test_e47_model_label() -> None:
    """E.47: a model is named by its name and its PID, or either alone.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    assert model_label("Catalyst 9300", "C9300-48P") == "Catalyst 9300 (C9300-48P)"
    assert (model_label(None, "C9300-48P"), model_label(None, None)) == ("C9300-48P", None)
