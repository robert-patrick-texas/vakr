# Two-position system tests

`make mpos-test` runs MPOS-T01 to MPOS-T08, MPOS-T11 and MPOS-T12 (blueprint 27.5) against the packaged product: pairs of complete vakr nodes, `east` and `west`, each pair with a simulated IOS XE fleet, in containers, with traffic cut and delayed between them. The tests run in groups, side by side. It is opt-in and never part of `make check`. The design it tests is ADR-024, "two positions". How the harness works is decided in [Appendix E.91](../../tool-blueprint.md#e91-the-two-position-test-in-groups).

Contents:

- [Running it](#running-it)
- [The groups](#the-groups)
- [What it builds](#what-it-builds)
- [What each test checks](#what-each-test-checks)
- [What each wait and each hold proves](#what-each-wait-and-each-hold-proves)
- [Without roles or replication](#without-roles-or-replication)
- [Decisions](#decisions)
- [When it fails](#when-it-fails)

## Running it

You need Docker with privileged containers (systemd as PID 1, nftables, and `tc` inside the nodes), uv, curl, and outbound HTTPS to the Ubuntu archive and PyPI.

```console
$ make mpos-test DEB=dist/vakr_<version>_amd64.deb                 # the release's size, about 11 minutes
$ make mpos-test                                                   # the same, and it builds the package first
$ make mpos-test MPOS_QUICK=1                                      # a small fleet and a short cut, about 9 minutes
$ make mpos-test MPOS_SIZE=night                                   # the long cut of the night
$ make mpos-test MPOS_GROUPS=side,add                              # these two groups alone
$ make mpos-test MPOS_OLD_DEB=dist/vakr_<old>_amd64.deb MPOS_UPDATE_FIRST=both   # MPOS-T06, in both orders
```

| Variable | Default | Meaning |
|---|---|---|
| `DEB` | build one with `packaging/build-deb.sh` | The package to test |
| `MPOS_SIZE` | `release` | The size of the group `cut`, in the table below |
| `MPOS_QUICK` | 0 | 1 is the same as `MPOS_SIZE=quick` |
| `MPOS_GROUPS` | `cut,side,retire,add`; with `MPOS_OLD_DEB`, `update` | The groups to run |
| `MPOS_PARTITION_SECONDS` | the size's | How long MPOS-T01 keeps the partition |
| `MPOS_DEVICES` | the size's for `cut`, 8 for the others | Simulated devices of each group (2 to 100). West is cut from the first half. A quarter are switches, at most 20: 100 devices are the MVP reference fleet, 80 routers and 20 switches |
| `MPOS_FEATURES` | `roles,replication,promote` | What the nodes know of each other; `none` for [two single nodes](#without-roles-or-replication) |
| `MPOS_OLD_DEB` | none | The package that both nodes of the group `update` start on. `DEB` is the update |
| `MPOS_UPDATE_FIRST` | `primary` | Which node updates first: `primary`, `peer`, or `both`, which runs both orders side by side |
| `MPOS_KEEP` | 0 | 1 keeps the containers, networks and work folder afterwards, to look inside with `docker exec`, and the run's image tag `vakr-systemd-test:run-<run>`. Remove them by name when done |

| Size | Devices | Polls | The cut |
|---|---|---|---|
| `release` | 100 | each 30 s | 330 s, and on until both nodes warn of the replication lag |
| `night` | 100 | each 60 s | 600 s |
| `quick` | 8 | each 30 s | 120 s, so the warning of the lag is not checked |

The other groups have 8 devices, unless `MPOS_DEVICES` sets another number, each polled each 30 s.

The **Two positions** GitHub workflow (`.github/workflows/mpos.yml`) runs the quick size by hand only (Actions → Two positions → Run workflow).

Each check prints `PASS`, `FAIL`, or `SKIP` with the reason, as the package tests do. Each scenario ends with a `TIME` line. The run prints the log of each group as the group ends, then one summary: each group's result, the time of each scenario, and each check that failed. It exits 0 only when every group passed, 1 when one did not, and 2 when it could not start.

## The groups

Each group has its own two nodes, simulator, networks and log, so the groups don't wait for each other.

| Group | Tests, in this order |
|---|---|
| `cut` | MPOS-T04, MPOS-T01, MPOS-T03 during the same cut, MPOS-T02 |
| `side` | MPOS-T07, MPOS-T05 |
| `retire` | MPOS-T11 |
| `add` | MPOS-T12 to its first traffic, MPOS-T08, the rest of MPOS-T12 |
| `update` | MPOS-T06. With `MPOS_UPDATE_FIRST=both` it is two groups, `update-primary` and `update-peer` |

`tests/system/mpos/groups.sh` starts the groups, and `tests/system/mpos/run.sh` is one of them. Two runs can go on one host: every name has the number of the run and the name of the group.

## What it builds

| Container | Addresses | What runs |
|---|---|---|
| `vakr-mpos-<run>-<group>-sim` | `.2` of the device network, one address per device from `.40`, and `.39` for the device of MPOS-T07, T11 and T12 | snmpsim, from the `uv.lock` wheel with its hash checked, answering every device's SNMP on its own address; the kernel answers ICMP |
| `vakr-mpos-<run>-<group>-east` | `.20` of the inter-position and of the device network | the package, booted with systemd: `vakr-collector`, `vakr-api` |
| `vakr-mpos-<run>-<group>-west` | `.30` of both | the same |

The networks are `vakr-mpos-<run>-<group>-inter`, between the positions, and `-dev`, to the devices. Each takes the first free `/24` from `172.29.100.0` to `172.29.163.0`.

`tests/system/mpos/simdata.py` writes the fleet on the host from the simulator dataset (ADR-034): one snmpsim data file per device, keyed by a community generated for this run, plus the inventory and credentials file both nodes install. The communities exist only in that credentials file (mode 0600) and in the data file names under `dist/mpos-test/<run>/work/<group>/fleet/`, never on a command line or in output.

Each node gets its position in `/etc/vakr/conf.d/40-mpos-position.toml`, the same credentials and inventory, and `vakr inventory apply`. The collector name is the container's hostname, `east` or `west`.

Traffic shaping, inside the nodes:

| What | How |
|---|---|
| 60 ms between the positions | `tc qdisc replace dev <inter-position interface> root netem delay 30ms` on each node |
| West's path to the devices | `netem delay 60ms` on west's device interface, so west's RTT to every device is about 60 ms and east's about 0 |
| A cut | an nftables table that drops everything arriving from the listed addresses (input hook only); deleting the table heals it. Requests still leave and nothing comes back, so the collectors see timeouts, as across a real partition |

`tests/system/mpos/probe.py` runs inside a node with the package's own interpreter and reads what that node knows: `vakr status --json`, the latency history over the API socket, and per-collector row and distinct-UUID counts from `telemetry.db`, opened read-only.

## What each test checks

Every group starts with a warm-up in which both nodes must show every device Active. "With `roles,replication`" is every run that doesn't set `MPOS_FEATURES`.

| Test | Steps | Checks without features | Checks with `roles,replication` |
|---|---|---|---|
| MPOS-T04 | The delays above are on from the start. Wait until each node has three probes of each position. | Each node's own median RTT to a device: east under 15 ms, west 45 to 90 ms. Each node's latency history has one series per position, with no position or collector twice. | Each node also shows the other's series beside its own, each with its own RTT. |
| MPOS-T01 | Cut east from west, and west from half the devices, for the size's time. | East still shows every device Active. West shows the cut devices down from west, and the others Active. Both nodes kept polling. Each group of devices is one check, which names any device that fails. | Before the heal, each node's `vakr check health` is WARNING, with the replication lag past E.13's 5 minutes and short of its 30 (only for a cut of 300 to 1,500 s). After east-west heals, with west's device cut kept, west's composite for the cut devices reads "Reachable from east only". |
| MPOS-T03 | At the end of the same cut, before the heal. | West still polls with its last-known inventory: a new poll comes. | West refuses an inventory edit with a message naming the primary. |
| MPOS-T02 | Heal everything. | Neither node holds a duplicate observation UUID. | Each node comes to hold at least every observation the other's collector had made when everything was healed, family by family. Then a hold of 70 s. After it, each node's observation pull record shows two more good pulls, and of every partner collector an observation younger than the hold. No pull failed since the backfill, and the record shows no error and no gap. Oldest-first order is the source log's seq order, asserted by `test_e13_budget_paces_a_backfill_oldest_first`: a packaged node's 50,000-observation pass drains the backfill at once, so the harness checks the end state. |

MPOS-T07, a device that only west reaches (MPOS-009, MPOS-010, E.84), is the first of the group `side` (`tests/system/mpos/one_side.sh`):

| Step | Check |
|---|---|
| Drop on east what the device answers, and add the device on east | East reads "Reachable from west only". East sends to it, and knows no interface of it |
| `vakr device collector east off` on east. 15 s later the count of what east sends to the device starts again | East has its interfaces, which west discovered. The device's page on east shows west's traffic (`probe.py figures`). The run prints how long both took |
| Wait 70 s more | East sent no packet to the device since the count started. It is active on east, and its state has no "Reachable from" |

MPOS-T08, a check from both collectors (MPOS-011, E.85), runs in the group `add`, between the two parts of MPOS-T12 (`tests/system/mpos/check.sh`):

| Step | Check |
|---|---|
| `vakr device check` of one device, on east and then on west. Before each check west sends the device a packet, so that its kernel knows the hardware address: to ask for it takes one more round trip | Each node shows both answers with SNMP: east's ping in under 15 ms, west's in 45 to 90 ms. West, the peer, takes the command |
| The same with `--from west` on east | Only west answers |
| Cut east from half the devices | On each node, west still answers, and east says "no answer to 3 pings" |
| Cut the nodes from each other | Each node answers for itself and says that the other node can't be reached, within a minute |
| Heal | The record of the device has the version that it had: a check changes nothing |

MPOS-T11, a collector is retired and restored (MPOS-012, E.89), is the group `retire` (`tests/system/mpos/retire.sh`). vakr takes a stopped collector as gone after 10 minutes. The harness runs the commands that look at it through `soon.py`, which makes that 5 seconds in this one process. No option of vakr does so:

| Step | Check |
|---|---|
| Add a device on east, and turn east off for it. `vakr collector retire west` and `retire east` on east, `retire west` on west | Each is refused: west still reports; a node can't retire its own; west is a peer, and names the primary |
| Wait until the graph of a device on east has west's line. Then stop west's collector, and retire it | East still refuses: no collector would poll the device. The message has the command |
| Turn east on for the device and west to Ping only, and retire west | No state on east names west. The graph of a device keeps west's line |
| Start west's collector again | West says once in its log that it is retired, and polls nothing for 70 seconds. `vakr check health` warns on both nodes |
| `vakr collector restore west` on east | West polls again, east names it again, and the device is still Ping only for west |

MPOS-T12, a collector is added (MPOS-013, E.90), is the group `add`. It runs in two parts, with MPOS-T08 between them, because the first traffic takes minutes (`tests/system/mpos/add.sh`):

| Step | Check |
|---|---|
| Add a device on east. Retire west, and add it again on east with `--start off` | The command prints the steps and a token. A third collector is refused. The old token has another label, so east names it and does not revoke it |
| Empty west's node, and run the printed steps there | Both nodes know one collector west, with the ID that was printed. West copies the fleet, and polls nothing for 70 seconds |
| Turn west on for one device, and east off. Then MPOS-T08 | The device's page on east shows west's traffic. Every other device is Off at west |
| Retire west, and start its collector again | Its token is revoked. West learns from the refusal that it is retired, and polls nothing |
| Add west again, On for every device, and build its node | West has the new ID and shows every device Active |

MPOS-T05, losing the primary (ADR-024 decisions 23 to 30, E.39), is the second of the group `side`. It needs `promote` in `MPOS_FEATURES`. Without it, it prints one `SKIP` (`tests/system/mpos/promote.sh`):

| Step | Check |
|---|---|
| Wait until the two digests are equal. With east answering, `vakr node promote --yes` on west | Refused, exit 1, "still answers" and the `--force` remedy; nothing changed |
| Cut east from west; `vakr node promote --yes` on west | It reports the newest metadata pull, and west's `vakr node status --json` says `primary` |
| Edit the inventory on west (the new primary) and on east (the old primary, cut off) | Both `vakr inventory apply` runs succeed: two primaries accept edits |
| Heal | Within 5 minutes, `vakr check health` on each node says "two primaries" (CRITICAL), and both still show every device Active. West may take up to two poll intervals: its collector restarted at the promote (E.48 #6) |
| `vakr node demote --yes` on east | East becomes a peer of west (its old `peer_url`) |
| Wait | Within 5 minutes, east's replicated-metadata digest equals west's (`probe.py digest`, run as `vakr`); the resync marker is gone; east's report lists replaced device rows, at least one audited edit, the fork point, and a backup; neither node reports two primaries any more; east shows every device Active |

The command output of the promote, refusal, and demote steps is printed indented under the run, so a failing step shows what the command said.

MPOS-T06, updating a pair (E.13 decision 6, E.42 decision 15), is the group `update`. It needs `MPOS_OLD_DEB`, the package that both nodes start on (`tests/system/mpos/update.sh`). Run it in both orders, with `MPOS_UPDATE_FIRST=both`.

| Step | Check |
|---|---|
| On the old release, mark an interface High priority on east. On a release before 0.10, which still takes a lone rate, also give a second one a download rate alone | West copies the changes: the two digests are equal |
| Update one node | Its services run, and from a release before 0.10 its migration fills the blank upload rate (metadata migration 0014). West's metadata pull record says to run the same release on both nodes. The other node keeps its copy, with the rate still blank; both go on polling, and both show every device Active. When the update has no metadata migration, both nodes keep one schema, and west's next pull works instead (E.13 decision 6). From 0.12.0 on, each node comes to hold every observation that the other has made by then (E.57 decision 12) |
| With the primary updated first: mark a second interface Primary, and set a third device to Ping (metadata migration 0015) in east's `inventory.toml`, which manages the fleet | West keeps its copy for one metadata pull: the old mark, and the third device still `enabled`. With one schema on both nodes, west copies both changes: the digests are equal, and the third device is in Ping |
| Update the other node. With the peer updated first, set the third device to Ping on east now | The digests are equal again. The mark is High priority on both, both have both rates, and both hold the third device in Ping. From a release before 0.9.0, the old release stores High priority as `primary`. The state check reads `own_admin_state`, so the old release is 0.9.0 or later |
| Rediscover a device on east | Interfaces become Primary by their description, and west copies them |

## What each wait and each hold proves

A wait looks each 2 seconds and ends when the event is there. It is right for something that must happen, and it fails when its limit is over. Something that must NOT happen gets a hold: a fixed time of at least two poll intervals, so that it had the time to happen. Keep this list true when you change one of them.

| Where | Until | What the checks after it prove |
|---|---|---|
| MPOS-T04, wait | each node has three probes of each position, at most 5 minutes | Must happen: each position's own round-trip time, on both nodes. Must not happen: a merged or a split series. It would show in any probe, and three probes are two whole poll intervals |
| MPOS-T01, hold | the cut's time: 330, 600 or 120 s | Must not happen: a device that a node still reaches goes down; a node stops polling. Must happen: the cut devices go down from west. The backlog for MPOS-T02 grows |
| MPOS-T01, wait | both nodes warn of the lag, at most 2 minutes more | Must happen: the warning 5 minutes after the last exchange |
| MPOS-T03, wait | west stores a new poll, at most 3 minutes | Must happen: west polls although its pulls have failed for the whole cut. The refused edit needs no time of its own, only the absent primary |
| MPOS-T01, wait after the heal | each cut device reads "Reachable from east only" on west, at most 5 minutes | Must happen: east's evidence reaches west, and west's view uses it |
| MPOS-T02, wait | each node holds what the other had, at most 5 minutes for each | Must happen: the backfill of the cut, both ways |
| MPOS-T02, hold | 70 s (130 s with 60 s polls): two more pulls | Must not happen: a pull stores a row twice, counts a gap, or fails after the backfill |
| MPOS-T02, wait after the hold | two more pulls came since the backfill, and brought what is new, at most 70 s more | Must happen. Pulls that stopped store nothing twice and count no gap, so without this the hold would prove nothing |
| MPOS-T07, hold of 15 s | east heard of the choice (5 s) and gave up what it had under way | Nothing. It separates the last packet that is right from the first that is wrong |
| MPOS-T07, hold | 70 s after the traffic came: two polls. The count has run since 15 s after the choice | Must not happen: east sends the device a packet, when the choice was made or when it got west's interfaces |
| MPOS-T11, wait | east's graph of a device has west's line, at most 5 minutes | Must happen, so that the line that must stay after the retiring was there before it |
| MPOS-T11, hold of 25 s | west's collector read that it is retired (5 s), ended the polls that it had under way, and the spool stored them (10 s) | Nothing. It separates the last poll that is right from the first that is wrong |
| MPOS-T11 and MPOS-T12, hold | 70 s: two polls | Must not happen: a retired collector polls, and a collector that is Off for each device polls |
| MPOS-T12, 6 s | the stopped collector counts as gone (`soon.py`, 5 s) | Nothing |
| MPOS-T05, first wait | both nodes hold the same metadata, at most 5 minutes | Must happen before the cut: what west has not copied then, it doesn't know as the new primary |
| MPOS-T05, waits | the named state, at most 5 minutes each | Must happen: both nodes report two primaries, the copies converge, and the report goes away. "Every device Active" is read while the conflict is reported |
| MPOS-T06, hold | 75 s: one metadata pull of the peer (each 60 s) | Must not happen: the peer on the old release takes a change of another schema |

## Without roles or replication

With `MPOS_FEATURES=none`, the nodes run as two independent single nodes with the same inventory. Then the group `cut` runs alone, and its checks that need roles or replication print `SKIP`. `roles` makes east the metadata primary and west the peer, and exchanges replication tokens in `configure_roles` (`tests/system/mpos/lib.sh`), as [two positions](../operations/two-positions.md) says:

- **Roles:** `[node] role`, `position`, and, on west, `primary_url = "https://<east's address>"`. East also gets `peer_url = "https://<west's address>"`, so each node pulls the other's observations (part B); the `replication` feature turns on the checks that depend on it.
- **Tokens:** each node runs `vakr replication token create mpos-<partner>`, and the token goes into the partner's `/etc/vakr/secrets/replication.token` (mode 0640, `root:vakr`). It is never printed.
- **HTTPS between the nodes:** vakr-api listens on plain HTTP on loopback, as in production, so the harness puts `tests/system/mpos/tlsproxy.py` in front of it on each node's inter-position address, port 443. It is a test-only TLS terminator standing in for the operator's reverse proxy.
  - `tlsproxy.py gen` makes, on the host, a test CA and one server certificate per address (SAN = the address). They meet the strict X.509 profile (EGRESS-003).
  - Each node trusts the CA in `/etc/vakr/tls/ca.d/mpos-test.pem`. vakr's own TLS checks are unchanged, and no option weakens them.
- **West starts empty:** with `roles`, west installs `inventory.toml` but does not apply it. It copies east's inventory by the metadata pull, as a real peer does; applying it would give the same names other UUIDs, which the pull refuses.

## Decisions

These were decided with the harness (2026-10-22):

1. **Opt-in.** Two booted nodes, a partition, and package installs take minutes, need privileged Docker, and reach the Ubuntu archive and PyPI. `make check` needs no Docker and reaches the network only for the dependency audit's vulnerability lookup, and the workflow runs only by hand.
2. **Real intervals.** The collector's test-only interval override (`ServiceTimings.poll_interval_override_s`) is settable from code only, never from configuration, so a packaged node cannot use it. The fleet's inventory sets `interval = "30s"` instead, the shortest interval the product allows (Appendix E.18).
3. **Where the 60 ms goes.** MPOS-T04 asks for 60 ms between the positions, which the inter-position netem provides. Latency graphs measure each position's RTT to the devices, though, which that delay does not touch. So west's path to the devices also gets 60 ms. The positions then see clearly different RTTs to the same device, and a merged series would show up as a value between them.
4. **The composite needs the other node's evidence.** MPOS-T01 asks for "Reachable from east only" on west while the nodes are cut from each other. East's evidence can reach west only by replication, which cannot cross the cut, and evidence from before the cut ages out. So the harness heals east-west first, keeps west's device cut until west has that evidence, and checks the composite. **Contradiction recorded; choice:** the order above, which keeps both parts of MPOS-T01 testable.
5. **Counts with ongoing polling.** MPOS-T02 compares row counts while both collectors keep polling, so exact equality never holds at one instant. The harness snapshots the source's per-collector counts, and waits until the receiver holds at least that many of the source collector's rows in every family. Two pulls later, neither node may hold a duplicate UUID.
6. **One responder, many addresses.** snmpsim answers by community, so one responder bound to every device address serves the whole fleet, and per-device cuts are per-address firewall rules. Its Python and pysnmp come from the package itself (`dpkg-deb -x`), and snmpsim, pure Python, from the wheel `uv.lock` pins, with its SHA-256 checked.
7. **Cuts drop what arrives, not what leaves.** An nftables drop in the output hook makes the collector's own sends fail. vakr reports that, rightly, as its collector degraded (OBS-003), and then every device reads "Unknown — collector degraded" instead of the cut ones Down. A real partition loses packets in the network, so the harness drops only in the input hook: requests leave, nothing comes back, and the collector sees timeouts.
8. **Fixed names.** *Since 2027-01-01:* each name has the run and the group (#15).

Decided with MPOS-T05 (2026-10-27):

9. **The cut makes the old primary unreachable, not refused.** The nftables cut drops what arrives, so west's check of east times out at TCP connect, which promotion counts as unreachable. A stopped `vakr-api` behind a live reverse proxy would answer 502, which counts as "still answers" and needs `--force`. The harness tests the partition case, which is the one the command exists for.
10. **Edits on both sides.** Each node appends a different `comment` to every device in its own `/etc/vakr/inventory.toml` and applies it. West's edit must survive and east's must be reported as discarded. The two digests are compared through the replica itself (`probe.py digest`), which is exactly what the pull compares.
11. **The digest probe runs as `vakr`.** Opening the metadata store as root could leave root-owned journal files that the services cannot write, so the probe runs under `runuser -u vakr`.

Decided by the owner (2026-12-03):

12. **The nodes set their own ICMP range.** The collector's startup check needs the `vakr` group inside `net.ipv4.ping_group_range` (ICMP-012). Docker opens that range in each container it starts, but not when Docker itself runs in a user namespace, as it does nested in an unprivileged LXC container. There the nodes kept the kernel default, which admits no group, and `vakr-collector` stopped with exit 78 on both. Each node's `docker run` now passes `--sysctl "net.ipv4.ping_group_range=0 65535"`, one option (`ICMP_RANGE_OPT` in `packaging/container/testlib.sh`) shared with the package tests and the resilience tests.

Decided by the Architect (2026-12-11):

13. **The full run cuts 100 devices for 10 minutes,** *since 2027-01-01 at night, and 330 s with 30 s polls at a release (#16),* not 8 devices for 30 (MPOS-T01 in the blueprint changed with it). The harness checks only end states after the cut, so the extra 20 minutes checked nothing more. The backlog grows with the fleet. 100 devices are the MVP reference fleet (2,180 interfaces), so a 10-minute cut builds about a third of E.13's 57,000 observations for 30 minutes of the MVP workload, about 19,000 from east to west. 8 devices (192 interfaces) cut for 30 minutes built about 5,000. Both drain in one 50,000-observation pass. What a 10-minute cut gives up: the 30-minute critical replication lag (E.13) is never reached, and slow problems, such as growing retry state across about 20 failed pulls instead of 60, have less time to show. The cut is long enough to check the 5-minute warning, which the 30-minute run never checked. The quick run keeps 8 devices.
14. **Device addresses start at `.40`,** above the harness's own hosts (`.2`, `.20`, `.30`). From `.11`, a fleet of 10 or more gave device 10 east's address and device 20 west's; the resilience harness, with its node at `.20`, shares the fleet code.

Decided with the groups (2027-01-01, [Appendix E.91](../../tool-blueprint.md#e91-the-two-position-test-in-groups)):

15. **Names and networks of the run.** Two runs, and the groups of one run, go on one host. Nothing looks for a free network first and takes it later: Docker refuses one that overlaps, and the next is tried.
16. **The release's cut is 330 s, with polls each 30 s** (the owner). That is 11 polls of each device, where 10 minutes with 60 s polls are 10, so the backlog is as large. What it gives up is time: about 11 pulls fail in place of 20. The night keeps the 10 minutes.
17. **Small fleets beside the large one.** MPOS-T05, T07, T08, T11 and T12 check roles, choices and messages, which 8 devices show as well as 100. What that gives up: lists of more than one page in these tests. The group `cut` copies and polls 100 devices.
18. **One simulator is enough.** Measured on 2027-01-01: 100 devices each 30 s from two nodes, for 270 s. No poll was missed or late, no SNMP request was sent twice, and the simulator took a fifth of one CPU.
19. **The nodes ask for no kernel keys.** systemd takes two keys of the kernel for each service that it starts. The kernel gives one user 200 by default, and with none left Docker starts no container, of any project. Where Docker runs in an unprivileged container, root there has this limit too. Eight booted nodes reached it. So the nodes of every system test run with `packaging/container/no-kernel-keys.json`, a seccomp profile that refuses the three calls. systemd goes on without them, and vakr uses none.

## When it fails

The summary names each group's log, `dist/mpos-test/<run>/<group>.log`, and each check that failed. A group that fails copies each node's journal, `vakr status --json`, row counts, and firewall rules, and the simulator's log, into `dist/mpos-test/<run>/<group>/` before it removes its containers. `MPOS_GROUPS` runs that group alone.

`MPOS_KEEP=1` keeps the containers, for `docker exec vakr-mpos-<run>-<group>-west ...`. The run's last lines name what stays. Remove it afterwards by name: the containers, then the networks, the image tag, and `dist/mpos-test/<run>`.

A run that is stopped with Ctrl-C or `kill`, of `make` too, removes its containers, networks, image tag and work folder first, in about 10 seconds. One that is killed with `kill -9` can't: remove them by name. "disk quota exceeded" when a container starts means that the kernel's keys are used up (decision 19): look at `/proc/key-users`.
