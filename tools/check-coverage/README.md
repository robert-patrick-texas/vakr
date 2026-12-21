# check-coverage

A small, portable gate that fails when a critical module's branch coverage drops under a floor.

A project's coverage total can stay high while the few modules that matter most lose their tests. check-coverage reads the coverage data that your test run already wrote, through coverage.py's own JSON report. It judges each listed module alone, by its branch figure: covered branches over all branches. coverage.py's own figure mixes lines and branches, so a module can look covered while half its branches never ran.

It uses only the standard library and runs `python -m coverage` with the interpreter that runs it, so run it in the environment whose coverage.py wrote the data. It never runs the tests.

## Usage

```sh
# After a test run with branch coverage, such as pytest --cov with branch = true
uv run python tools/check-coverage/check_coverage.py

# Read the table from another file
uv run python tools/check-coverage/check_coverage.py --config ci/coverage.toml
```

coverage.py finds the data file as it always does: `COVERAGE_FILE`, its own configuration, or `.coverage` in the current directory. Module paths are relative to the current directory.

Each module under the floor is one line, then a summary:

```text
src/pkg/rates.py: branch coverage 12/14 (85.7%), under 95%
check-coverage: 1 of 6 critical modules under 95% branch coverage
```

| Exit status | Meaning |
|---|---|
| 0 | Every module meets the floor. |
| 1 | A module is under the floor, or the data does not hold it (moved, renamed, or never run). |
| 2 | The configuration is missing or invalid, coverage.py failed (for example with no data file), or the data was measured without branches. |

A module with no branches has nothing to miss, and passes. A module that the data does not hold fails, so a move or a rename can't drop it from the gate.

## Configuration

Both keys are required:

```toml
[tool.check-coverage]
fail-under = 95                     # the lowest branch coverage allowed, in percent
modules = ["src/pkg/rates.py"]      # files, relative to the project root
```

Unknown keys and wrongly typed values are errors, so a typo can't weaken the gate. A path may not hold a comma, because coverage.py's `--include` list would split it.

## Tests

```sh
uv run pytest tools/check-coverage
```
