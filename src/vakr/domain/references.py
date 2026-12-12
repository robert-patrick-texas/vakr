"""Read and write the text by which a person names a region or a site (META-015, E.41 #5).

A site names its region, a region its parent, and a device its site, in files,
in the API and in the web UI. Only records in use count. A UUID decides alone.
Any other text is compared with names, codes, and paths from the top region
down, such as ``Americas > Central > Dallas``. A text that fits two records is
refused and the message lists both, however each one fits. Otherwise a new site
named like another site's code would silently take over its references.

Codes and region names compare without regard to case. A site's own name
compares exactly, also at the end of a path.

``write`` is the other way round, for an export: the first of name, code and
path that names the record alone. Where none does, it is the UUID: the
path of a site with no region is its name alone, so a second site of that name
elsewhere leaves nothing else to tell it apart.

Dependencies:
    vakr.domain.region_tree, regions: Paths, and how names compare.

Safety:
    Pure. One index over the records answers every read. A message echoes a
    bounded part of the text and lists a bounded number of paths.

Example:
    >>> from vakr.domain.ids import SiteId, new_id
    >>> lab = Place(new_id(SiteId), "Lab", "LAB1", ("Americas", "Lab"))
    >>> sites = site_references([lab, Place(new_id(SiteId), "Lab", None, ("EMEA", "Lab"))])
    >>> sites.read("americas > Lab") == sites.read("lab1") == lab.id, sites.write(lab.id)
    (True, 'LAB1')
"""

from collections.abc import Callable, Hashable, Iterable, Iterator
from contextlib import suppress
from dataclasses import dataclass
from uuid import UUID

from vakr.domain.errors import ValidationError
from vakr.domain.ids import RegionId, SiteId, parse_uuid
from vakr.domain.region_tree import RegionTree
from vakr.domain.regions import PATH_SEPARATOR, fold_case, join_path

MAX_LISTED = 5
"""Most paths one refusal lists; it counts the rest (E.41)."""

MAX_REFERENCE = 4_383
"""Longest reference: 16 regions and a site of 255 characters each, with `` > `` between (E.41)."""

_MAX_ECHO = 64  # as vakr.domain.ids: long enough to show the mistake

type _Key = tuple[str, Hashable]


@dataclass(frozen=True, slots=True)
class Place[I: UUID]:
    """A region or a site as references see it.

    Attributes:
        id: Its UUID.
        name: Its own name.
        code: Its code, if any.
        path: The names from the top region down, its own name last.
        retired: A retired record is never matched; a refusal says that it is retired.
    """

    id: I
    name: str
    code: str | None
    path: tuple[str, ...]
    retired: bool = False


