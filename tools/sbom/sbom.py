#!/usr/bin/env python3
# /// script
# requires-python = ">=3.15"
# dependencies = []
#
# # ty checks a PEP 723 script in its own environment; this lets it resolve
# # the sibling sbom_* modules, as Python does when running the script.
# [tool.ty.environment]
# extra-paths = ["."]
# ///
# Copyright 2026 Robert Patrick
# SPDX-License-Identifier: Apache-2.0
"""Check the licences of the shipped Python packages, and write a release's SBOM (QG-008, SEC-017).

``check`` holds each Python package a build ships to the allow list and
to the copyright file; ``make check`` runs it on every change. ``build``
runs the same check in the package build, then joins uv's and npm's
CycloneDX SBOMs into the one SBOM the release publishes beside its package.
With ``--runtime`` it adds the interpreter and the libraries linked into it.
Both read the licences from the metadata of the Python environment that
runs the tool, so run it with that environment's interpreter: ``uv run
python`` for the development environment, the venv's own ``python3`` in a
package build. Every project value comes from the command line
(blueprint section 29).

Dependencies:
    argparse, json, os: The command line, the output, and
        ``SOURCE_DATE_EPOCH``.
    sbom_licenses, sbom_bom, sbom_runtime: The licence check, the CycloneDX
        join, and the interpreter's own parts.

Safety:
    Reads only the files it is given, each bounded in size; writes only
    ``--output``. Exit 0 when every package passes, 1 on a licence or
    copyright problem or a local path in the SBOM, 2 on an unreadable or
    malformed input.

Example:
    $ uv export --frozen --no-dev --format cyclonedx1.5 -o bom.json
    $ uv run python tools/sbom/sbom.py check --python-bom bom.json --policy licenses.json
    sbom: 30 Python packages: each licence allowed
"""

import argparse
import json
import os
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from sbom_bom import local_paths, merge, packages, read_bom, read_bundled
from sbom_licenses import PolicyError, check_packages, load_policy, read_text
from sbom_runtime import check_runtime, components, libraries


def run(args: argparse.Namespace) -> int:
    """Run ``check`` or ``build``.

    Args:
        args: The parsed command line.

    Returns:
        int: 0 when every package passes, 1 on a problem.

    Raises:
        PolicyError: If an input cannot be read or is malformed.
    """
    python = read_bom(args.python_bom)
    copyright_text = read_text(args.copyright) if args.copyright else None
    found, policy = packages(python), load_policy(args.policy)
    licences, problems = check_packages(found, policy, copyright_text)
    build = args.command == "build"
    # ``check`` runs before a package exists: it can only hold the table to the copyright file.
    parts = libraries() if build and args.runtime else dict.fromkeys(policy.runtime)
    problems += check_runtime(parts, policy.runtime, copyright_text)
    if build and not problems:
        bundled = read_bundled(args.npm_bundled)
        epoch = os.environ.get("SOURCE_DATE_EPOCH") or str(int(time.time()))
        root = {"name": args.name, "version": args.version, "license": args.license}
        runtime = components(parts, policy.runtime) if args.runtime else []
        npm = read_bom(args.npm_bom)
        bom = merge(python, npm, bundled, licences, {**root, "epoch": epoch}, runtime)
        problems = [f"names a local path: {path}" for path in local_paths(bom)]
        if not problems:
            args.output.write_text(json.dumps(bom, indent=2) + "\n", encoding="utf-8")
            print(f"sbom: {args.output.name}: {len(bom['components'])} components")
    if problems:
        print(f"sbom: {len(problems)} problem(s):\n  " + "\n  ".join(problems), file=sys.stderr)
        return 1
    named = " and named in the copyright file" if copyright_text is not None else ""
    print(f"sbom: {len(found)} Python packages: each licence allowed{named}")
    return 0


def parser() -> argparse.ArgumentParser:
    """Build the command-line parser.

    Args:
        None

    Returns:
        argparse.ArgumentParser: The parser, with the ``check`` and ``build`` commands.

    Raises:
        None
    """
    top = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = top.add_subparsers(dest="command", required=True)
    for name in ("check", "build"):
        sub = commands.add_parser(name)
        sub.add_argument("--python-bom", type=Path, required=True, help="uv's export; - is stdin")
        sub.add_argument("--policy", type=Path, required=True, help="the allow list file")
        sub.add_argument("--copyright", type=Path, help="a file that must name each package")
    build = commands.choices["build"]
    build.add_argument("--npm-bom", type=Path, required=True, help="npm sbom's output")
    build.add_argument("--npm-bundled", type=Path, required=True, help='JSON with a "bundled" list')
    build.add_argument(
        "--runtime",
        action="store_true",
        help="also list the interpreter that runs this tool, and its libraries",
    )
    build.add_argument("--name", required=True, help="the release's name")
    build.add_argument("--version", required=True, help="the release's version")
    build.add_argument("--license", required=True, help="the release's own SPDX licence")
    build.add_argument("--output", type=Path, required=True, help="the SBOM to write")
    return top


def main(argv: Sequence[str] | None = None) -> int:
    """Parse the command line and run it.

    Args:
        argv: Arguments without the program name; None means ``sys.argv``.

    Returns:
        int: 0 on success, 1 on a problem, 2 on a bad input.

    Raises:
        SystemExit: Raised by argparse for ``--help`` and usage errors.
    """
    args = parser().parse_args(argv)
    try:
        return run(args)
    except (PolicyError, OSError, ValueError) as exc:
        print(f"sbom: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
