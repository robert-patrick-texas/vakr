# Resilience system tests

`make resilience-test` runs the MVP-ACC-06 scenarios (blueprint 27.6) against the packaged product, in two groups side by side. Each group has a vakr node booted with systemd and a simulated IOS XE fleet, in containers. Between them, the nodes survive a service restart, a host reboot, a telemetry store that is unavailable, and an abrupt power loss, and the harness then accounts for every poll the schedule expected. The pass condition is **no silent loss**, and `vakr acceptance gaps` must explain every gap. It is opt-in and never part of `make check`; the defaults, timings, and pass conditions are in Appendix E.36, and how the groups run is in E.92.

Contents:

- [Running it](#running-it)
- [What it builds](#what-it-builds)
- [The scenarios](#the-scenarios)
- [The accounting](#the-accounting)
- [Decisions](#decisions)
- [When it fails](#when-it-fails)

## Running it

You need Docker with privileged containers (systemd as PID 1), uv, curl, git, `ssh-keygen`, `setsid`, and outbound HTTPS to the Ubuntu archive, PyPI, and GitHub (S0 downloads the previous release).

```console
$ make resilience-test                                         # builds the package first
$ make resilience-test DEB=dist/vakr_<version>_amd64.deb       # about 10 minutes
$ make resilience-test DEB=... RESIL_SCENARIOS=restart,power   # some scenarios only
```

| Variable | Default | Meaning |
|---|---|---|
| `DEB` | build one with `packaging/build-deb.sh`, for this run | The package to test |
| `RESIL_DEVICES` | 8 | Simulated devices of each group (2 to 50), every one polled at 30 s |
| `RESIL_OUTAGE` | 180 | Seconds the telemetry store stays unavailable in S3 |
| `RESIL_SCENARIOS` | `update,restart,reboot,storage,power` | Which scenarios run. Each group runs its own, in this order, and a group with none of them does not run. A name with a mistake, or a list without commas, stops the run. Without `update`, the node installs the package under test directly. |
| `RESIL_FROM` | the newest published release before the package | The release S0 installs first and updates from |
| `RESIL_KEEP` | 0 | 1 keeps the containers and networks afterwards, to look inside with `docker exec`, and the run's image tag `vakr-systemd-test:run-<run>`. The run prints their names: remove them by name when done |
| `RESIL_NET_BASE` | `172.29.` | The first two octets of the device networks |

The two groups:

| Group | Scenarios | Why together |
|---|---|---|
| `stops` | S0 `update`, S1 `restart`, S2 `reboot` | Every stop is clean, so no incident may be recorded |
| `faults` | S3 `storage`, S4 `power` | After a power loss `vakr check health` warns for 24 hours, so nothing that needs OK may follow it |

Each group writes `dist/resilience-test/run-<run>/<group>.log`, where `<run>` is the process ID of the run. A run first empties a folder that an older run with the same ID left. The run prints a log whole when its group ends, and then a summary with the time of each group. In the log, each check prints `PASS` or `FAIL`, as the package tests do, each section says how many seconds after the start it began, and the accounting prints its report. Any `FAIL` makes the run exit 1.

To stop a run, press Ctrl-C or send TERM to `run.sh`. Each group then removes its containers and its network at once.

## What it builds

For each group:

| Name | Address | What runs |
|---|---|---|
| `vakr-acc06-<run>-<group>-net` | the first free /24 of `172.29.86.0` to `172.29.95.0` | The device network. Docker refuses a subnet that another network has, and the group then tries the next one. So two runs, and the other system tests, can go on one host. |
| `vakr-acc06-<run>-<group>-sim` | `.2` and one address per device from `.40` | snmpsim, from the `uv.lock` wheel with its hash checked, answering every device's SNMP on its own address; the kernel answers ICMP |
| `vakr-acc06-<run>-<group>-node` | `.20`, hostname `acc06` | The package, installed and set up as [the install guide](../operations/install.md) says, booted with systemd: `vakr-collector`, `vakr-api` |

The fleet comes from the two-position harness's `tests/system/mpos/simdata.py` with `--interval 30s`, the shortest interval the product allows (E.18). The communities exist only in the credentials file (mode 0600 on the host, 0640 `root:vakr` on the node) and in the data file names, never on a command line or in output.

With S0 selected (the default), the node of `stops` first installs the previous published release, downloaded from GitHub and checked against this checkout's release key, and S0 updates it to the package under test; otherwise the node installs the package under test directly.

Setup follows the first-run checklist: `vakr setup --username acc06-admin` with a password generated for the run and piped in twice (never printed or stored), the credentials file, `vakr credentials check`, `vakr inventory apply`, and `systemctl enable --now vakr-collector.service vakr-api.service vakr.target`. Nothing is started by hand after that: the reboot and power-loss scenarios check that systemd brings both services back.

Four helpers do what the shell scripts don't. The first three run inside the node, with the package's own interpreter:

- `tests/system/resilience/probe.py` reads what the node knows: `vakr status --json`, the API over its socket, the stored poll records, ICMP results, and collector-health reports through the telemetry port (`read_raw`), the spool's `status.json`, and every telemetry-loss incident. Telemetry and spool reads run as `vakr`, so no file becomes root's.
- `tests/system/resilience/faults.py lock` holds the telemetry database's write lock, as a long backup or a stuck job would; `faults.py powercut` removes a frozen collector's unsynced spool tail and tears its last write.
- `tests/system/resilience/early_gaps.py` runs `vakr acceptance gaps` without its wait of five minutes ([the accounting](#the-accounting)).
- `tests/system/resilience/accounting.py` runs on the host and decides the pass condition from what the probe read.

## The scenarios

Each group first checks a baseline: `vakr check health` is OK, nothing waits in the spool, there is no incident, and no device is Down. Each scenario ends in the same steady state (a poll stored for every device since the collector came back, every device Active, none Down, `vakr check health` OK), except that after S4 the check stays WARNING for the 24 hours E.24 gives a telemetry-loss incident.

| Scenario | What the harness does | What it checks |
|---|---|---|
| S0 self-update while collecting | Waits until a poll is under way on the previous release, then runs `vakr self-update --yes --file` with the package under test, as an operator does with a release copied to the host, while vakr-collector and vakr-api run (MVP-ACC-07). Then the package's own `vakr self-update` reinstalls it the same way, because the next update runs that updater. | The node runs the new version; each update record says success, so the health check did not roll it back (UPD-006); both databases are at the current schema; the package's release signers replaced the test key; every collector stop during the updates was clean (PID 1's journal, `journal.py`) and the previous release's run logged `collector.stopped`; the first update restarted the collector once for the package plus once per restart hook of the previous release's updater, and the reinstall exactly once; no incident; vakr-api answers again. The runs read from the journal join the run log, so the accounting covers both updates. |
| S1 service restart | Waits until a poll is under way, then `systemctl restart vakr-collector vakr-api`. | A new collector run starts; the old one logged `collector.stopped`; no incident; vakr-api answers on its socket again. |
| S2 host reboot | `systemctl reboot` inside the node; a container's systemd exits when it reboots, so `docker start` is the power coming back. | The node shuts down cleanly within 120 s; systemd starts vakr-collector and vakr-api by itself; no incident. |
| S3 telemetry store unavailable | Holds the telemetry database's write lock for at least `RESIL_OUTAGE` seconds. In the middle, waits until a poll is under way and restarts the collector once. Then releases the lock. | `vakr check health` says the database is not accepting writes and then counts ingestion behind as a second problem (`+1 more`, `spool_oldest_s` past 60 s), WARNING and never CRITICAL; polling keeps reaching the spool, before and after the restart; no device is Down, and once their data is stale every device reads "Unknown — telemetry refusing writes" (E.2 row 3, E.50 decision 2); after the release the backlog drains. systemd's stop (PID 1's `Stopping`) fell after the poll started and before it ended, and that poll is stored; the run log says where the stop fell. |
| S4 abrupt power loss | (a) `systemctl kill --signal=SIGKILL` the collector mid-poll; systemd restarts it. (b) `docker kill` the whole node mid-poll, then start it. (c) A power cut that also loses the page cache: freeze the collector with SIGSTOP just after a spool append, remove the records no fsync may have covered yet (those of the last `spool.fsync_interval` that ingestion has not acknowledged) and leave half a frame at the end (`faults.py powercut`), then `docker kill` and start the node. | Each recovery records an `unclean_stop` telemetry-loss incident, and (c) a `torn_tail` as well; `vakr check health` warns of it and the overview's telemetry-loss feed lists it; systemd brings the services back; no device is Down. Every poll (c) removed must be missing inside the E.8 window. |

## The accounting

Slot `k` of a device is `k × interval + offset` (E.25 decision 1), so once one stored poll shows a device's offset, every slot it was due in the window is known. The harness logs when each collector run became ready (`READY=1`, systemd's `ActiveEnterTimestampMonotonic`) and when it stopped the run and how, then reads every stored poll record and incident. Each group has an accounting of its own. It waits two intervals after the last recovery, so its window covers it. Each expected slot from the end of the warm-up to 45 s before the accounting is then exactly one of:

| Outcome | Meaning |
|---|---|
| stored | A poll record exists, whatever its execution state. `not_attempted` and `cancelled` records are explicit (E.25 decision 8). |
| not running | No collector run covered the slot: the outage the views show as the collector unavailable (invariant 3). |
| E.8 window | The slot was due within `fsync_interval` (1 s) + 1 s of hand-off + the longest poll before an abrupt stop, and recovery recorded an `unclean_stop` incident when the collector came back (E.8, STORE-007). |
| unexplained | Anything else: silent loss. The run fails. |

The run also fails on:

- two records for one slot (SVC-T04);
- a complete poll without its ICMP result;
- an ICMP result of `unreachable`: the simulated devices never go down, so that would be collector trouble reported as the target (invariant 2);
- an abrupt stop without an `unclean_stop` incident, or a clean stop with one;
- any other incident outside an abrupt stop's recovery.

`tests/system/resilience/test_accounting.py` checks these rules on every `make check`, `test_lib.py` checks the clock read behind every time in the run log, and `test_groups.py` the groups, their networks and their names, and that one failed group fails the run.

Then the harness asks the product. It runs [`vakr acceptance gaps`](../operations/acceptance.md#gaps-mvp-acc-10) on the node and requires it to pass: every gap of the run has a recorded cause. The report's window ends five minutes before now, so that records still in the spool are not called gaps (E.35). The harness has already waited for the newest records: its accounting reads the store 45 s after its own window ends. So it runs the report through `early_gaps.py`, which sets those five minutes to 45 s in that one process. vakr has no option for it. The rules and the evidence stay those of the package. A record that is still on its way counts as missing, so a shorter time shows at least the same gaps while the node's newest health reports are stored. When none is stored for the last 150 s of the window, the report takes the silence for a stopped collector, and that can explain a real gap. The accounting before it doesn't use health reports, and it fails on a lost poll. `test_early_gaps.py` runs the real report this way in `make check`: a gap of two minutes ago fails it. The window reaches back, in whole hours, to before the warm-up. Before, the harness kept only its own count, from its own stop times, and so it missed that a restart of seconds left the product's report with an unexplained gap (E.44 decisions 22 and 23).

## Decisions

These were decided with the harness (2026-10-27):

1. **Opt-in.** Two booted nodes, an update, a reboot, a held lock, and three kills take about 10 minutes, need privileged Docker, and reach the Ubuntu archive, PyPI, and GitHub. `make check` needs no Docker and reaches the network only for the dependency audit's vulnerability lookup; the accounting's rules run there as unit tests.
2. **"Unavailable" is a held write lock.** The store becomes unavailable to writers while it stays readable, as during a long backup or a stuck maintenance job: every write fails after the adapter's 5 s busy timeout (E.20) with a `StorageError`, exactly the path a full or failing disk takes in the ingester. A full filesystem was not used: in the Compact profile the spool and `telemetry.db` share `/var/lib/vakr` (the collector unit may write only there), so filling it fills the spool too, which is the separate `rejected_full` path (6.4, SPOOL-T07, unit-tested).
3. **A process kill cannot lose the page cache, so S4c simulates it.** `docker kill` stops every process at once, but the host's kernel keeps whatever reached the page cache, and recovery fsyncs it (E.24 "Unclean stop"). S4a and S4b therefore prove the incident and that nothing beyond the E.8 window goes missing, but lose nothing themselves. S4c removes what a real power cut could take: the records appended in the last fsync interval that ingestion had not acknowledged, cut at a frame boundary, plus a torn half frame. It freezes the collector right after an append, so those records exist; the accounting then requires each poll it removed to be missing inside the E.8 window.
4. **Real intervals.** The collector's test-only interval override is settable from code only, so the inventory sets every device to 30 s, as the two-position tests do.
5. **When a run starts.** A run starts when systemd records `READY=1`: the scheduler starts just before it, and no slot is polled before it.
6. **Names of the run.** Containers and networks have names with the prefix `vakr-acc06-`, the run and the group, and each group removes its own in its exit trap. Until 2027-01-01 the names were fixed, so only one run could go on a host (E.92).
7. **Found and fixed with the harness: the unclean-stop incident under bursty appends** (SPOOL-T08). Poll results reach the spool in bursts. S4c removed one poll's 43 records, appended about 2 s after a quiet spell, and recovery reported 13 records in a range that ended 1 s after the last durable record, so it missed the lost burst. The incident now counts the busiest fsync interval among the newest records and runs from the last durable record to the recovery that found it (Appendix E.24 "Unclean stop", E.36 decision 4).
8. **S0 signs the package under test with a throwaway key.** The release key has a passphrase and signs only published releases, and a pre-release test must not wait for publication. The harness makes an ed25519 key outside the mounted work directory, signs the package's `SHA256SUMS` with it, deletes the private half, and appends its public half to the previous release's `/opt/vakr/share/release-signers` on the node only. The package under test ships the release key alone, so the test key is gone once the update lands, and the scenario checks that. The previous release itself is verified with the real key. Updating with `--file` runs the same verification, backup, install, hooks, and rollback as an online update; `make github-update-test` covers the download after publication (E.36 decision 5).
9. **Found with S0 and fixed: a self-update restarted the collector twice.** The package's `postinst` restarts `vakr.target`, and self-update's own post-install hooks restarted it again (`cmd_selfupdate._updater`). On the first S0 run (2026-10-27) the new collector ran 1.7 s before the second stop, and the two restarts cost about 3 s of collection each. The hooks no longer restart; only a rollback does, after it restores files. The updater that runs an update is the one already installed, so an update from an earlier release still restarts twice. S0's first leg credits each restart to the package or to that updater's restart hook, and its second leg reinstalls the package with its own updater, which must restart the collector once (E.36 decision 6).
10. **Found with S0 and fixed: an explicit reinstall installed nothing.** The first reinstall leg finished in 8 s with no restart, and the throwaway signer was still trusted: `apt-get install` of the installed version reports "already the newest version" and exits 0 without touching the package, so self-update recorded success. The installer now passes `--reinstall` (UPD-004, E.36 decision 7).

Decided by the owner (2026-12-03):

11. **The node sets its own ICMP range.** The collector's startup check needs the `vakr` group inside `net.ipv4.ping_group_range` (ICMP-012). Docker opens that range in each container it starts, but not when Docker itself runs in a user namespace, as it does nested in an unprivileged LXC container. There the node kept the kernel default, which admits no group, the collector stopped with exit 78, and every check that needs a running collector failed. The node's `docker run` now passes `--sysctl "net.ipv4.ping_group_range=0 65535"`, one option (`ICMP_RANGE_OPT` in `packaging/container/testlib.sh`) shared with the package tests and the two-position tests. The other choice, applying inside the node the fix that `vakr doctor` prints, was not taken: the option is the smaller change, and it gives the node what Docker gives it on an ordinary host.

From the lost-poll investigation (2026-12-03 and 2026-12-04):

12. **Found and fixed: the harness logged a stop up to 1 s late.** One run of eight on 2026-12-03 failed with "silent loss" for one S3 slot. No poll was lost. The harness read the time with `date +%s%6N`. Ubuntu 26.04's `date` is uutils coreutils 0.10. It drops the leading zeros of the nanoseconds before it cuts six digits. In the first 0.1 s of each second it therefore reads up to 0.98 s late. The harness logged S3's restart at …400.520 s. The Docker host's journal shows the restart reaching the node at …400.052 s. The stopping collector stamped its last health report at …400.059 s. Both come before the slot at …400.483 s, which the stopped scheduler rightly never polled. The late time placed that slot inside the run. With the true time, the same evidence passes. `now_us` now reads bash's `EPOCHREALTIME`, and `tests/system/resilience/test_lib.py` reads it across a second boundary (E.36 decision 8).
13. **S3 restarts the collector during a poll** (owner, 2026-12-03). Before, the restart fell wherever the checks before it ended. A clean stop with a poll in flight, while the store refused writes, was tested only by chance. S3 now waits with `mid_poll` (0.3 s after a device's slot), as S1 does. The run fails unless systemd's stop fell inside that poll and the poll is stored after the release. The wait for a slot can use the rest of `RESIL_OUTAGE`. The lock is then held until the restart's checks pass, and S3 notes how long the store was unavailable. `tests/unit/app/collector/test_col_stop_in_flight.py` follows the same path in `make check`, without timing luck (E.36 decision 9).
14. **Found with S3 and fixed: a stop during the outage was slow.** Stop to ready took 31 to 33 s in four runs. Nothing was lost. Once told to stop, the ingester still made every write attempt left in its cycle, each waiting out the 5 s busy timeout, and upkeep started every pass that was due. Now a stop ends the retries and the backoff at once. A write already in flight finishes, the stop makes one last attempt, and upkeep starts no further pass. After the fix, stop to ready took 8.6 to 11.8 s in five runs (E.36 decision 10).

## When it fails

A failing run copies the node's journal, `vakr status --json`, `vakr check health`, and incidents, and the simulator's log, into `logs/` in the group's folder, `dist/resilience-test/run-<run>/<group>/`, before it removes the containers; the run log (`events.tsv`), the stored polls (`polls.tsv`), the incidents (`incidents.jsonl`), and S0's `vakr self-update` output (`self-update.log`) stay in that folder too. Only the copies of packages are removed. Old run folders stay until you remove them. `RESIL_KEEP=1` keeps the containers for `docker exec vakr-acc06-<run>-<group>-node ...`. Remove them afterwards with `docker rm --force` and `docker network rm`, with the names that the run printed.

S3's check that the stop came while a poll ran has about 500 ms of margin after `mid_poll`'s wait. A stalled Docker daemon can use it up and fail the run with the printed note, with no fault in the product.

Docker can refuse to start a container with `unable to create session key: disk quota exceeded`. Then the host has no kernel keys left for the user that Docker runs as. When Docker itself runs in a container without root rights on its host, that limit is 200 keys by default (`/proc/sys/kernel/keys/maxkeys`, and `/proc/key-users` shows how many are in use). The nodes of vakr's tests ask for none (`NO_KEYS_OPT` in `packaging/container/testlib.sh`), so look for booted containers of something else: each service that runs in one holds about two. Run the test again when they have ended.
