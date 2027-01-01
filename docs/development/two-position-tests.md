# Two-position system tests

`make mpos-test` runs MPOS-T01 to MPOS-T05, MPOS-T07, MPOS-T08, MPOS-T11 and MPOS-T12 (blueprint 27.5), or MPOS-T06, against the packaged product: two complete vakr nodes, `east` and `west`, and a simulated IOS XE fleet, in containers, with traffic cut and delayed between them. It is opt-in and never part of `make check`. The design it tests is ADR-024, "two positions" (blueprint Appendix C and 27.5; M5 part A records it in `docs/adr/`).

Contents:

- [Running it](#running-it)
- [What it builds](#what-it-builds)
- [What each test checks](#what-each-test-checks)
- [Checks that wait for M5 parts A and B](#checks-that-wait-for-m5-parts-a-and-b)
- [Decisions](#decisions)
- [When it fails](#when-it-fails)

## Running it

You need Docker with privileged containers (systemd as PID 1, nftables, and `tc` inside the nodes), uv, curl, and outbound HTTPS to the Ubuntu archive and PyPI.

```console
$ make mpos-test MPOS_QUICK=1                        # about 7 minutes, plus the package build
$ make mpos-test                                     # the full run: 100 devices, a 10-minute partition
$ make mpos-test MPOS_QUICK=1 DEB=dist/vakr_<version>_amd64.deb   # skip the package build
$ make mpos-test MPOS_QUICK=1 MPOS_FEATURES=roles,replication     # the whole of M5
$ make mpos-test MPOS_QUICK=1 MPOS_FEATURES=roles,replication,promote   # and MPOS-T05 (M6)
$ make mpos-test MPOS_QUICK=1 MPOS_FEATURES=roles,replication MPOS_OLD_DEB=dist/vakr_<old>_amd64.deb   # MPOS-T06 alone
```

| Variable | Default | Quick (`MPOS_QUICK=1`) | Meaning |
|---|---|---|---|
| `DEB` | build one with `packaging/build-deb.sh dist/mpos-test` | | The package to test |
| `MPOS_PARTITION_SECONDS` | 600 | 120 | How long MPOS-T01 keeps the partition |
| `MPOS_HOLD_SECONDS` | 300 | 120 | MPOS-T01's composite window, MPOS-T02's backfill window, and MPOS-T03's outage |
| `MPOS_DEVICES` | 100 | 8 | Simulated devices (2 to 100); west is cut from the first half. A quarter are switches, at most 20: 100 devices are the MVP reference fleet, 80 routers and 20 switches |
| `MPOS_FEATURES` | none | none | `roles`, `replication`: turn on the checks that need M5 parts A and B; `promote` (with both) runs MPOS-T05 |
| `MPOS_OLD_DEB` | none | none | The package that both nodes start on. The run then is MPOS-T06 alone: `DEB` is the update |
| `MPOS_UPDATE_FIRST` | `primary` | `primary` | With `MPOS_OLD_DEB`: which node updates first, `primary` or `peer` |
| `MPOS_KEEP` | 0 | 0 | 1 keeps the containers afterwards, to look inside with `docker exec`, and the run's image tag `vakr-systemd-test:run-<pid>`: remove it by name when done |

The **Two positions** GitHub workflow (`.github/workflows/mpos.yml`) runs quick mode by hand only (Actions → Two positions → Run workflow), with an optional features list. It uploads the logs when it fails.

Each check prints `PASS`, `FAIL`, or `SKIP` with the reason, as the package tests do, and the run ends with a summary. Any `FAIL` makes it exit 1.

## What it builds

| Container | Networks and addresses | What runs |
|---|---|---|
| `vakr-mpos-sim` | device network, `172.29.71.2` and one address per device from `172.29.71.40`, and `172.29.71.39` for MPOS-T07's device | snmpsim, from the `uv.lock` wheel with its hash checked, answering every device's SNMP on its own address; the kernel answers ICMP |
| `vakr-mpos-east` | inter-position `172.29.70.20`, device `172.29.71.20` | the package, booted with systemd: `vakr-collector`, `vakr-api` |
| `vakr-mpos-west` | inter-position `172.29.70.30`, device `172.29.71.30` | the same |

`tests/system/mpos/simdata.py` writes the fleet on the host from the simulator dataset (ADR-034): one snmpsim data file per device, keyed by a community generated for this run, plus the inventory and credentials file both nodes install. The communities exist only in that credentials file (mode 0600) and in the data file names under `dist/mpos-test/fleet/`, never on a command line or in output.

Each node gets its position in `/etc/vakr/conf.d/40-mpos-position.toml`, the same credentials and inventory, and `vakr inventory apply`. The collector name is the container's hostname, `east` or `west`.

Traffic shaping, inside the nodes:

| What | How |
|---|---|
| 60 ms between the positions | `tc qdisc replace dev <inter-position interface> root netem delay 30ms` on each node |
| West's path to the devices | `netem delay 60ms` on west's device interface, so west's RTT to every device is about 60 ms and east's about 0 |
| A cut | an nftables table that drops everything arriving from the listed addresses (input hook only); deleting the table heals it. Requests still leave and nothing comes back, so the collectors see timeouts, as across a real partition |

`tests/system/mpos/probe.py` runs inside a node with the package's own interpreter and reads what that node knows: `vakr status --json`, the latency history over the API socket, and per-collector row and distinct-UUID counts from `telemetry.db`, opened read-only.

## What each test checks

The tests run in this order after a warm-up in which both nodes must show every device Active.

| Test | Steps | Checks without features | Checks with `roles,replication` |
|---|---|---|---|
| MPOS-T04 | The delays above are on from the start. | Each node's own median RTT to a device: east under 15 ms, west 45 to 90 ms. Each node's latency history has one series per position, with no position or collector twice. | After one window, each node also shows the other's series beside its own, each with its own RTT. |
| MPOS-T01 | Cut east from west, and west from half the devices, for `MPOS_PARTITION_SECONDS`. | East still shows every device Active. West shows the cut devices down from west, and the others Active. Both nodes kept polling. Each group of devices is one check, which names any device that fails. | Before the heal, each node's `vakr check health` is WARNING, with the replication lag past E.13's 5 minutes and short of its 30 (only for a cut of 300 to 1,500 s). After east-west heals (west's device cut kept for one window), west's composite for the cut devices reads "Reachable from east only". |
| MPOS-T02 | Heal everything. | Neither node holds a duplicate observation UUID. | Each node holds at least every observation the other's collector had made when the backfill window began, family by family. Each node's observation pull record shows no error, no gap, and every partner collector within 300 s. Oldest-first order is the source log's seq order, asserted by `test_e13_budget_paces_a_backfill_oldest_first`: a packaged node's 50,000-observation pass drains a quick-mode backfill at once, so the harness checks the end state. |
| MPOS-T03 | Cut east (the primary) from west (the peer) for `MPOS_HOLD_SECONDS`. | West kept polling with its last-known inventory. | West refuses an inventory edit with a message naming the primary. |

MPOS-T07, a device that only west reaches (MPOS-009, MPOS-010, E.84), runs after MPOS-T03 with `MPOS_FEATURES=roles,replication`. Otherwise it prints one `SKIP` (`tests/system/mpos/one_side.sh`). It takes 5 to 12 minutes:

| Step | Check |
|---|---|
| Drop on east what the device answers, and add the device on east | East reads "Reachable from west only". East sends to it, and knows no interface of it |
| `vakr device collector east off` on east | East has its interfaces, which west discovered. The device's page on east shows west's traffic (`probe.py figures`). The run prints how long both took |
| Wait one window (`MPOS_HOLD_SECONDS`) | East sent no packet to the device. It is active on east, and its state has no "Reachable from" |

MPOS-T08, a check from both collectors (MPOS-011, E.85), runs after MPOS-T03 and needs `MPOS_FEATURES=roles,replication` (`tests/system/mpos/check.sh`):

| Step | Check |
|---|---|
| `vakr device check` of one device, on east and then on west | Each node shows both answers with SNMP: east's ping in under 15 ms, west's in 45 to 90 ms. West, the peer, takes the command |
| The same with `--from west` on east | Only west answers |
| Cut east from half the devices | On each node, west still answers, and east says "no answer to 3 pings" |
| Cut the nodes from each other | Each node answers for itself and says that the other node can't be reached, within a minute |
| Heal | The record of the device has the version that it had: a check changes nothing |

MPOS-T11, a collector is retired and restored (MPOS-012, E.89), runs after MPOS-T07 and needs `MPOS_FEATURES=roles,replication` (`tests/system/mpos/retire.sh`). vakr takes a stopped collector as gone after 10 minutes. The harness runs the commands that look at it through `soon.py`, which makes that 5 seconds in this one process. No option of vakr does so:

| Step | Check |
|---|---|
| Add a device on east, and turn east off for it. `vakr collector retire west` and `retire east` on east, `retire west` on west | Each is refused: west still reports; a node can't retire its own; west is a peer, and names the primary |
| Stop west's collector, and retire it | East still refuses: no collector would poll the device. The message has the command |
| Turn east on for the device and west to Ping only, and retire west | No state on east names west. The graph of a device keeps west's line |
| Start west's collector again | West says once in its log that it is retired, and polls nothing for 45 seconds. `vakr check health` warns on both nodes |
| `vakr collector restore west` on east | West polls again, east names it again, and the device is still Ping only for west |

MPOS-T12, a collector is added (MPOS-013, E.90), runs in two parts, with MPOS-T08 between them, because the first traffic takes minutes (`tests/system/mpos/add.sh`):

| Step | Check |
|---|---|
| Retire west, and add it again on east with `--start off` | The command prints the steps and a token. A third collector is refused. The old token has another label, so east names it and does not revoke it |
| Empty west's node, and run the printed steps there | Both nodes know one collector west, with the ID that was printed. West copies the fleet, and polls nothing for 45 seconds |
| Turn west on for one device, and east off. Then MPOS-T08 | The device's page on east shows west's traffic. Every other device is Off at west |
| Retire west, and start its collector again | Its token is revoked. West learns from the refusal that it is retired, and polls nothing |
| Add west again, On for every device, and build its node | West has the new ID and shows every device Active. MPOS-T05 goes on with this pair |

The two add 6 to 8 minutes to a run.

MPOS-T05, losing the primary (ADR-024 decisions 23 to 30, E.39), runs last, and only with `MPOS_FEATURES=roles,replication,promote`. Otherwise it prints one `SKIP` (`tests/system/mpos/promote.sh`):

| Step | Check |
|---|---|
| With east answering, `vakr node promote --yes` on west | Refused, exit 1, "still answers" and the `--force` remedy; nothing changed |
| Cut east from west; `vakr node promote --yes` on west | It reports the newest metadata pull, and west's `vakr node status --json` says `primary` |
| Edit the inventory on west (the new primary) and on east (the old primary, cut off) | Both `vakr inventory apply` runs succeed: two primaries accept edits |
| Heal | Within one window, `vakr check health` on each node says "two primaries" (CRITICAL), and both still show every device Active. West may take up to two poll intervals: its collector restarted at the promote (E.48 #6) |
| `vakr node demote --yes` on east | East becomes a peer of west (its old `peer_url`) |
| Wait | Within one window, east's replicated-metadata digest equals west's (`probe.py digest`, run as `vakr`); the resync marker is gone; east's report lists replaced device rows, at least one audited edit, the fork point, and a backup; neither node reports two primaries any more; east shows every device Active |

The command output of the promote, refusal, and demote steps is printed indented under the run, so a failing step shows what the command said.

MPOS-T06, updating a pair (E.13 decision 6, E.42 decision 15), runs alone, when `MPOS_OLD_DEB` names the package that both nodes start on (`tests/system/mpos/update.sh`). Run it twice: the second time with `MPOS_UPDATE_FIRST=peer`.

| Step | Check |
|---|---|
| On the old release, mark an interface High priority on east. On a release before 0.10, which still takes a lone rate, also give a second one a download rate alone | West copies the changes: the two digests are equal |
| Update one node | Its services run, and from a release before 0.10 its migration fills the blank upload rate (metadata migration 0014). West's metadata pull record says to run the same release on both nodes. The other node keeps its copy, with the rate still blank; both go on polling, and both show every device Active. When the update has no metadata migration, both nodes keep one schema, and west's next pull works instead (E.13 decision 6). From 0.12.0 on, each node comes to hold every observation that the other has made by then (E.57 decision 12) |
| With the primary updated first: mark a second interface Primary, and set a third device to Ping (metadata migration 0015) in east's `inventory.toml`, which manages the fleet | West keeps its copy for one metadata pull: the old mark, and the third device still `enabled`. With one schema on both nodes, west copies both changes: the digests are equal, and the third device is in Ping |
| Update the other node. With the peer updated first, set the third device to Ping on east now | The digests are equal again. The mark is High priority on both, both have both rates, and both hold the third device in Ping. From a release before 0.9.0, the old release stores High priority as `primary`. The state check reads `own_admin_state`, so the old release is 0.9.0 or later |
| Rediscover a device on east | Interfaces become Primary by their description, and west copies them |

## Checks that wait for M5 parts A and B

Without `MPOS_FEATURES`, the nodes run as two independent single nodes with the same inventory, and the checks above that need roles or replication print `SKIP` with the part they wait for. `roles` (part A) makes east the metadata primary and west the peer, and exchanges replication tokens in `configure_roles` (`tests/system/mpos/lib.sh`). That function follows part A's contract ([two positions](../operations/two-positions.md), ADR-024):

- **Roles:** `[node] role`, `position`, and, on west, `primary_url = "https://172.29.70.20"`. East also gets `peer_url = "https://<west's address>"`, so each node pulls the other's observations (part B); the `replication` feature turns on the checks that depend on it.
- **Tokens:** each node runs `vakr replication token create mpos-<partner>`, and the token goes into the partner's `/etc/vakr/secrets/replication.token` (mode 0640, `root:vakr`). It is never printed.
- **HTTPS between the nodes:** vakr-api listens on plain HTTP on loopback, as in production, so the harness puts `tests/system/mpos/tlsproxy.py` in front of it on each node's inter-position address, port 443. It is a test-only TLS terminator standing in for the operator's reverse proxy.
  - `tlsproxy.py gen` makes, on the host, a test CA and one server certificate per address (SAN = the address). They meet the strict X.509 profile (EGRESS-003).
  - Each node trusts the CA in `/etc/vakr/tls/ca.d/mpos-test.pem`. vakr's own TLS checks are unchanged, and no option weakens them.
- **West starts empty:** with `roles`, west installs `inventory.toml` but does not apply it. It copies east's inventory by the metadata pull, as a real peer does; applying it would give the same names other UUIDs, which the pull refuses.

## Decisions

These were decided with the harness (2026-10-22):

1. **Opt-in.** Two booted nodes, a partition, and package installs take minutes, need privileged Docker, and reach the Ubuntu archive and PyPI. `make check` needs no Docker and reaches the network only for the dependency audit's vulnerability lookup, and the workflow runs only by hand.
2. **Real intervals.** The collector's test-only interval override (`ServiceTimings.poll_interval_override_s`) is settable from code only, never from configuration, so a packaged node cannot use it. Quick mode sets every device's `interval = "30s"` in the inventory instead, which is the shortest interval the product allows (Appendix E.18). That is why quick mode still needs about 7 minutes with a prebuilt package (`DEB=`): package installs, discovery, several polls, and two windows of 120 s, plus one more window for each of MPOS-T01's composite and MPOS-T02's backfill once `replication` is on.
3. **Where the 60 ms goes.** MPOS-T04 asks for 60 ms between the positions, which the inter-position netem provides. Latency graphs measure each position's RTT to the devices, though, which that delay does not touch. So west's path to the devices also gets 60 ms. The positions then see clearly different RTTs to the same device, and a merged series would show up as a value between them.
4. **The composite needs the other node's evidence.** MPOS-T01 asks for "Reachable from east only" on west while the nodes are cut from each other. East's evidence can reach west only by replication, which cannot cross the cut, and evidence from before the cut ages out. So the harness heals east-west first, keeps west's device cut for one window, and then checks the composite. **Contradiction recorded; choice:** the order above, which keeps both parts of MPOS-T01 testable.
5. **Counts with ongoing polling.** MPOS-T02 compares row counts while both collectors keep polling, so exact equality never holds at one instant. The harness snapshots the source's per-collector counts, waits one window, and requires the receiver to hold at least that many of the source collector's rows in every family, and both nodes to hold no duplicate UUIDs.
6. **One responder, many addresses.** snmpsim answers by community, so one responder bound to every device address serves the whole fleet, and per-device cuts are per-address firewall rules. Its Python and pysnmp come from the package itself (`dpkg-deb -x`), and snmpsim, pure Python, from the wheel `uv.lock` pins, with its SHA-256 checked.
7. **Cuts drop what arrives, not what leaves.** An nftables drop in the output hook makes the collector's own sends fail. vakr reports that, rightly, as its collector degraded (OBS-003), and then every device reads "Unknown — collector degraded" instead of the cut ones Down. A real partition loses packets in the network, so the harness drops only in the input hook: requests leave, nothing comes back, and the collector sees timeouts.
8. **Fixed names.** Containers and networks have literal names (`vakr-mpos-east`, `vakr-mpos-west`, `vakr-mpos-sim`, `vakr-mpos-inter`, `vakr-mpos-dev`), removed before a run and in its exit trap.

Decided with MPOS-T05 (2026-10-27):

9. **The cut makes the old primary unreachable, not refused.** The nftables cut drops what arrives, so west's check of east times out at TCP connect, which promotion counts as unreachable. A stopped `vakr-api` behind a live reverse proxy would answer 502, which counts as "still answers" and needs `--force`. The harness tests the partition case, which is the one the command exists for.
10. **Edits on both sides.** Each node appends a different `comment` to every device in its own `/etc/vakr/inventory.toml` and applies it. West's edit must survive and east's must be reported as discarded. The two digests are compared through the replica itself (`probe.py digest`), which is exactly what the pull compares.
11. **The digest probe runs as `vakr`.** Opening the metadata store as root could leave root-owned journal files that the services cannot write, so the probe runs under `runuser -u vakr`.

Decided by the owner (2026-12-03):

12. **The nodes set their own ICMP range.** The collector's startup check needs the `vakr` group inside `net.ipv4.ping_group_range` (ICMP-012). Docker opens that range in each container it starts, but not when Docker itself runs in a user namespace, as it does nested in an unprivileged LXC container. There the nodes kept the kernel default, which admits no group, and `vakr-collector` stopped with exit 78 on both. Each node's `docker run` now passes `--sysctl "net.ipv4.ping_group_range=0 65535"`, one option (`ICMP_RANGE_OPT` in `packaging/container/testlib.sh`) shared with the package tests and the resilience tests.

Decided by the Architect (2026-12-11):

13. **The full run cuts 100 devices for 10 minutes,** not 8 devices for 30 (MPOS-T01 in the blueprint changed with it). The harness checks only end states after the cut, so the extra 20 minutes checked nothing more. The backlog grows with the fleet. 100 devices are the MVP reference fleet (2,180 interfaces), so a 10-minute cut builds about a third of E.13's 57,000 observations for 30 minutes of the MVP workload, about 19,000 from east to west. 8 devices (192 interfaces) cut for 30 minutes built about 5,000. Both drain in one 50,000-observation pass. What a 10-minute cut gives up: the 30-minute critical replication lag (E.13) is never reached, and slow problems, such as growing retry state across about 20 failed pulls instead of 60, have less time to show. The cut is long enough to check the 5-minute warning, which the 30-minute run never checked. The quick run keeps 8 devices.
14. **Device addresses start at `.40`,** above the harness's own hosts (`.2`, `.20`, `.30`). From `.11`, a fleet of 10 or more gave device 10 east's address and device 20 west's; the resilience harness, with its node at `.20`, shares the fleet code.

## When it fails

A failing run copies each node's journal, `vakr status --json`, row counts, and firewall rules, and the simulator's log, into `dist/mpos-test/logs/` before it removes the containers. `MPOS_KEEP=1` keeps the containers for `docker exec vakr-mpos-west ...`. Remove them afterwards with `docker rm --force vakr-mpos-east vakr-mpos-west vakr-mpos-sim` and `docker network rm vakr-mpos-inter vakr-mpos-dev`.
