# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Join the Python and npm CycloneDX SBOMs into the one SBOM of a release (SEC-017, QG-011).

A release ships Python packages in its virtual environment, npm packages
inside its web UI's built files, and often its own interpreter
(``sbom_runtime``). ``uv export --format cyclonedx1.5`` and
``npm sbom --sbom-format cyclonedx`` each describe one side; this module
keeps the npm packages the build really bundles, adds each Python
package's licence (uv's export carries none), and writes one document with
the release as its root component. Its date comes from
``SOURCE_DATE_EPOCH`` and its serial number from the release and that
date, so two builds of one commit write the same file.

Dependencies:
    uuid, datetime: The serial number and the date.
    sbom_licenses: Bounded input reads and the shown form of untrusted text.

Safety:
    Every input is read with the size bound of ``sbom_licenses.read_text``,
    and each holds at most ``COMPONENT_LIMIT`` components and as many
    dependency entries. A string that looks like a local path stops the
    build, so the SBOM never names a folder of the build host.

Example:
    >>> licence_entry("Apache-2.0 OR BSD-3-Clause")
    [{'expression': 'Apache-2.0 OR BSD-3-Clause'}]
"""

import re
import uuid
from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sbom_licenses import PolicyError, read_json, shown

COMPONENT_LIMIT = 10_000
"""Most components, and most dependency entries, one input SBOM may hold (E.52)."""
LOCAL = re.compile(
    r"(?:^|[\s=?&,;(\"'])(?:/(?=\S)|~/|[A-Za-z]:\\)|\bfile:(?=[/.~\\])", re.IGNORECASE
)
"""A local file anywhere in a string: an absolute, home or Windows path, or a file: URL.

A path counts at the start or after a space or a separator of a URL's query,
so it is found inside a purl qualifier or a description, while the slashes
of a URL or a purl, and words such as "and/or" or "a file: text", are not."""


def read_bom(path: Path) -> dict[str, Any]:
    """Read one CycloneDX JSON document.

    Args:
        path: The file; ``-`` reads standard input.

    Returns:
        dict[str, Any]: The document.

    Raises:
        PolicyError: If it cannot be read, is not CycloneDX JSON, or holds
            more than ``COMPONENT_LIMIT`` components or dependencies.
    """
    bom = read_json(path)
    if not isinstance(bom, dict) or bom.get("bomFormat") != "CycloneDX":
        raise PolicyError(f"{path}: not a CycloneDX document")
    for key in ("components", "dependencies"):
        items = bom.get(key, [])
        if not isinstance(items, list) or len(items) > COMPONENT_LIMIT:
            raise PolicyError(f"{path}: {key} must be a list of at most {COMPONENT_LIMIT}")
        if not all(isinstance(item, dict) for item in items):
            raise PolicyError(f"{path}: each of its {key} must be an object")
    meta = bom.get("metadata", {})
    if not isinstance(meta, dict) or not isinstance(meta.get("component", {}), dict):
        raise PolicyError(f"{path}: metadata and its component must be objects")
    tools = meta.get("tools", [])
    if not isinstance(tools.get("components", []) if isinstance(tools, dict) else tools, list):
        raise PolicyError(f"{path}: metadata.tools must be a list or hold a components list")
    for entry in bom.get("dependencies", []):
        on = entry.get("dependsOn", [])
        if (
            not isinstance(entry.get("ref"), str)
            or not isinstance(on, list)
            or not all(isinstance(r, str) for r in on)
        ):
            raise PolicyError(f"{path}: each dependency needs a ref and a dependsOn list of refs")
    return bom


def read_bundled(path: Path) -> list[str]:
    """Read the names of the npm packages a build ships.

    Args:
        path: JSON whose ``bundled`` key lists package names.

    Returns:
        list[str]: The names.

    Raises:
        PolicyError: If the file cannot be read or holds no such list.
    """
    names = read_json(path)
    names = names.get("bundled") if isinstance(names, dict) else None
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise PolicyError(f'{path}: needs a "bundled" list of package names')
    return names


def packages(bom: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Return the name and version of each component.

    Args:
        bom: A CycloneDX document.

    Returns:
        list[tuple[str, str]]: ``(name, version)``, in document order.

    Raises:
        None
    """
    return [(str(c.get("name", "")), str(c.get("version", ""))) for c in bom.get("components", [])]


def licence_entry(expression: str) -> list[dict[str, Any]]:
    """Return the CycloneDX ``licenses`` value for an SPDX expression.

    Args:
        expression: One SPDX identifier or an expression.

    Returns:
        list[dict[str, Any]]: The ``id`` form for one identifier, else the
        ``expression`` form.

    Raises:
        None
    """
    if len(expression.split()) == 1 and "(" not in expression:
        return [{"license": {"id": expression}}]
    return [{"expression": expression}]


