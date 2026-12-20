"""A keyword change counts at once, in batches, from the stored descriptions (META-012, E.48).

No SNMP request is made: the work reads stored interfaces only. A page
boundary is crossed, an interface moved out of Ignored gets the
``interface.unignore`` event that the gaps report reads (E.45 #25), and
the collector's poll plan leaves an interface out once a keyword ignores it.

Dependencies:
    pytest; the memory metadata adapter; vakr.keywords; vakr.inventory.planning.

Example:
    $ uv run pytest tests/unit/inventory/test_keyword_apply.py
"""

import pytest

from tests.contract import contract_samples as s
from tests.contract.contract_keywords import T0, keyword
from vakr.adapters.memory import memory_uow_factory
from vakr.domain.enums import InterestClass
from vakr.domain.keywords import MatchKind
from vakr.domain.paging import PageRequest
from vakr.inventory.edits.annotations import AnnotationEditor
from vakr.inventory.planning import PlanInputs, build_plan
from vakr.keywords import apply as applying
from vakr.policy.keywords import KeywordSet, packaged_keywords
from vakr.policy.rules import Policy
from vakr.ports.clock import ManualClock
from vakr.ports.metadata import MetadataUnitOfWork


def test_meta012_apply_crosses_pages_and_notes_each_move(monkeypatch: pytest.MonkeyPatch) -> None:
    """E.48: every page is read; only changed interfaces are written; Ignored moves are audited.

    Args:
        monkeypatch: Makes a batch two interfaces.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr(applying, "BATCH", 2)
    factory = memory_uow_factory()
    with factory() as uow:
        device = uow.devices.add(s.device("edge1", poll_address="edge1.example.net"))
        for n in range(5):
            text = "shutdown spare" if n % 2 == 0 else "user port"
            uow.interfaces.add(s.interface(device.id, f"Gi0/0/{n}", if_index=n + 1, if_alias=text))
        shut = uow.keywords.add(keyword(1, "shutdown", MatchKind.CONTAINS,
                                        interest=InterestClass.IGNORED))  # fmt: skip
        uow.commit()
    keywords = packaged_keywords().with_stored((shut,))
    assert applying.apply_keywords(factory, lambda _: keywords, actor="adam", at=T0) == 3
    assert applying.apply_keywords(factory, lambda _: keywords, actor="adam", at=T0) == 0
    with factory() as uow:
        inputs = PlanInputs(Policy(), packaged_keywords())
        plan = build_plan(uow, device, inputs, {})
        assert plan is not None
        assert [e.if_index for e in plan.interfaces] == [2, 4]  # the Ignored ones are not polled
        uow.keywords.delete(shut.id)
        uow.commit()
    assert applying.apply_keywords(factory, lambda _: packaged_keywords(), actor="adam", at=T0) == 3
    with factory() as uow:
        actions = [e.action for e in uow.audit.list_page(PageRequest(50)).items]
    assert (actions.count("interface.ignore"), actions.count("interface.unignore")) == (3, 3)
    counts = applying.match_counts(factory, keywords)
    assert counts[len(keywords.keywords) - 1] == 3


def test_meta012_each_batch_reads_the_keywords_afresh(monkeypatch: pytest.MonkeyPatch) -> None:
    """E.48: a keyword saved while another change applies is not undone by the older list.

    Args:
        monkeypatch: Makes a batch one interface.

    Returns:
        None

    Raises:
        None
    """
    monkeypatch.setattr(applying, "BATCH", 1)
    factory = memory_uow_factory()
    with factory() as uow:
        device = uow.devices.add(s.device("edge1", poll_address="edge1.example.net"))
        for n in range(3):
            uow.interfaces.add(s.interface(device.id, f"Gi0/0/{n}", if_index=n + 1,
                                           if_alias="shutdown spare"))  # fmt: skip
        shut = uow.keywords.add(keyword(1, "shutdown", MatchKind.CONTAINS,
                                        interest=InterestClass.IGNORED))  # fmt: skip
        uow.commit()
    reads: list[int] = []

    def effective(_uow: MetadataUnitOfWork) -> KeywordSet:
        """Read the keywords: the first read comes before the other change saved.

        Args:
            _uow: The batch's unit of work.

        Returns:
            KeywordSet: The packaged keywords, and from the second read on, ``shutdown``.

        Raises:
            None
        """
        reads.append(1)
        return packaged_keywords().with_stored((shut,) if len(reads) > 1 else ())

    assert applying.apply_keywords(factory, effective, actor="adam", at=T0) == 2
    assert len(reads) == 3


def test_meta012_a_mark_or_a_circuit_that_ends_a_keywords_ignored_is_an_unignore() -> None:
    """E.45 #25, E.48: the event follows the tier that counts, and no keyword is named then.

    Args:
        None

    Returns:
        None

    Raises:
        None
    """
    factory = memory_uow_factory()
    with factory() as uow:
        device = uow.devices.add(s.device("edge1", poll_address="edge1.example.net"))
        ports = [uow.interfaces.add(s.interface(device.id, f"Gi0/0/{n}", if_index=n + 1,
                                                if_alias="shutdown spare"))
                 for n in range(2)]  # fmt: skip
        shut = uow.keywords.add(keyword(1, "shutdown", MatchKind.CONTAINS,
                                        interest=InterestClass.IGNORED))  # fmt: skip
        uow.commit()
    keywords = packaged_keywords().with_stored((shut,))
    assert applying.apply_keywords(factory, lambda _: keywords, actor="adam", at=T0) == 2
    editor = AnnotationEditor(factory, ManualClock(T0))
    marked = editor.annotate(ports[0].id, {"interest": "primary"}, version=None, actor="adam")
    circuit = editor.annotate(ports[1].id, {"carrier": "Example Carrier"}, version=None,
                              actor="adam")  # fmt: skip
    assert (marked.interface.interest, circuit.interface.interest) == (
        InterestClass.PRIMARY, InterestClass.SECONDARY)  # fmt: skip
    assert circuit.interface.from_description.interest is InterestClass.IGNORED
    assert [applying.deciding(r.interface, keywords) for r in (marked, circuit)] == [None, None]
    with factory() as uow:
        actions = [e.action for e in uow.audit.list_page(PageRequest(50)).items]
    assert (actions.count("interface.ignore"), actions.count("interface.unignore")) == (2, 2)
