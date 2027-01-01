# Running the tests

`make check` runs every gate, the full Python test suite included. `make push-check` runs it with the browser tests and the package tests, side by side, and is the check before a push. Between releases, `make test-changed` runs fewer tests when you changed only a tool, a document, or a test file. Both spread the tests over parallel workers when the host has CPUs and memory free.

| Command | What it runs | Requirement |
|---|---|---|
| `make check` | Every gate, side by side: lint, types, the full test suite with coverage, line counts, the version source, docstrings, documentation links, the web gates, both dependency audits (`make audit` and `make web-audit`), the licence check of the Python packages (`make licenses`), and shellcheck on every tracked shell script (`make shellcheck`). CI runs it on every push and pull request. | Blueprint 17.8, QG-008, QG-015 |
| `make push-check` | The checks before a push, side by side: `make check`, the browser tests, and the package with its tests ([below](#the-checks-before-a-push)). | Appendix E.94 |
| `make test` | The full test suite on parallel workers, with the 90% coverage gate and the 95% branch gate on each critical module. | QG-006, QG-013 |
| `make test-changed` | The test files that cover the files changed since `origin/main`, or every test, on parallel workers, without coverage. Not a gate. | QG-014 |
| `uv run pytest PATH` | The given tests in one process, in file order. Use it to debug one test. | |
| `make web-e2e` | The web UI's browser tests, in a container with no network. Run it when the web UI or the API changes, and in each update round. | WEB-T01 to WEB-T12 |
| `make package-test` | The package builds, installs, upgrades, and removes cleanly. Run it when packaging changes, and in each update round. | PKG-002 to PKG-005 |
| `make long-due` and `make long-run` | [The long tests](long-tests.md) below whose area changed since they last passed: which ones and why, and then those, side by side, about 20 minutes with all four. Run both before a release ([release step 2](release.md#cutting-a-release)). Only `make long-run` keeps a record: the four commands below, run by hand, are for looking at a fault. | QG-016 |
| `make mpos-test` | The [two-position tests](two-position-tests.md), in groups side by side, about 11 minutes. Between releases, `MPOS_QUICK=1` has a small fleet and a short cut, and `MPOS_GROUPS` picks the groups that a change touches. | MPOS-T01 to MPOS-T05, MPOS-T07, MPOS-T08, MPOS-T11, MPOS-T12 |
| `make mpos-test MPOS_OLD_DEB=<the last release's package> MPOS_UPDATE_FIRST=both` | Updates a pair one node at a time, in both orders side by side. Run it when a release has a metadata migration. | MPOS-T06 |
| `make resilience-test` | An update, a restart and a reboot on one node, and a storage outage and power loss on another, side by side, about 10 minutes ([what it checks](resilience-tests.md)). | MVP-ACC-06, MVP-ACC-07 |
| `make hirdir-test HIRDIR_DEB=<hirdir's package>` | vakr with the real hirdir, about 17 minutes ([what it checks](hirdir-tests.md)). Run it when a change touches the inventory source, and when hirdir has a new release. | CFG-025 |
| `uv run pytest --count 20 -n 16 TEST` | 20 copies of each given test, at the same time. Use it to check a changed test for flakes. | QG-013 |

## Parallel workers (QG-013)

`make test` and `make test-changed` run pytest with [pytest-xdist](https://pypi.org/project/pytest-xdist/) through [`tools/testrun`](../../tools/testrun/README.md). Before it starts, testrun measures the host for one second:

- It allows one worker for each idle CPU, rounded to a whole CPU, as far as the free memory allows (1 GiB for each worker), and never more than 16 workers (the Architect's decision of 2026-12-11).
- In a container or a systemd scope with a cgroup v2 CPU quota or memory limit, the smaller of the host and the limit counts.
- When fewer than 2 workers fit, the host is busy. A host with only one CPU is free when that CPU is idle.
- Only a small host waits: one with 8 CPUs or fewer. testrun checks a busy small host again every 15 seconds, for at most 10 minutes, and then starts anyway with what is free, at least one worker. The wait keeps the tests from overloading a small development host, which makes them flaky.
- A busy host with more than 8 CPUs never waits: it starts at once with what is free, at least one worker (the Architect's decision of 2026-12-11).
- The CPUs that count are the ones testrun may use: its CPU affinity, narrowed by a cgroup CPU quota. A container with a 4-CPU quota on a 64-CPU host counts as 4 CPUs, so it waits: the tests can use only 4 CPUs there.
- Each decision is one `testrun:` line before pytest's output. Ctrl-C stops the wait with status 130.
- Each pytest process exits without the garbage collection Python runs at exit. It took each worker about 1.4 s, and the run waits for the slowest worker (`tools/testrun/testrun_plugin.py`).

The values are in `[tool.testrun]` in `pyproject.toml`, and blueprint Appendix E.40 records them. Coverage is measured in every worker and combined, so `make test` reports the same total as a serial run. `coverage report` then prints the files with missed lines and fails the gate below 90%. It reads every source file once; pytest-cov's own report read them twice, 2.2 s each time.

Run one `make test` at a time in a checkout. Every run with coverage first deletes the coverage data files in the repository folder (`.coverage*`), so a second run started meanwhile destroys the first run's data, and the first reports 0% coverage.

To choose the worker count yourself, and skip the load check, set `TEST_WORKERS`:

```sh
make test TEST_WORKERS=4     # four workers
make test TEST_WORKERS=1     # one process, no workers: the order of a serial run
```

A GitHub-hosted runner for a public repository has 4 CPUs and 16 GB, so CI's `make check` runs up to 4 workers.

### Writing tests that run in parallel

Each worker is a separate process with its own copy of every module and fixture. Tests run in no fixed order across workers. So:

- Write files under `tmp_path` (or `tmp_path_factory`). Where the code under test needs a folder in the repository, as the spool tests need one under `.claude/tmp`, give each test its own uniquely named folder and remove it afterwards.
- Take ports from the operating system (bind to port 0), never a fixed number. Never probe a port and let it go: another worker can take it before your server binds it. A test that starts `vakr-api` asks for the `loopback_port` fixture, which holds the port until the test ends (blueprint Appendix E.50 decision 19).
- A test that times the event loop or a deadline asks for the `frozen_heap` fixture (`@pytest.mark.usefixtures("frozen_heap")`). A worker of the full suite holds hundreds of thousands of objects from earlier tests, and a full garbage collection over them stops it for up to half a second. The fixture keeps those objects out of the test's collections; the test's own objects are still collected (E.50 decision 18). So a timing test that passes alone can still fail in `make check`.
- Don't rely on another test's side effects, or on the order of tests.
- A session-scoped fixture runs once in each worker, not once in the run. Keep it cheap, or scope it to the tests that need it.

### Checking a changed test for flakes

Run the changed test many times in one command, with [pytest-repeat](https://pypi.org/project/pytest-repeat/):

```sh
uv run pytest --count 20 -n 16 tests/integration/collector/test_manual_device_e2e.py
```

The 20 copies run at the same time on 16 workers, so they also load the host, as a busy CI runner does. One command takes about as long as a few single runs: on 2026-12-11, 20 copies of the manual-device end-to-end test took 12 s, against about 100 s one at a time. Don't run a test 20 times in a shell loop: each run starts a new pytest process.

## The checks before a push

```sh
make push-check
```

It builds the web UI once. Then it runs three targets side by side: `check`, `web-e2e-run` (the browser tests) and `package-test`. It prints one line for each as it ends, with its time:

```text
push-check: passed: check in 75 s
push-check: FAILED: web-e2e-run in 184 s (exit 2); from dist/push-check/web-e2e-run.log:
...
push-check: passed: package-test in 371 s
push-check: FAILED in 371 s: web-e2e-run
```

- Every target runs to its end, so no failure hides another. Any failure makes the command fail.
- Each target writes its whole output to `dist/push-check/<target>.log`. For a failed one, the lines that name what failed follow its line, 20 at most, then the last 40 lines of the log.
- Ctrl-C, a TERM or a lost terminal (a dropped SSH session) stops all three, and the tests remove their containers before the command ends.
- `make package-test` builds the package itself, with lintian, so no `make deb` runs before it. The package is in `dist/package-test/n/`. The release copies in `dist/` stay as they are.
- `E2E_ARGS` and `TEST_WORKERS` work as in the targets themselves.

The browser tests can run beside `make check` because they serve a copy of the build, `web/build-e2e`. `make check` builds `web/build` again, and while it did that, a page of the tests answered 404. Two builds in one checkout still break each other. So don't start `make web-e2e`, which builds, while `make check` runs; `make push-check` keeps the order.

## Coverage gates (QG-006)

`make test`, and so `make check` and CI, holds coverage to two gates. Both read the data file that the run wrote, side by side, so no test runs twice and the second gate adds no time. Both report even when the other fails. `make coverage-total` and `make coverage-critical` run one gate again on the data of the last run.

- **The whole:** `coverage report --fail-under=90` fails below 90% of lines and branches together. Its table lists each file with something missed, and the `Missing` column names the lines and the branches, such as `140->141`.
- **Each critical module:** `tools/check-coverage` fails when one of the modules in `[tool.check-coverage]` (`pyproject.toml`) has under 95% of its branches covered. These are the critical pure logic of blueprint 17.8: counter math, interface reconciliation, scheduling calculations, policy precedence, auth decisions and spool replay ([Appendix E.52](../../tool-blueprint.md#e52-operations-gates-pages-and-the-record) decision 15 has the list and why). A failure names the module and its figure:

```text
src/vakr/auth/login.py: branch coverage 12/14 (85.7%), under 95%
check-coverage: 1 of 28 critical modules under 95% branch coverage
```

To see the missed branches of one module after a run, without running the tests again:

```sh
uv run coverage report --show-missing --include=src/vakr/auth/login.py
```

Cover a missed branch with a test of the case it handles, named with its requirement ID: a wrap, a reset, a rename, a tie, a denied role, a replay after a crash. Delete a branch that no input can reach. Don't write a test only to move the number.

A module that the data does not hold fails too, so a move or a rename can't drop it from the gate: change the list in `pyproject.toml`, E.52 decision 15 and the test that pins them (`tests/unit/test_testrun_defaults.py`) together. A module with no branches has nothing to miss, and passes.

## How make check runs

`make check` runs its gates side by side, so it takes about as long as its slowest gate, the test suite. On a 64-CPU host it took about 21 s, against about 58 s when the gates ran one after another and the tests were slower. On 4 CPUs it took about 43 s, against about 78 s (2026-12-11).

- Every gate runs, even when another fails, so no result hides another. Any failed gate fails `make check`. Look for `***` lines to find which gate failed.
- Each gate's output appears in one piece when the gate ends. The tests are the slowest gate, so their output usually comes last.
- `make check` measures the tests' worker count first, before the other gates start (`testrun --print-workers`), and gives that count to the test gate. Once the other gates run, their load would make the host look busy: a small host, such as CI's 4-CPU runner, would wait, or the tests would start with fewer workers. `make check TEST_WORKERS=N` skips the measurement.
- `make -n check` still measures the worker count, because make runs a line that calls `$(MAKE)` even in a dry run. Add `TEST_WORKERS=N` to skip it.
- `make -jN check` ignores `N`: every gate starts at once, and make warns that it resets the jobserver.
- The web gate stays one chain of checks. Split into parts that ran side by side, it made `make check` no faster on 64 CPUs, where the tests take longest anyway. On 4 CPUs it made `make check` about 3 s slower, because the parts took CPU time from the tests.

## Changed-area runs (QG-014)

`make test-changed` asks git which files changed since the merge base of `HEAD` and `origin/main`: your commits, staged and unstaged edits, and new untracked files. `BASE` compares with another ref:

```sh
make test-changed               # changes since origin/main
make test-changed BASE=HEAD     # uncommitted changes only
```

The first `testrun:` line says what it found, for example `changed files: 3; test files selected: 12`, or why it runs everything. It starts no more workers than there are selected test files.

### Which changes run fewer tests

The rule is coarse on purpose: a missed test is worse than a slow run. Only three kinds of change can narrow the run. Every other change runs every test, without coverage.

1. **A file in a tool folder** (`tools/<name>/`) runs that tool's own tests, and every test file elsewhere that names the changed file or any module of the tool.
2. **A test file outside the tools** runs by itself.
3. **A document** (anything under `docs/`, `web/` or `.github/`, or a Markdown file at the top of the repository) runs the test files that name it.

A name counts as a whole word in the text of any Python file: `fieldkit.toml`, or a module name such as `fieldkit_snmp`. Three checks then widen the run:

- When code that is not a test names the changed file (or, for a tool file, any module of the tool), every test runs. Code in another tool folder runs that tool's tests instead.
- When a file outside the selection names a selected test file (it imports it), every test runs.
- When a Python file cannot be read, every test runs.

The architecture tests, and the other tests that read files by pattern rather than by name (the `always` list in `[tool.testrun]`), run on every change. They take about 2 seconds.

So a change under `src/`, a test helper or `conftest.py`, packaging, configuration such as `pyproject.toml` or `uv.lock`, a deleted or renamed file, or any file the rule does not know runs every test. In practice, `make test-changed` saves time for work on a tool, on the documents, or on one test file. When nothing changed, no test runs and the command exits 0.

### What a changed-area run can miss

A tool's code reached only through a subprocess or a string built at run time, and a file a test finds with a pattern rather than by name, can escape the name search. So a passing `make test-changed` is not a gate: `make check` runs the full suite before every push, CI runs it on every push and pull request, and a release needs CI green on `main`.

## Browser tests

`make web-e2e` runs the web UI's Playwright suite (WEB-T01 to WEB-T12). It is not part of `make check`. It runs on one Playwright worker for each CPU, at most 16, and gives each spec file fresh servers on ports the operating system picks (blueprint Appendix E.40 decision 5). So a spec file never depends on another file's changes, and runs from two checkouts can go side by side.

The tests of a spec file run in order, on one worker. Two long files are the exception: `laptop.spec.ts` (90 tests) and `pages-a11y.spec.ts` set `mode: 'parallel'`, so their tests spread over the workers. In order, `laptop.spec.ts` alone took longer than a fifth of the suite. Set the mode only in a file whose tests need nothing of each other: each worker then has servers of its own for the file.

It runs in a container with no network, so it can run beside `make package-test` and other work that starts containers: on the host, each such start or stop makes Chromium fail the requests it has in flight. `VAKR_E2E_CONTAINER=0` runs it on the host, as CI does. [Developing the web UI](web.md#end-to-end-tests) has the details.

Measured on 2026-12-11 in the container: 78 tests in 31 s on 16 workers on a shared 32-CPU host, against 167 s on one worker before. With a 4-CPU quota, as on CI's runner, 4 workers took 85 s. On 2027-01-01 the suite had 611 tests: 184 s on 16 workers, beside `make check` and the package tests. In CI's five shards, each with 4 CPUs, the longest took 253 s.

## In CI

CI's `gates` job runs `make check` on every push to `main` and on every pull request: both run the full suite with coverage. Five `web-e2e` jobs run the browser tests on the runners themselves, side by side, a shard each (`playwright test --shard`). Playwright deals out the tests, so each test runs in exactly one shard. A failed shard stops no other one, and keeps its HTML report for 7 days as `playwright-report-<commit>-<shard>`. `make web-e2e E2E_ARGS=--shard=4/5` runs the same shard here. The *Package* workflow runs `make package-test` with the check that two builds are identical. A pull request gets the full suite, not a changed-area run, because CI is the gate and a changed-area run can miss a test (see above). Most pull requests are dependency updates, and a new dependency release can break any test.