def merge(
    python: Mapping[str, Any],
    npm: Mapping[str, Any],
    bundled: Iterable[str],
    licences: Mapping[str, str],
    root: Mapping[str, str],
    runtime: Sequence[Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Build the release's SBOM from the Python and npm documents, and the runtime's parts.

    Args:
        python: uv's export of the shipped Python packages.
        npm: npm's SBOM of the web UI's locked packages.
        bundled: Names of the npm packages the build ships; others are left out.
        licences: Each Python package's licence, from the licence check.
        root: The release: ``name``, ``version``, ``license``, and ``epoch``.
        runtime: The bundled interpreter's component, then one for each of its
            libraries; empty for a release that bundles none.

    Returns:
        dict[str, Any]: The CycloneDX document. The release depends on the
        interpreter, and the interpreter on its libraries.

    Raises:
        PolicyError: If the two documents differ in spec version, a
            reference appears in both, or npm's lacks a bundled package.
    """
    if python.get("specVersion") != npm.get("specVersion"):
        raise PolicyError("the Python and npm SBOMs have different CycloneDX versions")
    ref = f"{root['name']}@{root['version']}"
    components = _components(python, npm, set(bundled), licences)
    keep = {ref, *(str(c.get("bom-ref")) for c in components)}
    deps = _dependencies(python, ref, keep)
    for key, on in _dependencies(npm, ref, keep).items():
        deps[key] = sorted({*deps.get(key, []), *on})
    if runtime:
        interpreter, *held = (str(part["bom-ref"]) for part in runtime)
        deps[ref] = sorted({*deps.get(ref, []), interpreter})
        deps[interpreter] = sorted(held)
    epoch = int(root["epoch"])
    return {
        "bomFormat": "CycloneDX",
        "specVersion": python.get("specVersion"),
        "serialNumber": f"urn:uuid:{uuid.uuid5(uuid.NAMESPACE_URL, f'{ref}@{epoch}')}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "tools": [*_tools(python), *_tools(npm)],
            "component": {
                **{"type": "application", "bom-ref": ref, "name": root["name"]},
                **{"version": root["version"], "licenses": licence_entry(root["license"])},
            },
        },
        "components": [*components, *runtime],
        "dependencies": [{"ref": key, "dependsOn": on} for key, on in deps.items()],
    }


def _components(
    python: Mapping[str, Any],
    npm: Mapping[str, Any],
    bundled: set[str],
    licences: Mapping[str, str],
) -> list[dict[str, Any]]:
    """Return the Python components, each with its licence, then the bundled npm ones.

    Args:
        python: uv's export of the shipped Python packages.
        npm: npm's SBOM of the web UI's locked packages.
        bundled: Names of the npm packages the build ships.
        licences: Each Python package's licence, from the licence check.

    Returns:
        list[dict[str, Any]]: The components, each ``bom-ref`` once.

    Raises:
        PolicyError: If npm's SBOM lacks a bundled package, or a reference appears in both.
    """
    web = [c for c in npm.get("components", []) if c.get("name") in bundled]
    if absent := bundled - {c.get("name") for c in web}:
        raise PolicyError(f"npm's SBOM lacks bundled packages: {shown(', '.join(sorted(absent)))}")
    py = [
        {**c, "licenses": licence_entry(licences[c["name"]])} if c.get("name") in licences else c
        for c in python.get("components", [])
    ]
    refs = [str(c.get("bom-ref")) for c in (*py, *web)]
    if len(set(refs)) != len(refs):
        raise PolicyError("the Python and npm SBOMs share a bom-ref")
    return [*py, *web]


def _dependencies(bom: Mapping[str, Any], ref: str, keep: set[str]) -> dict[str, list[str]]:
    """Return a document's dependency graph, its root renamed and only kept references.

    Args:
        bom: A CycloneDX document.
        ref: The release's root reference, which replaces the document's own root.
        keep: References the joined document holds.

    Returns:
        dict[str, list[str]]: Each kept reference to its kept dependencies, sorted.

    Raises:
        None
    """
    own = bom.get("metadata", {}).get("component", {}).get("bom-ref")
    graph: dict[str, list[str]] = {}
    for entry in bom.get("dependencies", []):
        key = ref if entry.get("ref") == own else entry.get("ref")
        if key in keep:
            on = (ref if r == own else r for r in entry.get("dependsOn", []))
            graph[key] = sorted({r for r in on if r in keep})
    return graph


def _tools(bom: Mapping[str, Any]) -> list[Any]:
    """Return the tools that wrote a document, from either CycloneDX form.

    Args:
        bom: A CycloneDX document.

    Returns:
        list[Any]: The tool entries.

    Raises:
        None
    """
    tools = bom.get("metadata", {}).get("tools", [])
    return list(tools if isinstance(tools, list) else tools.get("components", []))


def local_paths(value: Any) -> list[str]:
    """Find every string in a document that names a local file.

    Args:
        value: A CycloneDX document or any part of it.

    Returns:
        list[str]: The strings found, each fit for a message.

    Raises:
        None
    """
    if isinstance(value, str):
        return [shown(value)] if LOCAL.search(value) else []
    items = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
    return [found for item in items for found in local_paths(item)]
