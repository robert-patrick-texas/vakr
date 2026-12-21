# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Check a release's contents: every asset, and the members its package must hold (QG-011).

A release that lacks its SBOM or its field kit, or whose package lacks a
unit file or its migrations, is broken for the people who install it, and
nothing earlier would notice: the build passes and the package installs.
The optional ``[contents]`` table of ``release.toml`` names the package
among the artifacts and the member patterns it must hold. Its optional
``each`` list pairs a glob of the repository with a member pattern, so the
package must hold each file the glob finds, such as every migration, not
only the first; every required
artifact is an asset the release must have. The release runs the check
after it signs, on the files it publishes. ``--check-contents DIR`` runs it
on a build's output folder, so a package test and CI check a package that
no release has signed.

Dependencies:
    fnmatch: Member patterns.
    release_versions: Reads the member names of a ``.deb``.
    release_checks: The outcome type the preflight prints too.

Safety:
    Read-only. A package with more than ``release_versions.NAMES_LIMIT``
    members is refused, not read further. Only a regular file whose path
    has no ``..`` part matches a pattern, so a link cannot stand in for a file.

Example:
    >>> parse_contents({"deb": "dist/x.deb", "members": ["./usr/bin/x"]}).members
    ('./usr/bin/x',)
"""

import fnmatch
import tarfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from release_checks import Outcome
from release_notes_config import NotesError
from release_toml import ConfigError
from release_version import ReleaseVersion
from release_versions import deb_files

if TYPE_CHECKING:
    from release_config import ReleaseConfig


@dataclass(frozen=True, slots=True)
class ContentsConfig:
    """What a release's package must hold.

    Attributes:
        deb: The package's artifact pattern, with placeholders; it is found
            by its file name in the folder checked.
        members: ``fnmatch`` patterns; each must match a regular file of the package.
        each: ``(glob, member)`` pairs: for each file the glob finds in the
            repository, ``member`` with ``{name}`` as the file's name must match.
    """

    deb: str
    members: tuple[str, ...]
    each: tuple[tuple[str, str], ...] = ()


def parse_contents(data: Any) -> ContentsConfig:
    """Validate the ``[contents]`` table.

    Args:
        data: The parsed table.

    Returns:
        ContentsConfig: The package pattern and the member patterns.

    Raises:
        ConfigError: On a missing, unknown, or mistyped key, or no members.
    """
    if not isinstance(data, dict) or not {"deb", "members"} <= set(data) <= _KEYS:
        raise ConfigError("[contents] needs exactly: deb, members, and may have each")
    members, each = data["members"], data.get("each", [])
    if not isinstance(data["deb"], str) or not data["deb"] or not isinstance(members, list):
        raise ConfigError("[contents] deb must be a pattern and members a list")
    if not members or not all(isinstance(m, str) and m for m in members):
        raise ConfigError("[contents] members must be a list of non-empty patterns")
    if not isinstance(each, list) or not all(_pair(p) for p in each):
        raise ConfigError("[contents] each must be a list of [glob, member with {name}]")
    return ContentsConfig(data["deb"], tuple(members), tuple((g, m) for g, m in each))


_KEYS = {"deb", "members", "each"}


def _pair(value: object) -> bool:
    """Say whether an ``each`` entry is a glob and a member pattern that names the file.

    Args:
        value: The entry as parsed.

    Returns:
        bool: True for two non-empty strings, the second holding ``{name}``.

    Raises:
        None
    """
    return (
        isinstance(value, list)
        and len(value) == 2
        and all(isinstance(v, str) and v for v in value)
        and "{name}" in value[1]
    )


def check_contents(
    cfg: ReleaseConfig, version: ReleaseVersion, folder: Path, also: Sequence[str] = ()
) -> list[Outcome]:
    """Check that a folder holds every asset of a release, and its package every member.

    Args:
        cfg: Release configuration.
        version: Version whose assets are checked, for the placeholders.
        folder: The release's staging folder, or a build's output folder.
        also: Further file names the folder must hold, such as ``SHA256SUMS``
            and its signature once the release has signed.

    Returns:
        list[Outcome]: One outcome per asset, then one for the package's members.

    Raises:
        release_config.ConfigError: If a pattern has a bad placeholder.
    """
    names = [Path(cfg.expand(pattern, version)).name for pattern in cfg.artifacts]
    outcomes = []
    for name in [*names, *also]:
        found = sorted(path.name for path in folder.glob(name) if path.is_file())
        outcomes.append(Outcome(f"asset {name}", bool(found), ", ".join(found) or "missing"))
    if cfg.contents:
        deb = Path(cfg.expand(cfg.contents.deb, version))
        outcomes.append(_members(cfg.contents, folder, deb, cfg.root))
    return outcomes


def _members(contents: ContentsConfig, folder: Path, deb: Path, root: Path) -> Outcome:
    """Check that the package holds a regular file matching each pattern.

    Args:
        contents: The member patterns.
        folder: Folder that holds the package.
        deb: The package's expanded pattern; only its file name is used.
        root: The repository, where each ``each`` glob looks.

    Returns:
        Outcome: Passed, or failed with the patterns that match nothing.

    Raises:
        None
    """
    label = f"{deb.name} holds every required member"
    found = sorted(folder.glob(deb.name))
    if len(found) != 1:
        return Outcome(label, False, f"{len(found)} files match {deb.name}, not 1")
    try:
        files = deb_files(found[0])
    except (NotesError, OSError, tarfile.TarError) as exc:
        return Outcome(label, False, f"cannot read it: {exc}")
    patterns = [*contents.members]
    for glob, member in contents.each:
        found_here = sorted(p.name for p in root.glob(glob) if p.is_file())
        patterns += [member.replace("{name}", _literal(n)) for n in found_here] or [glob]
    missing = [p for p in patterns if not fnmatch.filter(files, p)]
    if missing:
        return Outcome(label, False, f"nothing matches {', '.join(missing)}")
    return Outcome(label, True, f"{len(patterns)} patterns in {len(files)} files")


def _literal(name: str) -> str:
    """Return a file name as an ``fnmatch`` pattern that matches only itself.

    Args:
        name: A file name from the repository.

    Returns:
        str: The name, with ``*``, ``?`` and ``[`` each in brackets.

    Raises:
        None
    """
    return "".join(f"[{c}]" if c in "*?[" else c for c in name)
