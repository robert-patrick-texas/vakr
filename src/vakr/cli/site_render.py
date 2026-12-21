r"""How ``vakr site`` prints a site, and the list of sites (META-006, E.50).

Text for people, or with ``--json`` the API's shapes, so a script sees the same fields
from both: ``site_json`` for one record, and the fields of the site list for the list.

Dependencies:
    vakr.api.schemas_sites: The record's JSON, read only for ``--json``.
    vakr.inventory.places: The names of the regions.

Safety:
    Each text, such as a name, a code, a region's path or a description, is printed through
    ``repr`` when it holds a character that can't be printed, such as a terminal escape or
    one from hirdir or from before E.41 #19. A site holds no secret.

Example:
    >>> shown("dal1"), shown("dal" + chr(9) + "1")
    ('dal1', "'dal\\t1'")
"""

import argparse
import json
from collections.abc import Sequence

from vakr.domain.inventory import Site
from vakr.inventory.edits.ownership import owner_text
from vakr.inventory.edits.site_writes import SiteRecord
from vakr.inventory.places import RegionNames
from vakr.query import to_jsonable


def shown(name: str) -> str:
    """Print a text as it is, or through ``repr`` when a character in it can't be printed.

    Args:
        name: A stored text, such as a name or a description.

    Returns:
        str: Text that shows every character.

    Raises:
        None
    """
    return name if name.isprintable() else repr(name)


def print_site(args: argparse.Namespace, record: SiteRecord) -> None:
    """Print a site record as text, or as the API's JSON with ``--json``.

    Args:
        args: Parsed options with ``json``.
        record: The record.

    Returns:
        None

    Raises:
        None
    """
    if args.json:
        from vakr.api.schemas_sites import site_json

        print(json.dumps(site_json(record), indent=2, sort_keys=True))
        return
    s, region = record.site, record.region
    pairs = (("code", s.code), ("region", region and region.path),
             ("time_zone", s.time_zone), ("description", s.description),
             ("devices", record.devices), ("hid", s.hid))  # fmt: skip
    state = "retired, " if s.retired else ""
    lines = [f"{shown(s.name)} ({s.id}): {state}{owner_text(s.managed_by)}, version {s.version}",
             *(f"  {k}: {'-' if v in (None, '') else shown(str(v))}" for k, v in pairs),
             *(f"changed: {shown(c)}" for c in record.changes),
             *(f"warning: {shown(str(w))}" for w in record.warnings)]  # fmt: skip
    print("\n".join(lines))


def print_sites(args: argparse.Namespace, sites: Sequence[Site], regions: RegionNames) -> None:
    """Print the sites in name order, one line each, or as JSON with ``--json``.

    Args:
        args: Parsed options with ``json`` and ``retired``.
        sites: Every stored site.
        regions: The names of the stored regions.

    Returns:
        None

    Raises:
        None
    """
    kept = sorted((s for s in sites if args.retired or not s.retired), key=lambda s: (s.name, s.id))
    refs = [regions.ref(s.region_id) for s in kept]
    if args.json:  # the rows of ``GET /api/v1/sites``: one shape in one place
        from vakr.api.schemas_sites import SiteOut

        rows = [to_jsonable(SiteOut.of(s, ref)) for s, ref in zip(kept, refs, strict=True)]
        print(json.dumps({"sites": rows}, indent=2, sort_keys=True))
        return
    for s, ref in zip(kept, refs, strict=True):
        state = ", retired" if s.retired else ""
        code, path = shown(s.code or "-"), shown(ref.path) if ref else "-"
        print(f"{shown(s.name)} ({s.id}): code {code}, region {path}, "
              f"{owner_text(s.managed_by)}{state}")  # fmt: skip
