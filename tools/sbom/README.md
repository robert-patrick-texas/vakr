# sbom

Checks the licence of every Python package a build ships, and writes the release's SBOM, with the bundled interpreter and its libraries. It is a portable scaffolding tool (blueprint section 29): every project value comes from the command line, and it uses the Python standard library only. vakr runs `check` in `make check` (`make licenses`, QG-008) and `build` in its package build (SEC-017, QG-011).

## Usage

The tool reads each package's licence from the metadata of the Python environment that runs it. Run it with that environment's interpreter: `uv run python` for the development environment, the virtual environment's own `python3` in a package build.

```sh
uv export --frozen --no-dev --format cyclonedx1.5 \
    | uv run python tools/sbom/sbom.py check --python-bom - --policy licenses.json --copyright copyright

npm sbom --package-lock-only --sbom-format cyclonedx > web.cdx.json
venv/bin/python3 tools/sbom/sbom.py build --python-bom python.cdx.json --policy licenses.json \
    --copyright copyright --npm-bom web.cdx.json --npm-bundled web-build.json \
    --runtime --name app --version 1.4.0 --license Apache-2.0 --output app-sbom.cdx.json
```

| Option | Meaning |
|---|---|
| `--python-bom FILE` | uv's CycloneDX export of the Python packages the build ships; `-` reads standard input |
| `--policy FILE` | The allow list (below) |
| `--copyright FILE` | Optional. A file that must name each package as a whole word, by its name or its import form (`typing_extensions` for `typing-extensions`), such as a Debian copyright file |
| `--npm-bom FILE` | `build` only. npm's CycloneDX SBOM of the web packages |
| `--npm-bundled FILE` | `build` only. JSON whose `bundled` list names the npm packages the build ships; npm's other packages (build and test tools) are left out |
| `--runtime` | `build` only. Also list the interpreter that runs the tool, and the libraries linked into it. Use it when the release bundles that interpreter |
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
  "declared": {"some-package": "BSD-2-Clause"},
  "runtime": {"cpython": "Python-2.0.1", "openssl": "Apache-2.0", "zlib": "Zlib"}
}
```

`shipped` holds the licences a shipped package may carry. `declared` gives the licence of a package whose metadata names none it can read, read from its licence file by a person. When the metadata says something in words that are no SPDX expression, such as `License: BSD`, the entry records them: `{"licence": "BSD-3-Clause", "metadata": "BSD"}`. An entry holds only while the metadata says what it records, or nothing for a plain licence, so a later change is seen. `runtime` gives the licence of the bundled interpreter and of each library in it, read by a person in that project's own files. It is a table of its own, so a licence there does not pass for a package. The tool reads only these three keys, so the file can hold others: vakr's npm check reads `tools`, the licences also allowed for build and test tools, which are never shipped.

## The SBOM

`build` runs the check first and writes nothing when it fails. The SBOM is CycloneDX JSON, in the spec version uv and npm wrote (both must agree). Its root component is the release. Its components are uv's, each with the licence the check found, then npm's packages that `--npm-bundled` names, then with `--runtime` the interpreter and its libraries. The dependency graph keeps only those, under the release. The date is `SOURCE_DATE_EPOCH` when it is set, and the serial number follows from the release and that date, so two builds of one commit write the same file. A string that looks like a local path (`/...`, `~/...`, `C:\...`, `file:`) stops the build.

Bounds: each input file at most 32 MiB, each input SBOM at most 10,000 components and 10,000 dependency entries.

## The bundled interpreter

No package manager installed OpenSSL, SQLite and the other libraries inside a bundled Python, so no lockfile names them. With `--runtime`, the tool asks the interpreter that runs it.

- **The libraries** come from the linker flags that Python records for each of its modules (`MODULE_*_LDFLAGS` in `sysconfig`), and for itself. A module that the interpreter lacks does not count. The tool passes over the host's own C library. For `_tkinter` it lists Tcl and Tk, not the X11 and font libraries under them.
- **A new library** that the tool does not know stops the build, with its name. Add it to `LINKED` in `sbom_runtime.py`, and to `STATED` when a module states its version.
- **A version** comes from the module that states one: CPython, expat, mpdecimal, ncurses, OpenSSL, the pip that `ensurepip` carries, SQLite, zlib and zstd. A module that states none, or names another project such as LibreSSL or zlib-ng, stops the build.
- **A name alone** is listed for a library whose module states no version, such as bzip2, libffi and xz.
- **Identifiers:** each has a package URL, such as `pkg:generic/zlib@1.3`. One with a version also has its CPE, where the National Vulnerability Database has a name for the project. Scanners match such a library by its CPE. One without a version has no CPE, because a scanner would read it as every version.
- **Licences:** each needs an entry in `runtime`, and its name in the `--copyright` file. The build stops on a library with no entry, and on an entry with no library. `check` can't see the interpreter that ships, so it checks only that the copyright file names each entry.

## Files and tests

| File | Purpose |
|---|---|
| `sbom.py` | Entry point: `check` and `build` |
| `sbom_licenses.py` | The allow list, each package's licence, and the problems |
| `sbom_metadata.py` | What a package's metadata states as an SPDX expression, and what it says in any words |
| `sbom_spdx.py` | The expression rule: only licence IDs joined by `AND` or `OR` can pass |
| `sbom_bom.py` | Reading, joining, and checking CycloneDX documents |
| `sbom_runtime.py` | The bundled interpreter and its libraries: versions, identifiers, and licence entries |
| `expression-cases.json` | Cases of the expression rule; the tests of this tool and of vakr's npm check read it |

`uv run pytest tools/sbom` runs the tests. They need no network: the documents are written under a temporary folder, and the metadata is made up, except one package of the test environment (tomlkit) and what the interpreter that runs them says of itself.

To reuse the tool in another project, copy this folder.
