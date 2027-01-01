# System test with hirdir

`make hirdir-test` runs CFG-025 (blueprint 27.1): vakr with the real [hirdir](https://github.com/robert-patrick-texas/hirdir), both from their packages. The unit tests use a hirdir of their own, held to hirdir's OpenAPI document. This test finds what that one can't know. It is opt-in and never part of `make check`. The rules that it checks are in [Appendix E.43](../../tool-blueprint.md#e43-inventory-from-hirdir-adr-037-part-2).

## Running it

You need Docker with privileged containers, uv, curl, outbound HTTPS to the Ubuntu archive and PyPI, and a package of hirdir.

```console
$ make hirdir-test HIRDIR_DEB=../../hirdir/hirdir/dist/hirdir_<version>_amd64.deb
$ make hirdir-test HIRDIR_DEB=... DEB=dist/vakr_<version>_amd64.deb    # about 17 minutes
```

| Variable | Default | Meaning |
|---|---|---|
| `HIRDIR_DEB` | none; required | hirdir's package: its newest release |
| `DEB` | build one | The package of vakr to test |
| `HIRDIR_KEEP` | 0 | 1 keeps the containers, networks and work folder afterwards, to look inside with `docker exec`, and the run's image tag `vakr-systemd-test:run-<run>`. Remove them by name when done |

Run it when a change touches `[inventory.source]`, when hirdir has a new release, and before a release of vakr that changed either. Use hirdir's newest release. Test an older one only when someone asks for it. Each check prints `PASS` or `FAIL`, and each section the time that it took. A check that looks for a text shows what the command said instead. Any `FAIL` makes the run exit 1, and puts the logs of every container in `dist/hirdir-test/<run>/`.

## What it builds

| Container | What runs |
|---|---|
| `vakr-hirdir-<run>-hirdir` | hirdir's package behind nginx, at `https://hirdir.example.net/inventory`, as hirdir's install guide says |
| `vakr-hirdir-<run>-east`, `-west` | vakr's package on a primary and its peer, booted with systemd, as in the [two-position tests](two-position-tests.md) |
| `vakr-hirdir-<run>-sim` | snmpsim, for seven IOS XE devices. All have one community, so each can be a new device with the default credential. `lab-stk-01` is a Catalyst 9300 stack of three, and `lab-rtr-01` a router with ENTITY-MIB; the others have no ENTITY-MIB |

The networks are `vakr-hirdir-<run>-inter`, between the nodes, and `-dev`, to the devices. Each takes the first free `/24` from `172.29.74.0` to `172.29.85.0`, so two runs can go on one host. The test CA, the HTTPS in front of `vakr-api` and the node helpers come from the two-position harness.

`tests/system/hirdir/inv.py` runs in hirdir's container and does there what people do: it ticks a box, renames a device, replaces one. The two tokens go from hirdir into each node's `credentials.toml`, and are never printed.

## What it checks

The phases run in this order, each from the state that the last one left (`tests/system/hirdir/phases.sh`).

| Phase | What happens |
|---|---|
| Joining | vakr polls three devices of its `inventory.toml`, one with a circuit that somebody typed. A person confirms the matches, pairs a region by hand, and applies the plan. Each device keeps its ID, credential and comment |
| Polling | The new devices are polled, and the circuit between two of them lands on both ends. The matched device missed no poll |
| Reporting | hirdir shows one device online, one unreachable, and one degraded because only east reaches it. It shows the stack as one device, and nothing of a device that only vakr has |
| Hardware | hirdir holds what vakr read from the devices (P-336): the PID and serial number of `lab-rtr-01`, each switch of the stack with its position and role, and no PID or serial number for a router with no ENTITY-MIB. `tests/system/hirdir/fleet.py` writes what hirdir is to show in `dist/hirdir-test/fleet/seen/` |
| Model | hirdir's catalog gains the stack's model. After a pull, `vakr device hardware lab-stk-01` names it by its PID, on east and on west, which copies the catalog. Skipped with hirdir before 0.9.28, whose bundle has no catalog (contract 1.2.0) |
| Ping and Maintenance | hirdir watches a device by ping only, and a person in vakr puts it in Maintenance. Ping counts on both nodes: each polls it by ICMP alone, with the Maintenance mark, and sends no SNMP request. hirdir holds vakr's Maintenance on the registration. Both are then set back, and SNMP polling starts again. Skipped with hirdir before 0.9.27 |
| The timer | The hourly unit does nothing on west. With `review` it leaves the plan to a person. With `auto` the timer applies a new name by itself. The test lets it run each minute |
| Replacing | Other hardware takes the place of a device, at another address. The old hardware answers no more. The device keeps its ID, graphs and circuit. No reading of the old hardware is reported for the new one |
| Clearing a box | The device stops, and the report does not register it again. With the box ticked again, it goes on |
| Many stops | Three cleared boxes wait for a person, and the health check names the devices. `--yes` doesn't count for a newer bundle |
| hirdir stops | hirdir is stopped before the pull, killed in the middle of an apply, and frozen. The unit fails each time, the health check says why, and the very next run is well. Both nodes poll on |
| Losing the primary | West is promoted. It reports at once, and applies after a person did. East comes back as a second primary. Its timer does nothing, and its readings don't count in west's report. After its demotion, both nodes have one inventory |
| Leaving | hirdir's fields stay closed until `vakr inventory adopt`. The device that hirdir had stopped stays stopped, and the others are polled |
| Secrets | Neither a token nor the community is in a journal or a kept file |
