"""What a plan knows of the first matches while it is worked out (META-019, E.43 #8 to #11).

Dependencies:
    vakr.inventory.source.fits, plan_model: What agrees, and a proposal.

Safety:
    Pure. Nothing here joins two records: a person does that with ``vakr inventory match``.

Example:
    >>> Matches().compare("site", {"s1": {UUID(int=1): "code"}, "s2": {UUID(int=1): "name"}})
    >>> Matches().proposals
    {}
"""

from collections import defaultdict
from dataclasses import dataclass, field
from uuid import UUID

from vakr.inventory.source.fits import Found
from vakr.inventory.source.plan_model import SourceProposal


@dataclass(slots=True)
class Matches:
    """hirdir's new records beside vakr's own.

    Attributes:
        new: The kind of each record of the bundle that vakr has no record of, by its key.
        fits: Which of vakr's own records each new one may be, by kind.
        rivals: The keys of the new ones that each of vakr's records fits.
        proposals: The matches that a person can confirm, by kind, key and place; a circuit
            alone has a place, because it may lie on two interfaces.
        paths: The names on the path of each region of the bundle, by its key.
    """

    new: dict[str, str] = field(default_factory=dict)
    fits: dict[str, Found] = field(default_factory=dict)
    rivals: defaultdict[UUID, list[str]] = field(default_factory=lambda: defaultdict(list))
    proposals: dict[tuple[str, str, str], SourceProposal] = field(default_factory=dict)
    paths: dict[str, tuple[str, ...]] = field(default_factory=dict)

    def compare(self, kind: str, found: Found) -> None:
        """Keep what agrees for one kind of record.

        Args:
            kind: ``region``, ``site`` or ``device``.
            found: What agrees, from ``fits``.

        Returns:
            None

        Raises:
            None
        """
        self.fits[kind] = found
        for hid, fits in found.items():
            for key in fits:
                self.rivals[key].append(hid)

    def to_compare(self, kind: str, fresh: frozenset[str]) -> set[str]:
        """Say which new records are compared with vakr's own.

        Args:
            kind: The kind of record.
            fresh: The keys of those that a person called new.

        Returns:
            set[str]: The keys of the others.

        Raises:
            None
        """
        return {hid for hid, what in self.new.items() if what == kind and hid not in fresh}
