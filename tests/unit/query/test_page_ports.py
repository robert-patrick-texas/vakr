"""The sections of one page share the choice and the order of the ports, and say the same (E.67).

Each section is compared with the interface list, which picks and sorts by itself.

Dependencies:
    pytest; tests.unit.query.page_testkit; vakr.query.

Example:
    $ uv run pytest tests/unit/query/test_page_ports.py
"""

from dataclasses import replace
from typing import Any

import pytest

from tests.contract.contract_dashboards import dashboard
from tests.unit.query.page_testkit import PageFleet, page_fleet
from vakr.adapters.memory.telemetry_state import MemoryCurrentStateQuery
from vakr.domain.dashboard_frame import PageAbout
from vakr.domain.dashboard_kinds import SectionKind, Which
from vakr.domain.dashboard_sections import Section, make_section
from vakr.domain.dashboard_widgets import InterfaceCriteria, InterfaceSelection
from vakr.domain.device_terms import DeviceTerm, TermBy
from vakr.domain.enums import IfAdminStatus, IfOperStatus, InterestClass
from vakr.domain.errors import StorageError
from vakr.domain.ids import DeviceId
from vakr.domain.interfaces import Interface, InterfaceAnnotation
from vakr.logic.link_state import LinkWord
from vakr.query import InterfaceListRequest, InterfaceScope, to_jsonable
from vakr.query.dashboard_views import SelectionWidgetView
from vakr.query.dashboards import DashboardQueries
from vakr.query.interface_sorts import InterfaceSort, priority_key
from vakr.query.page_basis import PageBasis
from vakr.query.page_ports import follows
from vakr.query.page_sections import section_view
from vakr.query.page_widgets import widget_view
from vakr.query.section_interfaces import FULLEST
from vakr.query.section_views import SectionView

K = SectionKind
RULES = (Which.WAN, Which.WAN_STICKY, Which.WATCHED, Which.ALL, Which.IGNORED)


def _busy_fleet() -> PageFleet:
    """Build the fleet of the custom pages with more circuits, High priority ports and samples.

    Args:
        None

    Returns:
        PageFleet: Circuits and High priority ports on several devices. Their numbers turn the
        order of a list around, so it is not the order of the inventory.

    Raises:
        None
    """
    kit = page_fleet()
    for n, name in enumerate(("mesa-rtr-02", "elm-sw-01", "oak-rtr-01")):
        for port, note in (
            ("Gi0/0/8", InterfaceAnnotation(interest=InterestClass.HIGH, display_rank=9 - n)),
            ("Gi0/0/9", InterfaceAnnotation(is_wan_circuit=True, display_rank=9 - n,
                                            down_bps=10**7)),
        ):  # fmt: skip
            kit.ports[f"{name} {port}"] = kit.fleet.interface(kit.devices[name], port, if_type=6,
                                                              annotation=note)  # fmt: skip
    for n, port in enumerate(kit.ports.values()):
        kit.fleet.sample(port, in_bps=1e6 * (n % 5), out_bps=2e6)
    for device in kit.devices.values():
        kit.fleet.poll(device)
    return kit


def _expected(kit: PageFleet, basis: PageBasis, section: Section, offset: int) -> SectionView:
    """Work out a section's rows from the whole interface list.

    Args:
        kit: The fleet.
        basis: The inventory, and the devices of the section.
        section: The definition.
        offset: Rows to pass over.

    Returns:
        SectionView: The section's view with these rows, their total, and how many more there are.

    Raises:
        None
    """
    high, ignored = section.kind is K.HIGH_PRIORITY, section.which is Which.IGNORED
    scope = InterfaceScope(interest=InterestClass.IGNORED if ignored else None)
    sort = FULLEST if section.kind is K.WAN_CIRCUITS else InterfaceSort.PRIORITY
    request = InterfaceListRequest(scope=scope, sort=sort, limit=500,
                                   collector_id=basis.collector_id)  # fmt: skip
    rule = Which.WAN if section.kind is K.WAN_CIRCUITS else section.which
    ports = [i for i in basis.index.interfaces
             if follows(rule, i) and (not high or i.interest is InterestClass.HIGH)]  # fmt: skip
    if basis.device is None:
        covers, index = basis.selector(section.devices).covers, basis.index
        ports = [i for i in ports if covers(index.devices[i.device_id],
                                            s.id if (s := index.site_of(i)) else None)]  # fmt: skip
    else:
        ports = [i for i in ports if i.device_id == basis.device.id]
    chosen = {i.id for i in ports}
    rows = tuple(r for r in kit.overview().catalog.interface_list(request).rows
                 if r.ref.interface_id in chosen)  # fmt: skip
    shown = rows[offset : offset + (section.limit or 1)]
    return replace(section_view(basis, section, offset)[0], interfaces=shown, total=len(rows),
                   more=max(len(rows) - offset - len(shown), 0))  # fmt: skip


