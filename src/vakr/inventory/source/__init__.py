"""Read the inventory that hirdir writes as a bundle (META-016 to META-024, ADR-037 part 2, E.43).

- ``bundle``: the bytes of a bundle in, its records out; and whether the bundle
  is one that vakr may pull.
- ``rows``: typed reads of JSON objects, and ``BundleError``.
- ``records``: the records, with the fields that the bundle gave.
- ``places``, ``devices``, ``circuits``: the readers of each kind of record.
- ``landings``: each circuit as the interfaces see it that it lands on.

Nothing here opens a file, a connection or a database. The pull, the plan and
the report are built on top of it.

Dependencies:
    Standard library, vakr.domain, and the bounds of vakr.inventory.parse.

Safety:
    A bundle is another system's text. It is bounded and checked whole, and no
    message holds a value from it, only the place and the reason.

Example:
    >>> from vakr.inventory.source.bundle import read_bundle
    >>> read_bundle(b"{")
    Traceback (most recent call last):
    vakr.inventory.source.rows.BundleError: is not whole JSON; it may have been cut off
"""