class References[I: UUID]:
    """The names of every region, or of every site."""

    def __init__(
        self, kind: str, places: Iterable[Place[I]], name_key: Callable[[str], str]
    ) -> None:
        """Index the records.

        Args:
            kind: ``region`` or ``site``, for messages.
            places: Every record, retired ones included.
            name_key: The form in which a record's own name compares.

        Returns:
            None

        Raises:
            None
        """
        self._kind, self._name_key = kind, name_key
        self._places = {p.id: p for p in places}
        self._used: dict[_Key, list[Place[I]]] = {}
        self._retired: dict[_Key, list[Place[I]]] = {}
        for place in self._places.values():
            index = self._retired if place.retired else self._used
            for key in self._keys(place):
                index.setdefault(key, []).append(place)

    def read(self, text: str) -> I:
        """Return the record a reference names.

        Args:
            text: A UUID, a name, a code, or a path.

        Returns:
            I: The record's ID.

        Raises:
            ValidationError: If no record in use matches, or more than one does.
        """
        text = text.strip()
        found, shown = self._find(self._used, text), repr(text)[:_MAX_ECHO]
        if len(found) == 1:
            return found[0].id
        if found:
            labels = sorted(self._label(p) for p in found)
            rest = len(labels) - MAX_LISTED
            listed = ", ".join(labels[:MAX_LISTED]) + (f" and {rest} more" if rest > 0 else "")
            raise ValidationError(f"{shown} matches {len(found)} {self._kind}s: {listed}; "
                                  "give a code, a path, or a UUID")  # fmt: skip
        if retired := self._find(self._retired, text):
            if str(retired[0].id) == text.lower():  # no person knows a record by its UUID
                shown = repr(join_path(retired[0].path))[:_MAX_ECHO]
            raise ValidationError(f"{self._kind} {shown} is retired")
        raise ValidationError(f"no {self._kind} {shown}")

    def knows(self, text: str) -> bool:
        """Tell whether a reference fits any record, retired or not.

        Args:
            text: A UUID, a name, a code, or a path.

        Returns:
            bool: ``False`` when ``read`` would call it unknown.

        Raises:
            None
        """
        text = text.strip()
        return bool(self._find(self._used, text) or self._find(self._retired, text))

    def write(self, place_id: I) -> str:
        """Return the shortest reference that reads back as a record.

        Args:
            place_id: A record in use.

        Returns:
            str: Its name, else its code, else its path, else its UUID.

        Raises:
            KeyError: If the record was not given to this index.
        """
        place = self._places[place_id]
        for text in (place.name, place.code, join_path(place.path)):
            if text is not None and self._names_only(text, place):
                return text
        return str(place.id)

    def _find(self, index: dict[_Key, list[Place[I]]], text: str) -> list[Place[I]]:
        """Return every record a reference fits, each one once.

        Args:
            index: The records in use, or the retired ones.
            text: The reference.

        Returns:
            list[Place[I]]: The records; empty when it fits none.

        Raises:
            None
        """
        return list({p.id: p for key in self._asked(text) for p in index.get(key, ())}.values())

    def _names_only(self, text: str, place: Place[I]) -> bool:
        """Tell whether a text names one record in use, and which.

        Args:
            text: The reference.
            place: The record it should name.

        Returns:
            bool: ``True`` when it names this record alone.

        Raises:
            None
        """
        return [p.id for p in self._find(self._used, text)] == [place.id]

    def _label(self, place: Place[I]) -> str:
        """Name one of several matches: its path, with its UUID where the path is not enough.

        Args:
            place: The record.

        Returns:
            str: The text for a message.

        Raises:
            None
        """
        path = join_path(place.path)
        return path if self._names_only(path, place) else f"{path} ({place.id})"

    def _keys(self, place: Place[I]) -> Iterator[_Key]:
        """List the keys a record is found by.

        Args:
            place: The record.

        Returns:
            Iterator[_Key]: One for each kind of reference it has.

        Raises:
            None
        """
        yield "uuid", place.id
        yield "name", self._name_key(place.name)
        if place.code is not None:
            yield "code", fold_case(place.code)
        yield "path", self._path_key(join_path(place.path))

    def _asked(self, text: str) -> Iterator[_Key]:
        """List the keys a reference may mean (E.41 #5).

        Args:
            text: The reference.

        Returns:
            Iterator[_Key]: A UUID alone when the text is one, else a name, a code, and a path.

        Raises:
            None
        """
        with suppress(ValidationError):  # not a UUID: the text is a name, a code, or a path
            yield "uuid", parse_uuid(text)
            return
        yield "name", self._name_key(text)
        yield "code", fold_case(text)
        yield "path", self._path_key(text)

    def _path_key(self, text: str) -> tuple[str, ...]:
        """Return the form in which a path compares; spaces around the separator don't count.

        Args:
            text: A path.

        Returns:
            tuple[str, ...]: The region names folded, and the last name as ``name_key`` has it.

        Raises:
            None
        """
        *outer, last = (part.strip() for part in text.split(PATH_SEPARATOR))
        return (*map(fold_case, outer), self._name_key(last))


def region_references(tree: RegionTree) -> References[RegionId]:
    """Index the regions of a tree by every way to name them.

    Args:
        tree: Every region, retired ones included.

    Returns:
        References[RegionId]: The index.

    Raises:
        None
    """
    places = [Place(r.id, r.name, r.code, tree.names(r.id), r.retired) for r in tree.regions]
    return References("region", places, fold_case)


def site_references(places: Iterable[Place[SiteId]]) -> References[SiteId]:
    """Index sites by every way to name them; a site's own name keeps its case.

    Args:
        places: Every site, retired ones included, with its path.

    Returns:
        References[SiteId]: The index.

    Raises:
        None
    """
    return References("site", places, str)