def _sections(kit: PageFleet) -> list[Section]:
    """Return sections of every rule, over all devices and over some.

    Args:
        kit: The fleet.

    Returns:
        list[Section]: With limits of 2 and 100 rows.

    Raises:
        None
    """
    some = ((), (DeviceTerm(TermBy.SITE, kit.sites["Oak"].id),),
            (DeviceTerm(TermBy.PATTERN, "*-rtr-*"),
             DeviceTerm(TermBy.SITE, kit.sites["Oak"].id, without=True)))  # fmt: skip
    found = []
    for terms in some:
        for limit in (2, 100):
            found += [make_section(K.INTERFACE_TABLE, "t", which=w, devices=terms, limit=limit)
                      for w in RULES]  # fmt: skip
            found += [make_section(k, "s", devices=terms, limit=limit)
                      for k in (K.WAN_CIRCUITS, K.HIGH_PRIORITY)]  # fmt: skip
    return found


@pytest.mark.parametrize("position", ["east", "west"])
def test_e67_1_the_sections_of_one_answer_say_what_the_interface_list_says(position: str) -> None:
    """E.67 #1, UI-004, MPOS-008, invariant 1: the same rows, order, totals and "more".

    Args:
        position: The collector whose values the page shows; only ``east`` has samples.

    Returns:
        None

    Raises:
        None
    """
    kit = _busy_fleet()
    asked = kit.collector(position)
    basis = PageBasis(kit.overview(), None, asked, asked=asked)
    for section in _sections(kit):
        for offset in (0, 1, 50):
            view = section_view(basis, section, offset)[0]
            assert view == _expected(kit, basis, section, offset)


@pytest.mark.parametrize("limit", [1, 3, 100])
def test_e67_1_an_older_widget_says_what_the_interface_list_says(limit: int) -> None:
    """E.67 #1, UI-004: a widget by criteria has the first ports of the order, not any ports.

    Args:
        limit: The rows of the widget.

    Returns:
        None

    Raises:
        None
    """
    kit, high = _busy_fleet(), InterestClass.HIGH
    services, east = kit.overview(), kit.collector("east")
    for criteria, scope in (
        (InterfaceCriteria(interest=high), InterfaceScope(interest=high)),
        (InterfaceCriteria(wan_only=True), InterfaceScope(wan_only=True)),
    ):
        view, telemetry = widget_view(PageBasis(services, None, east), services.rankings,
                                      InterfaceSelection("i", criteria, limit))  # fmt: skip
        listed = services.catalog.interface_list(
            InterfaceListRequest(scope=scope, limit=limit, collector_id=east))  # fmt: skip
        assert isinstance(view, SelectionWidgetView)
        assert (view.rows, view.total) == (listed.rows, listed.total)
        assert view.more == max(listed.total - limit, 0)
        assert telemetry == listed.telemetry


