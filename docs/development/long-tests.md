# The long tests, and when they are due

Four system tests take too long for every push. `make long-due` says which of them must run again for your commit, and why. `make long-run` runs those, side by side. A release stops while one is due (QG-016, [Appendix E.93](../../tool-blueprint.md#e93-the-record-of-the-long-tests-and-the-map-of-areas)).

| Long test | What it proves | Alone |
|---|---|---|
| `two-positions` | Two collectors: a partition and its backlog, promotion, a check from both, adding and retiring one | [`make mpos-test`](two-position-tests.md) |
| `pair-update` | The update of a pair from the release before, in both orders | [`make mpos-test MPOS_OLD_DEB=...`](two-position-tests.md) |
| `resilience` | One node keeps every poll through an update, a restart, a reboot, a full store and a power loss | [`make resilience-test`](resilience-tests.md) |
| `hirdir` | A pair of nodes takes its inventory from the real hirdir | [`make hirdir-test`](hirdir-tests.md) |

```sh
make long-due                                  # which are due for HEAD, and why
make long-run HIRDIR_DEB=<hirdir's package>    # run those
make long-run LONG_ALL=1 LONG_SIZE=night HIRDIR_DEB=<hirdir's package>   # every one, at the night's sizes
```

`make long-due` fails when a test is due. Its last line names each one.

## Before you run them

- **Commit first.** The record names a commit, so the tree must be clean. Leave the checkout alone until the run ends, or run in a git worktree of its own. Nothing counts when the tree differs at the end of the build or of the test.
- **Only `make long-run` counts.** It builds the package from `HEAD` and starts each test whole. A `make mpos-test` by hand, with chosen groups or another package, leaves no record. Use it to look for a fault.
- **`HIRDIR_DEB` names hirdir's package.** Without it the hirdir test can't run: `make long-run` says so and fails, and the other tests still run. The record does not name hirdir's version, and a new hirdir makes nothing due: after one, run `make hirdir-test` by hand, or `make long-run LONG_ALL=1`.
- **The package under test gets the next patch version** while `VERSION` still names a published release. So `pair-update` and `resilience` start from the newest release, which is the one that users run, and the run before a release commit proves the update to that release. The package of that older release comes from GitHub, with its signature checked.
- **A failure stays until the same size passes.** When the night's run fails, `make long-due` asks for the night's size, and neither a pass of the release's size nor a change of the code clears it.
- **A corrected command starts from nothing.** When you change how a test is built or started in `longtests.toml`, its older passes no longer count.
- Logs are in `dist/longtests/logs/`, one for each test. Ctrl-C stops every test, and each removes its own containers.

## Which change makes which test due

The map is `tools/longtests/longtests.toml`. The first area in it that holds a path decides.

| A change of | Makes due |
|---|---|
| `app/collector/`, `scheduler/` | `two-positions`, `resilience` |
| `replication/`, `collectors/`, `discovery/`, `operations/`, and the routes and commands of roles, promotion, collectors and the check on demand | `two-positions` |
| What two releases say to each other: the two pulls, and what serves them | `two-positions`, `pair-update` |
| `tests/system/mpos/`, from which the hirdir test takes its nodes | `two-positions`, `pair-update`, `hirdir` |
| The spool, `ingest/`, telemetry storage, services, packaging, self-update, `tests/system/resilience/` | `resilience` |
| `inventory/source/`, `contract/netops/`, `tests/system/hirdir/` | `hirdir` |
| A Python package that the `.deb` ships, in `uv.lock`; the interpreter of the package | `two-positions`, and its quick size is enough |
| Pages, lists and graphs (`query/`, `dashboards/`, `tui/`, their routes, `web/`), documents, `VERSION`, `CHANGELOG.md`, `.github/`, unit and browser tests, a package of the tests, the lint or the web build | none |
| The package test alone (`packaging/package-test.sh`, `packaging/tests/` and its scripts in `packaging/container/`) | none |
| Anything else, such as `domain/`, `logic/`, `config/`, `ports/`, a migration of the metadata, `packaging/build-deb.sh`, the other scripts in `packaging/container/`, or a path that is not on the map | every long test |

So a change of shared code makes all four due, and that happens in nearly every release. What the record saves is the second and the third round: when the long tests passed on the commit before the release commit, the release commit makes nothing due, and neither does a test dependency that comes out that afternoon.

## When you change the map

- **A new module of the pages is used by a collector, the copy, the pull or the health check.** `tests/unit/test_long_tests_map.py` follows the imports and fails. Add the module to one of the first two areas; the failure names it.
- **A folder moves.** The same file fails for a line that holds no path.
- **You add an exception above a folder.** It must not take a test away from a path. The same file fails when it does. An exception with no long test needs the path in `TAKEN_OUT` in that file too: add it only after you looked for a long test that reads the path.
- **You take a path away from a test.** Look at what the test proves, not only at what it imports. A line that is wrong in this direction hides a fault, and nothing else will tell you.

[The tool's README](../../tools/longtests/README.md) has the record, the rules for a doubt, and every key of the file.
