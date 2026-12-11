# testrun

A small, portable test runner: it runs pytest on as many workers as the host has free, and between releases it runs fewer tests when only a tool, a document or a test file changed.

- **Load-aware workers.** It samples the host's CPU use for a second and reads the free memory. It starts one pytest-xdist worker per idle CPU, rounded to a whole CPU, as far as the free memory and a cap allow. A cgroup v2 CPU quota or memory limit (`cpu.max`, `memory.max`), as in a container, narrows both. When fewer workers than the minimum are free (or fewer than all CPUs, on a host with fewer CPUs than the minimum), the host is busy.
- **Only a small host waits.** A busy host with `small-host-cpus` CPUs or fewer checks again every poll period, and after the longest wait it starts anyway with what is free, at least one worker. The wait keeps a run from overloading a small host and making its tests flaky. A busy host with more CPUs starts that way at once: it never waits. The CPUs that count are the ones the process may use: its CPU affinity (`taskset`, a cpuset), narrowed by a cgroup CPU quota. So a container with a 4-CPU quota on a 64-CPU host is a small host: the run can use only 4 CPUs, and they overload as easily as a small host's.
- **Fast exit.** testrun loads its pytest plugin, `testrun_plugin`, into every run. Each pytest process then exits without the garbage collection Python runs at exit: on a large suite that took each worker more than a second, and the run waits for the slowest worker.
- **Changed-area runs.** With `--changed`, it asks git which files changed since a base ref. A change to a tool, a document or a test file selects the test files that cover it; any other change runs every test.

It needs Python 3.15, pytest and pytest-xdist in the project's environment, git for `--changed`, and Linux (`/proc`) for the load check. The folder of the config file must be the repository's top folder. It never imports the code it maps: it reads Python files with `ast`.

## Usage

```sh
# Every test, on as many workers as are free; arguments after -- go to pytest
uv run python tools/testrun/testrun.py -- --cov --cov-fail-under=90

# Only the tests for the files changed since the configured base ref
uv run python tools/testrun/testrun.py --changed

# Compare with another ref (HEAD: uncommitted changes only), or fix the worker count
uv run python tools/testrun/testrun.py --changed --base HEAD
uv run python tools/testrun/testrun.py --workers 4

# Only measure: print the worker count a run would start, and run no test
uv run python tools/testrun/testrun.py --print-workers
```

`--print-workers` lets a caller measure the host before it starts other work beside the tests, which would make the host look busy. It writes the count alone on stdout; the `testrun:` lines go to stderr. A caller then passes the count back with `--workers`.

Each decision is one line on stderr, then pytest's own output follows:

```text
testrun: changed files: 3; test files selected: 12
testrun: host busy (0.8 of 4 CPUs idle, 12 GiB memory free); checking again in 15 s
testrun: 3 workers (3.4 of 4 CPUs idle, 12 GiB memory free)
testrun: host busy; more than 8 CPUs, so no wait; starting anyway with 1 worker (1.4 of 64 CPUs idle, 370 GiB memory free)
```

| Exit status | Meaning |
|---|---|
| pytest's | pytest ran; its status is returned unchanged. |
| 0 | `--changed` found no test to run: nothing changed, or no test covers the change and `always` is empty. Or `--print-workers` printed the count. |
| 2 | Usage or configuration error, git failed (for example, an unknown base ref), or the host could not be measured (give `--workers`). |

One worker runs pytest without xdist (`-n 0`). `--workers` skips the load check. A changed-area run starts no more workers than it selected test files. Ctrl-C exits with status 130.

## How changed files map to tests

testrun lists the files changed since the merge base of `HEAD` and the base ref: commits, staged and unstaged edits, and untracked files. The rule is coarse on purpose, because a missed test is worse than a slow run: each branch either selects every test that can depend on the file, or runs every test.

1. A deleted or renamed file runs every test.
2. A file in a tool folder (a `tool-folders` pattern) selects the tool's own tests, and every test file elsewhere that names the changed file or any module of the tool.
3. A test file outside the tool folders selects itself.
4. A file that matches a `documents` pattern selects the test files that name it.
5. Any other file runs every test: source code, test helpers and `conftest.py` files, packaging, and configuration.

In rules 2 and 4, a module that is not a test and names the file widens the run: one in another tool folder adds that tool's tests, and any other one runs every test. If a file outside the selection names a selected test file (it imports it), every test runs. Names are searched in every Python file under `sources` and pytest's `testpaths`, as whole words: no letter, digit or underscore may touch them. Files are read as bytes; one that cannot be read runs every test.

Test files that match an `always` pattern run on every change. Use it for cheap tests that read files by pattern, such as architecture checks that read the source tree as text: no name shows what they read.

What the rules cannot see: a tool's code reached only through a subprocess or a string built at run time, and a file a test finds with a pattern rather than by name. Run the full suite before a release.

## Configuration

testrun reads `[tool.testrun]` from `pyproject.toml` (or `--config FILE`). The test folders come from pytest's own `testpaths` in `[tool.pytest.ini_options]`. All keys are optional; the values below are the defaults:

```toml
[tool.testrun]
base = "origin/main"       # --changed compares with the merge base of HEAD and this ref
sources = []               # source folders searched for names too, such as ["src"]
dist = "load"              # pytest-xdist's --dist mode
min-workers = 2            # fewer free workers than this means the host is busy
max-workers = 8            # the most workers started
memory-per-worker-mib = 1024
sample-seconds = 1         # how long CPU use is sampled
poll-seconds = 15          # how often a busy host is checked again
max-wait-seconds = 600     # the longest wait for a busy host
small-host-cpus = 8        # only a host with this many CPUs or fewer waits while busy
tool-folders = []          # self-contained tool folders with their own tests, such as ["tools/*"]
documents = []             # files no code runs, such as ["docs/**", "*.md"]
always = []                # test files that run on every change
```

Patterns are relative to the repository root; `*` stays within one folder, and `**` spans folders. Unknown keys and invalid values are errors, so a typo can't silently change a threshold.

## Using it in another project

Copy this folder, add `pytest-xdist` to the development dependencies, add the folder to pytest's `pythonpath` for its tests and its plugin, and set `[tool.testrun]`. The folder holds `testrun.py` (the entry point), `testrun_config.py` (settings), `testrun_load.py` (worker count and wait), `testrun_select.py` (git and the mapping rule), `testrun_plugin.py` (the fast exit), their tests, and this README. The tests use only synthetic trees and config files, so they pass in any project.

**Portability rule:** testrun must never import anything from the project that hosts it, and must never hard-code anything about that project. Every project-specific value comes from the config table or the command line.

## Development

```sh
uv run pytest tools/testrun
uv run ruff check tools/testrun && uv run ruff format --check tools/testrun
```

## License

Apache License 2.0.