def test_e67_1_ports_that_were_picked_before_can_be_cut_to_one_state() -> None:
    """E.67 #1, E.59 #7: a state is looked for among all the ports, not on one page of them.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = page_fleet()
    catalog = kit.overview().catalog
    ports = [r.ref.interface_id for r in catalog.interface_list().rows]
    by_id = {i.id: i for i in catalog.inventory().interfaces}
    for n, port in enumerate(ports):
        oper = IfOperStatus.UP if n % 3 else IfOperStatus.DOWN
        kit.fleet.sample(by_id[port], ago=5, admin_status=IfAdminStatus.UP, oper_status=oper)
    request = InterfaceListRequest(state=LinkWord.DOWN, limit=2)
    view = catalog.interface_list(request, [by_id[port] for port in ports])
    assert [r.ref.interface_id for r in view.rows] == [ports[0], ports[3]]
    assert view == catalog.interface_list(request)


def test_e67_1_a_page_for_one_device_has_the_ports_of_that_device_alone() -> None:
    """E.67 #1, E.61 #9: every rule, on a device in use and on a retired one.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = _busy_fleet()
    for name in ("mesa-rtr-01", "oak-rtr-01", "old-rtr-01"):
        basis = PageBasis(kit.overview(), kit.devices[name], kit.collector("east"),
                          PageAbout.DEVICE)  # fmt: skip
        for which in RULES:
            table = make_section(K.INTERFACE_TABLE, "t", which=which)
            view = section_view(basis, table)[0]
            assert view == _expected(kit, basis, table, 0)
            assert all(r.ref.device == name for r in view.interfaces)


def test_e67_1_one_answer_picks_the_ports_of_a_scope_once(monkeypatch: pytest.MonkeyPatch) -> None:
    """E.67 #1, DASH-010, 12.9: 20 sections go over the inventory three times, not 20 times.

    Args:
        monkeypatch: Counts the times.

    Returns:
        None

    Raises:
        None
    """
    kit = _busy_fleet()
    scopes: list[InterfaceScope] = []
    real = InterfaceScope.select

    def counted(self: InterfaceScope, index: Any) -> Any:
        """Note the scope, then select.

        Args:
            self: The scope.
            index: The inventory.

        Returns:
            Any: What it returns.

        Raises:
            None
        """
        scopes.append(self)
        return real(self, index)

    monkeypatch.setattr(InterfaceScope, "select", counted)
    primary = InterfaceSelection("i", InterfaceCriteria(interest=InterestClass.PRIMARY), 50)
    oak = (DeviceTerm(TermBy.SITE, kit.sites["Oak"].id),)
    page = dashboard(widgets=(
        *[make_section(K.INTERFACE_TABLE, "t", which=Which.ALL, limit=50)] * 5,
        *[make_section(K.INTERFACE_TABLE, "t", which=Which.WATCHED, devices=oak, limit=50)] * 5,
        *[make_section(K.WAN_CIRCUITS, "w", limit=50)] * 5, *[primary] * 5,
    ))  # fmt: skip
    pages = DashboardQueries(kit.fleet.uow, kit.overview(), kit.fleet.clock)
    pages.resolve(page)
    once = [InterfaceScope(), InterfaceScope(wan_only=True),
            InterfaceScope(interest=InterestClass.PRIMARY)]  # fmt: skip
    assert scopes == once
    pages.resolve(page)
    assert scopes == once * 2  # the next answer picks again: nothing outlives an answer


