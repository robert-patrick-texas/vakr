# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""List the Python runtime a release ships: CPython and the libraries linked into it (SEC-017).

A build that bundles its own interpreter also ships the libraries inside
it, such as OpenSSL and SQLite. No package manager installed them, so no
lockfile names them, and a scan of the lockfiles misses a flaw in one. The
interpreter itself records which libraries each of its modules links, and
most of those modules state a version. This module asks the interpreter that
runs the tool, so run it with the one the release ships. A library that it
does not know stops the build. Each component gets a package URL, and a CPE
where the National Vulnerability Database (NVD) has a name for the project:
scanners match a library that no package manager installed by its CPE.

Dependencies:
    importlib, platform, sys, sysconfig: The running interpreter, its
        modules, and the flags it was built with.
    sbom_bom: The CycloneDX form of a licence.
    sbom_licenses: The copyright file's check, and the error for a library
        that is not known or states no version of its own.

Safety:
    Read-only: it imports modules of the standard library and reads their
    version attributes. A library with no version gets no CPE, because a
    scanner reads such a CPE as every version there ever was.

Example:
    >>> identifiers("zlib", "1.3")
    {'purl': 'pkg:generic/zlib@1.3', 'cpe': 'cpe:2.3:a:zlib:zlib:1.3:*:*:*:*:*:*:*'}
"""

import importlib
import importlib.util
import platform
import re
import sys
import sysconfig
from collections.abc import Iterable, Mapping
from typing import Any

from sbom_bom import licence_entry
from sbom_licenses import PolicyError, named, shown

STATED = {
    "expat": ("pyexpat", "EXPAT_VERSION"),
    "mpdecimal": ("_decimal", "__libmpdec_version__"),
    "ncurses": ("curses", "ncurses_version"),
    "openssl": ("ssl", "OPENSSL_VERSION"),
    "pip": ("ensurepip", "version"),
    "sqlite": ("sqlite3", "sqlite_version"),
    "zlib": ("zlib", "ZLIB_RUNTIME_VERSION"),
    "zstd": ("compression.zstd", "zstd_version"),
}
"""Each library whose version a module states: the module, and its attribute.

``_decimal`` and not ``decimal``: the plain Python form of ``decimal`` states a version too.
"""
LINKED = {
    "bz2": "bzip2",
    "crypto": "openssl",
    "db": "berkeley-db",
    "edit": "libedit",
    "expat": "expat",
    "ffi": "libffi",
    "gdbm": "gdbm",
    "gdbm_compat": "gdbm",
    "lzma": "xz",
    "mpdec": "mpdecimal",
    "ncursesw": "ncurses",
    "panelw": "ncurses",
    "readline": "readline",
    "sqlite3": "sqlite",
    "ssl": "openssl",
    "uuid": "libuuid",
    "z": "zlib",
    "zstd": "zstd",
}
"""The library behind each name the interpreter's build gave the linker, such as ``-lbz2``."""
HOST = frozenset({"dl", "m", "pthread", "rt", "util"})
"""Linker names of the host's own C library, which no release ships."""
CPE = {
    "cpython": "python:python",
    "expat": "libexpat_project:libexpat",
    "ncurses": "gnu:ncurses",
    "openssl": "openssl:openssl",
    "sqlite": "sqlite:sqlite",
    "zlib": "zlib:zlib",
    "zstd": "facebook:zstandard",
}
"""The vendor and product NVD files each project under. NVD has none for mpdecimal."""


def libraries() -> dict[str, str | None]:
    """Ask the running interpreter which libraries it holds.

    Args:
        None

    Returns:
        dict[str, str | None]: The interpreter first, then each library by
        name, to its version, or None where the interpreter states none.

    Raises:
        PolicyError: If a module links a library that is not known, or no
            longer states its library's version.
    """
    found: dict[str, str | None] = dict.fromkeys(_linked())
    for name, (module, attribute) in STATED.items():
        try:
            holder = importlib.import_module(module)
        except ModuleNotFoundError:
            continue  # this build of Python leaves the module out
        found[name] = _version(name, getattr(holder, attribute, None))
    return {
        sys.implementation.name: platform.python_version(),
        **{name: found[name] for name in sorted(found)},
    }


