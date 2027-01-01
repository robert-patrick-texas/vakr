# longtests

A small, portable record of the tests that are too long for every push. It says which of them must run again, and why, and runs those.

A long test takes many minutes, and most changes cannot break what it proves. Run it at each release, and a release takes an hour for a change of a test dependency. Leave it to a person's memory, and one day it is forgotten. So longtests keeps two things:

- **A record:** one line for each run, with the commit, the size and the result.
- **A map:** which paths of the repository belong to which long test.

`due` compares the tree of the commit that passed with the tree of `HEAD`. When only paths that do not belong to a test changed, its pass still counts. A release can ask `due` before it starts ([tools/release](../release/README.md), `long_tests_check`).

It needs Python 3.15 and git, and the standard library only. The folder that it runs in must be the repository's top folder.

## Usage

```sh
uv run tools/longtests/longtests.py due                        # what must run again, and why
uv run tools/longtests/longtests.py run                        # build the package, and run that
uv run tools/longtests/longtests.py run --all --size night     # every long test, at another size
```

| Option | Effect |
|---|---|
| `--config FILE` | Configuration file (default: `longtests.toml` beside the script) |
| `--root DIR` | Repository root (default: the current folder) |
| `due --size SIZE`, `run --size SIZE` | The size that a test must have passed at (default: `size` in the file) |
| `run --all` | Run every long test, due or not |

```text
longtests: pair: DUE (release). It passed 2 days ago (release) at 1a2b3c4d5e6f. Changed since, of its paths: 3, such as src/copy/pull.py (copying).
longtests: disk: not due. It passed 2 days ago (release) at 1a2b3c4d5e6f. Nothing that belongs to it changed since.
longtests: due: pair (release). Run: make long-run
```

| Exit status | Meaning |
|---|---|
| 0 | `due`: no long test is due. `run`: every test that had to run passed, or none had to. |
| 1 | `due`: at least one is due; the last line names each. `run`: one failed or could not run, or its pass did not count. |
| 2 | Usage, configuration or git error, a tree with changes, or a failed build. |
| 129, 130, 143 | Stopped by the loss of the terminal, Ctrl-C or TERM. |

## When a test is due

longtests looks at the passes of the test at the size asked for or a larger one, newest first, and takes the first whose commit differs from `HEAD` in no path of the test. It compares two trees, so the commit need not be an ancestor: a pass on a branch counts after the merge. The test is due when:

1. it has no such pass, or this clone does not hold the commit of any;
2. a changed path belongs to it. A renamed file counts under both of its names;
3. a changed path is not on the map. Such a path belongs to every test;
4. it runs in another way now: its command, the build, the command that gets a file for it, or `unset` changed since;
5. it failed with the same code, and did not pass since at the size that failed or a larger one. Then that size is due, also when a smaller one was asked for. The reason names the log. A failure at a larger size than the one asked for stays, whatever changed since: no run of the smaller size can find it again.

Uncommitted work is not compared; the output says when there is some. Only the map itself is read from the working tree, so you can see what a change of it does before you commit it.

## The record

One JSON line for each run that ended, in git's common folder. So every worktree of a clone shares it, git never tracks it, and a new clone has none: there everything is due.

```json
{"test": "pair", "size": "release", "commit": "1a2b...", "result": "pass", "start": "2027-01-01T01:00:12+00:00", "seconds": 561, "package": "<sha256>", "log": "/path/to/the.log", "command": "unset PAIR_*; ./build.sh {work}; make pair DEB={package} SIZE={size}"}
```

Every doubt costs time and hides nothing:

- Only `run` writes it. It refuses a tree with changes, builds the package from the commit, and starts each test with the command of the configuration. Variables that `unset` names do not reach the test, so a setting that makes a test smaller cannot stand behind a pass.
- Nothing runs when the tree differs at the end of the build, and a pass does not count when it differs at the end of the test. A file that was changed and put back in between is not seen. So leave the checkout alone meanwhile, or run in a worktree of its own.
- A failure is always written. A run that was stopped is not.
- A line that cannot be read makes every line before it worthless, because it may have been a failure.

To forget the record, remove the file. Everything is then due.

## How a run goes

`run` removes the package of an earlier run, builds a new one, finds the other files that the tests take, and starts every test at once. Each test has a log of its own under `<work>/logs/`. A failed test stops no other one, and the end of its log is shown.

Ctrl-C, TERM or the loss of the terminal stops every process of every test. longtests then waits up to 3 minutes for them, because a test removes its own containers when it is stopped. One that does not end is named and left alone.

## Configuration

`longtests.toml`. Unknown keys, tests and sizes are errors: a typo must not drop a path from a test without a word.

| Key | Meaning |
|---|---|
| `work` | Folder for the package and the logs. git must ignore it |
| `record` | File name of the record |
| `run_with` | What a person types to run what is due; the last line of `due` shows it |
| `sizes`, `size` | Every size, smallest first, and the one that counts when none is asked for |
| `unset` | Patterns of environment variables that no build and no test inherits |
| `build`, `package` | Argument list that builds the package under test, and the pattern of the file it leaves |
| `[tests.NAME]` | Its `command` and its `sizes`. Without `sizes` it has one, `size`. The command must use `{package}`, and with several sizes `{size}` too |
| `[needs.NAME]` | A file that a command takes beside the package: `what` it is. `fetch` gets it and leaves `file`. Without `fetch`, the environment variable `NAME` says where it is |
| `[[areas]]` | One part of the map: `name`, `paths`, `tests`, and an optional `size` that is enough for a change there |
| `[packages]` | How a changed lock file is read (below) |

Commands are argument lists and never pass through a shell. The placeholders are `{work}`, `{package}`, `{size}`, and the name of each `[needs]` table.

**The map.** The first area that holds a path decides, so an exception stands above its folder. In a pattern `*` stays within one folder, and `**` spans folders. `tests` is a list of names, an empty list for paths that no long test needs, or `"every"`.

**The lock file.** It changes at nearly every release, and most of its changes are of the tests. `[packages]` names the lock file and the project file. Its `export` command prints the packages that ship; longtests runs it on the two files of both commits and compares the answers. `flags_file` and `flags_regex` take more arguments from the file that the build itself reads. When the answers differ, the `tests` of the table are due, at its `size`. When they are the same, nothing is, as long as only `quiet_keys` of the project file changed. Any other key, and anything that cannot be read, makes every test due.

## Using it in another project

Copy this folder, write a `longtests.toml` for the project, and add the folder to pytest's `pythonpath`. The tests use repositories of their own, so they pass in any project. Write one more test beside them: one that fails when code that a long test runs is in an area with no long test. Only the project knows how to find that.

**Portability rule:** longtests must never import anything from the project that hosts it, and must never hard-code anything about that project. Every project-specific value comes from `longtests.toml` or the command line.

## Development

```sh
uv run pytest tools/longtests
uv run ruff check tools/longtests && uv run ruff format --check tools/longtests
```

## License

Apache License 2.0.