def test_e67_2_an_answer_keeps_its_inventory_and_the_next_one_has_the_change() -> None:
    """E.67 #2: a change during an answer never mixes two inventories in its interface lists.

    Ports that are chosen one by one are such a list too. The change spoils no later order.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    kit = _busy_fleet()
    services, east = kit.overview(), kit.collector("east")
    table = make_section(K.INTERFACE_TABLE, "t", which=Which.ALL)
    during = PageBasis(services, None, east)
    before = section_view(during, table)[0]
    port = kit.ports["elm-sw-01 Gi1/0/1"]
    with kit.fleet.uow() as uow:
        note = InterfaceAnnotation(interest=InterestClass.HIGH, display_rank=1)
        uow.interfaces.update(replace(port, annotation=note), writer=port.managed_by)
        uow.commit()
    assert services.catalog.interface_list().rows[0].ref.interface_id == port.id
    assert section_view(during, table)[0] == before
    assert section_view(during, make_section(K.HIGH_PRIORITY, "h"))[0].total == 4
    chosen = make_section(K.INTERFACE_TABLE, "c", which=Which.CHOSEN, interfaces=(port.id,))
    old = tuple(r for r in before.interfaces if r.ref.interface_id == port.id)
    assert section_view(during, chosen)[0].interfaces == old
    after = section_view(PageBasis(services, None, east), table)[0]
    assert after.interfaces[0].ref.interface_id == port.id
    assert after.interfaces == services.catalog.interface_list().rows
    assert section_view(PageBasis(services, None, east), chosen)[0].interfaces != old


@pytest.mark.parametrize("bad", ["mesa-rtr-01", "mesa-core-01", "mesa-rtr-02", "elm-sw-01"])
def test_e67_3_a_damaged_sample_costs_a_section_what_it_costs_the_list(
    monkeypatch: pytest.MonkeyPatch, bad: str
) -> None:
    """E.67 #3, E.61 #25, invariant 2: the same circuits keep a value, and the reason is the same.

    Args:
        monkeypatch: Damages one device's samples.
        bad: The device.

    Returns:
        None

    Raises:
        None
    """
    kit = _busy_fleet()
    real = MemoryCurrentStateQuery.interface_states

    def together(*_args: Any, **_kwargs: Any) -> Any:
        """Fail, as one damaged row makes the read of all fail.

        Args:
            *_args: The query, the ports and the collector.
            **_kwargs: The time and the bound.

        Returns:
            Any: Never.

        Raises:
            StorageError: Always.
        """
        raise StorageError("a stored sample is not valid", retryable=False)

    def alone(self: MemoryCurrentStateQuery, device: DeviceId, *args: Any, **kwargs: Any) -> Any:
        """Read one device, unless it is the damaged one.

        Args:
            self: The query.
            device: The device.
            *args: The collector and the page.
            **kwargs: The time.

        Returns:
            Any: Its states.

        Raises:
            StorageError: For the damaged one.
        """
        if device == kit.devices[bad].id:
            return together()
        return real(self, device, *args, **kwargs)

    monkeypatch.setattr(MemoryCurrentStateQuery, "interface_states_of", together)
    monkeypatch.setattr(MemoryCurrentStateQuery, "interface_states", alone)
    east = kit.collector("east")
    for kind, scope, sort in (
        (K.WAN_CIRCUITS, InterfaceScope(wan_only=True), FULLEST),
        (K.HIGH_PRIORITY, InterfaceScope(interest=InterestClass.HIGH), InterfaceSort.PRIORITY),
    ):
        view, telemetry = section_view(PageBasis(kit.overview(), None, east),
                                       make_section(kind, "s"))  # fmt: skip
        listed = kit.overview().catalog.interface_list(
            InterfaceListRequest(scope=scope, sort=sort, collector_id=east))  # fmt: skip
        assert to_jsonable(view.interfaces) == to_jsonable(listed.rows)
        assert telemetry == listed.telemetry
    basis = PageBasis(kit.overview(), None, east)
    at: dict[Any, list[Interface]] = {}  # the sites as the inventory first gives them a circuit
    for port in InterfaceScope(wan_only=True).select(basis.index):
        site = basis.index.site_of(port)
        at.setdefault(site.id if site else None, []).append(port)
    ids = [i.id for lines in at.values()
           for i in sorted(lines, key=lambda i: priority_key(basis.index, i))]  # fmt: skip
    read = kit.overview().catalog.pinned(ids, east)
    graphs = make_section(K.SITE_GRAPHS, "s", look="ping_wan", collector="east")
    view, telemetry = section_view(basis, graphs)
    shown = {r.ref.interface_id: r for site in view.sites for r in site.circuits}
    assert to_jsonable([shown[i] for i in ids]) == to_jsonable([e.row for e in read.entries])
    assert telemetry == read.telemetry