def _version(name: str, value: Any) -> str:
    """Return the version in what a module states.

    Args:
        name: The library.
        value: A text such as ``expat_2.4.1``, a function that returns one,
            or a tuple of numbers with a patch date last, as curses has.

    Returns:
        str: The version alone, such as ``2.4.1``.

    Raises:
        PolicyError: If the value is no version, or that of another project
            that stands in for the library, such as LibreSSL or zlib-ng.
    """
    text = value() if callable(value) else value
    if isinstance(text, tuple):
        text = ".".join(map(str, text[:2]))
    match = re.fullmatch(rf"(?:{name}[ _])?(\d+(?:\.\d+)+[a-z]?)(?: .*)?", str(text), re.IGNORECASE)
    if match is None:
        raise PolicyError(f"{name}: the interpreter states {shown(str(text))}, not its version")
    return match[1]


def _linked() -> set[str]:
    """Name each library that a module of the interpreter links.

    Python records the linker flags of each module it was built with, and
    of the interpreter itself. A module that this copy lacks is passed over.

    Args:
        None

    Returns:
        set[str]: The libraries' names. For ``_tkinter`` these are Tcl and Tk
        alone, not the X11 and font libraries under them.

    Raises:
        PolicyError: If a module links a library that ``LINKED`` does not
            name, or the interpreter has no record of its modules' flags.
    """
    build = sysconfig.get_config_vars()
    keys = [re.fullmatch(r"MODULE_(\w+)_LDFLAGS", key) for key in build]
    flags = {key[1].lower(): str(build[key[0]]) for key in keys if key}
    if not flags:
        raise PolicyError("the interpreter has no record of the libraries its modules link")
    flags = {name: text for name, text in flags.items() if importlib.util.find_spec(name)}
    names = {"tcl", "tk"} if flags.pop("_tkinter", None) is not None else set()
    flags |= {key: str(build.get(key, "")) for key in ("LIBS", "MODLIBS", "SYSLIBS")}
    for name, text in flags.items():
        for linked in sorted({f[2:] for f in text.split() if f.startswith("-l")} - HOST):
            if linked not in LINKED:
                raise PolicyError(f"{shown(linked)}: a library that {name} links, and this tool "
                                  "does not know; add it to LINKED")  # fmt: skip
            names.add(LINKED[linked])
    return names


def check_runtime(
    parts: Iterable[str], licences: Mapping[str, str], copyright_text: str | None
) -> list[str]:
    """Hold a bundled interpreter's parts to the allow list's own table for them.

    Args:
        parts: The interpreter and each library it states.
        licences: The allow list file's ``runtime`` table.
        copyright_text: The copyright file, which must name each part; None
            skips that check.

    Returns:
        list[str]: One sentence per problem: a part with no licence entry, an
        entry for a part the interpreter does not state, or one not named.

    Raises:
        None
    """
    names = set(parts)
    problems = [f"{name}: in the runtime, with no licence in the allow list's runtime table"
                for name in sorted(names - licences.keys())]  # fmt: skip
    problems += [f"{name}: has a runtime licence, but the runtime does not state it"
                 for name in sorted(licences.keys() - names)]  # fmt: skip
    if copyright_text is not None:
        problems += [f"{name}: in the runtime but not named in the copyright file"
                     for name in sorted(names) if not named(name, copyright_text)]  # fmt: skip
    return problems


def identifiers(name: str, version: str | None) -> dict[str, str]:
    """Return what a scanner matches a component by.

    Args:
        name: The component.
        version: Its version, or None.

    Returns:
        dict[str, str]: Its ``purl``, and its ``cpe`` when it has a version
        and NVD has a name for it.

    Raises:
        None
    """
    kind = "pypi" if name == "pip" else "generic"
    found = {"purl": f"pkg:{kind}/{name}" + (f"@{version}" if version else "")}
    if version and name in CPE:
        found["cpe"] = f"cpe:2.3:a:{CPE[name]}:{version}:*:*:*:*:*:*:*"
    return found


def components(
    found: Mapping[str, str | None], licences: Mapping[str, str]
) -> list[dict[str, Any]]:
    """Return the runtime as CycloneDX components, the interpreter first.

    Args:
        found: What ``libraries`` returned.
        licences: Each one's licence.

    Returns:
        list[dict[str, Any]]: One component for each. The interpreter is an
        ``application``: scanners pass over CycloneDX's ``platform`` type.

    Raises:
        KeyError: If a library has no licence; the licence check comes first.
    """
    parts = []
    for index, (name, version) in enumerate(found.items()):
        ids = identifiers(name, version)
        parts.append(
            {"type": "library" if index else "application", "bom-ref": ids["purl"], "name": name}
            | ({"version": version} if version else {})
            | {"licenses": licence_entry(licences[name]), **ids}
        )
    return parts
