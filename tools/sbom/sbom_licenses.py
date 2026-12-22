# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Read each shipped Python package's licence and hold it to the allow list (QG-008).

A package that ships under a licence the project cannot honour is a legal
defect in every release. The npm packages have had such a check since the
web UI arrived; this module gives the Python packages the same one: the
licence of each package comes from its installed metadata, it must pass the
``shipped`` list of the one allow list file both checks read, and the
copyright file must name the package. A licence that the metadata does not
state, or states in words that are no SPDX expression, is declared in the
allow list file by a person. The entry records what the metadata says, if
anything, and holds only while it says that, so a later change is seen.
The parts of a bundled interpreter have no metadata, so the file's
``runtime`` table holds the licence of each.

Dependencies:
    importlib.metadata: The metadata of the interpreter running the tool,
        which is the environment whose packages are described.
    sbom_metadata: What each package's metadata states and says.
    json, re: The allow list file and the copyright file.

Safety:
    Read-only. Licence strings and names come from package metadata, so a
    message shows at most ``SHOWN_LIMIT`` printable characters of each.

Example:
    >>> allowed("Apache-2.0 OR BSD-3-Clause", frozenset({"MIT", "Apache-2.0"}))
    True
"""

import json
import re
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from importlib import metadata
from pathlib import Path

from sbom_metadata import metadata_licence, metadata_says
from sbom_spdx import allowed, well_formed

SHOWN_LIMIT = 100
"""Characters of a name or licence string from metadata shown in a message (E.52)."""
FILE_LIMIT = 32 * 1024 * 1024
"""Largest input file the tool reads: an SBOM, the allow list, or the copyright file (E.52)."""


class PolicyError(ValueError):
    """The allow list file or another input cannot be read or is malformed."""


@dataclass(frozen=True, slots=True)
class Policy:
    """The parts of the allow list file this tool uses.

    Attributes:
        shipped: Licences a shipped package may carry.
        declared: Package name to the licence a person read from its licence
            file, for packages whose metadata states none it can read.
        said: Package name to what its metadata says (``metadata_says``),
            for a declared entry that records it; an entry without one holds
            while the metadata says nothing.
        runtime: Each part of a bundled interpreter to the licence a person
            read in that project's own files.
    """

    shipped: frozenset[str]
    declared: Mapping[str, str]
    said: Mapping[str, str] = field(default_factory=dict)
    runtime: Mapping[str, str] = field(default_factory=dict)


def read_text(path: Path) -> str:
    """Read a UTF-8 input file of at most ``FILE_LIMIT`` bytes.

    Args:
        path: The file; ``-`` reads standard input.

    Returns:
        str: The text.

    Raises:
        PolicyError: If the file cannot be read, is too large, or is not UTF-8.
    """
    try:
        if str(path) == "-":
            data = sys.stdin.buffer.read(FILE_LIMIT + 1)
        else:
            with path.open("rb") as handle:
                data = handle.read(FILE_LIMIT + 1)
        if len(data) > FILE_LIMIT:
            raise PolicyError(f"{path}: larger than {FILE_LIMIT} bytes")
        return data.decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise PolicyError(f"cannot read {path}: {exc}") from exc


def read_json(path: Path) -> object:
    """Read a JSON input file of at most ``FILE_LIMIT`` bytes.

    Args:
        path: The file; ``-`` reads standard input.

    Returns:
        object: The parsed value.

    Raises:
        PolicyError: If the file cannot be read or is not JSON.
    """
    try:
        return json.loads(read_text(path))
    except json.JSONDecodeError as exc:
        raise PolicyError(f"{path}: invalid JSON: {exc}") from exc


def load_policy(path: Path) -> Policy:
    """Read the allow list file.

    Args:
        path: JSON with a ``shipped`` list and a ``declared`` table, whose
            values are a licence or ``{"licence": ..., "metadata": ...}``,
            and a ``runtime`` table of licences; other keys, such as the
            ``tools`` list of the npm check, are not read.

    Returns:
        Policy: The parsed list and tables.

    Raises:
        PolicyError: If the file is unreadable or a key is missing or mistyped.
    """
    data = read_json(path)
    shipped = data.get("shipped") if isinstance(data, dict) else None
    declared = data.get("declared", {}) if isinstance(data, dict) else None
    runtime = data.get("runtime", {}) if isinstance(data, dict) else None
    if not isinstance(shipped, list) or not all(isinstance(i, str) for i in shipped):
        raise PolicyError(f"{path}: shipped must be a list of licence IDs")
    if not isinstance(declared, dict) or not all(map(_entry, declared.values())):
        raise PolicyError(f"{path}: declared must map package names to a licence or "
                          '{"licence": ..., "metadata": ...}')  # fmt: skip
    if not isinstance(runtime, dict) or not all(
        isinstance(v, str) and well_formed(v) for v in runtime.values()
    ):
        raise PolicyError(f"{path}: runtime must map each part's name to an SPDX expression")
    licences = {n: v if isinstance(v, str) else v["licence"] for n, v in declared.items()}
    said = {n: v["metadata"] for n, v in declared.items() if isinstance(v, dict)}
    return Policy(frozenset(shipped), licences, said, runtime)


def _entry(value: object) -> bool:
    """Say whether a ``declared`` value is well formed.

    Args:
        value: A licence, or a table of the licence and what the metadata says.

    Returns:
        bool: True for a string, or a table of exactly two non-empty strings.

    Raises:
        None
    """
    if isinstance(value, dict):
        return set(value) == {"licence", "metadata"} and all(
            isinstance(v, str) and v for v in value.values()
        )
    return isinstance(value, str)


def shown(text: str) -> str:
    """Return untrusted text fit for one line of a message.

    Args:
        text: A name or licence string from package metadata.

    Returns:
        str: Its printable characters, cut at ``SHOWN_LIMIT``.

    Raises:
        None
    """
    clean = "".join(ch if ch.isprintable() else "?" for ch in text[:SHOWN_LIMIT])
    return clean + ("..." if len(text) > SHOWN_LIMIT else "")


def check_packages(
    packages: Iterable[tuple[str, str]],
    policy: Policy,
    copyright_text: str | None,
    read: Callable[[str], metadata.PackageMetadata] = metadata.metadata,
) -> tuple[dict[str, str], list[str]]:
    """Find each shipped package's licence and every problem with it.

    Args:
        packages: ``(name, version)`` of each package the build ships.
        policy: The allow list.
        copyright_text: The copyright file, which must name each package;
            None skips that check.
        read: Metadata reader; the default reads the running environment.

    Returns:
        tuple[dict[str, str], list[str]]: Each package's licence, and one
        sentence per problem.

    Raises:
        None
    """
    licences: dict[str, str] = {}
    problems: list[str] = []
    names = set()
    for name, version in packages:
        names.add(name)
        label = f"{shown(name)}@{shown(version)}"
        licence, found = _licence(name, label, policy, read)
        problems += found
        if licence:
            licences[name] = licence
        if copyright_text is not None and not named(name, copyright_text):
            problems.append(f"{label}: shipped but not named in the copyright file")
    stale = sorted(set(policy.declared) - names)
    problems += [f"{shown(name)}: declared but not shipped" for name in stale]
    return licences, problems


def _licence(
    name: str, label: str, policy: Policy, read: Callable[[str], metadata.PackageMetadata]
) -> tuple[str | None, list[str]]:
    """Return one package's allowed licence, or the problems that stop it.

    Args:
        name: Package name.
        label: ``name@version``, fit for a message.
        policy: The allow list.
        read: Metadata reader.

    Returns:
        tuple[str | None, list[str]]: The licence when it is allowed, and the
        problems found.

    Raises:
        None
    """
    try:
        meta = read(name)
    except metadata.PackageNotFoundError:
        return None, [f"{label}: not installed here, so its licence cannot be read"]
    licence, says = metadata_licence(meta), metadata_says(meta)
    if name in policy.declared:
        if says != policy.said.get(name):  # the metadata changed since a person read it
            return None, [f"{label}: metadata now says {shown(says or 'nothing')}; "
                          "check its declared entry"]  # fmt: skip
        licence = policy.declared[name]
    if not allowed(licence, policy.shipped):
        return None, [f"{label}: licence {shown(licence or says or 'missing')} is not allowed"]
    return licence, []


def named(name: str, text: str) -> bool:
    """Tell whether the copyright file names a package, as a whole word.

    Args:
        name: Normalised package name, such as ``typing-extensions``.
        text: The copyright file.

    Returns:
        bool: True when the name, or its import form with underscores, appears.

    Raises:
        None
    """
    forms = {re.escape(name), re.escape(name.replace("-", "_"))}
    return re.search(rf"(?<![\w-])(?:{'|'.join(forms)})(?![\w-])", text, re.IGNORECASE) is not None
