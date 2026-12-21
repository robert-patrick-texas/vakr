# sbom

Checks the licence of every Python package a build ships, and writes the release's SBOM. It is a portable scaffolding tool (blueprint section 29): every project value comes from the command line, and it uses the Python standard library only. vakr runs `check` in `make check` (`make licenses`, QG-008) and `build` in its package build (SEC-017, QG-011).

## Usage

The tool reads each package's licence from the metadata of the Python environment that runs it. Run it with that environment's interpreter: `uv run python` for the development environment, the virtual environment's own `python3` in a package build.

```sh
uv export --frozen --no-dev --format cyclonedx1.5 \
    | uv run python tools/sbom/sbom.py check --python-bom - --policy licenses.json --copyright copyright

npm sbom --package-lock-only --sbom-format cyclonedx > web.cdx.json
venv/bin/python3 tools/sbom/sbom.py build --python-bom python.cdx.json --policy licenses.json \
    --copyright copyright --npm-bom web.cdx.json --npm-bundled web-build.json \
    --name app --version 1.4.0 --license Apache-2.0 --output app-sbom.cdx.json
```

| Option | Meaning |
|---|---|
| `--python-bom FILE` | uv's CycloneDX export of the Python packages the build ships; `-` reads standard input |
| `--policy FILE` | The allow list (below) |
| `--copyright FILE` | Optional. A file that must name each package as a whole word, by its name or its import form (`typing_extensions` for `typing-extensions`), such as a Debian copyright file |
| `--npm-bom FILE` | `build` only. npm's CycloneDX SBOM of the web packages |
| `--npm-bundled FILE` | `build` only. JSON whose `bundled` list names the npm packages the build ships; npm's other packages (build and test tools) are left out |
| `--name`, `--version`, `--license` | `build` only. The release: the SBOM's root component, and its own SPDX licence |
| `--output FILE` | `build` only. The SBOM to write |

Exit status: 0 when every package passes, 1 on a licence or copyright problem (or a local path in the SBOM, which `build` then does not write), and 2 for an input that cannot be read or is malformed.

## The licence check

Each package's licence comes from, in order: its `License-Expression` (PEP 639); a one-line `License` field of at most 200 characters, when it is an SPDX expression (free text such as `MIT License` gives way to the next source); its one `License ::` classifier, when that names one SPDX licence (`BSD License` names none); or the allow list's `declared` entry. It must pass the `shipped` list. Every term on the list passes; so does a choice (`OR` only) with one term on the list. An `AND` with a term off the list fails, and so does `WITH`: a person decides those. vakr's npm check (`web/scripts/check-licenses.js`) applies the same rule to the same file. The tests of both run the cases in `expression-cases.json`, so the two rules can't drift apart.

Each problem is one line that names the package: a licence not allowed, or none at all; a package that is not installed where the tool runs; a `declared` entry for a package whose metadata now says something else than the entry records, or for one not shipped; a package the copyright file does not name. Text from metadata is cut at 100 characters and shown printable.

## The allow list

```json
{
  "shipped": ["Apache-2.0", "BSD-3-Clause", "MIT"],
  "tools": ["MPL-2.0"],
  "declared": {"some-package": "BSD-2-Clause"}
}
```

`shipped` holds the licences a shipped package may carry. `declared` gives the licence of a package whose metadata names none it can read, read from its licence file by a person. When the metadata says something in words that are no SPDX expression, such as `License: BSD`, the entry records them: `{"licence": "BSD-3-Clause", "metadata": "BSD"}`. An entry holds only while the metadata says what it records, or nothing for a plain licence, so a later change is seen. The tool reads only these two keys, so the file can hold others: vakr's npm check reads `tools`, the licences also allowed for build and test tools, which are never shipped.

## The SBOM

`build` runs the check first and writes nothing when it fails. The SBOM is CycloneDX JSON, in the spec version uv and npm wrote (both must agree). Its root component is the release. Its components are uv's, each with the licence the check found, then npm's packages that `--npm-bundled` names. The dependency graph keeps only those, under the release. The date is `SOURCE_DATE_EPOCH` when it is set, and the serial number follows from the release and that date, so two builds of one commit write the same file. A string that looks like a local path (`/...`, `~/...`, `C:\...`, `file:`) stops the build.

Bounds: each input file at most 32 MiB, each input SBOM at most 10,000 components and 10,000 dependency entries.

## Files and tests

| File | Purpose |
|---|---|
| `sbom.py` | Entry point: `check` and `build` |
| `sbom_licenses.py` | The allow list, each package's licence, and the problems |
| `sbom_metadata.py` | What a package's metadata states as an SPDX expression, and what it says in any words |
| `sbom_spdx.py` | The expression rule: only licence IDs joined by `AND` or `OR` can pass |
| `sbom_bom.py` | Reading, joining, and checking CycloneDX documents |
| `expression-cases.json` | Cases of the expression rule; the tests of this tool and of vakr's npm check read it |

`uv run pytest tools/sbom` runs the tests. They need no network: the documents are written under a temporary folder, and the metadata is made up, except one package of the test environment (tomlkit).

To reuse the tool in another project, copy this folder.
