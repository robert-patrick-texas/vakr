# Changelog

All notable changes to vakr are recorded here. Versions follow Semantic Versioning, and the version itself lives only in [`VERSION`](VERSION). Until MVP acceptance, minor releases may contain breaking changes; each one is listed here along with the migration that handles it.

Each release's section becomes its GitHub release notes. From 0.6.4 on, a section opens with a summary of one to three sentences, followed by the topics New, Changed, Fixed, and Additional Notes, in that order, leaving out any with nothing in it (VER-005). The release tool appends a lines-of-code table and a versions table to the published notes (VER-006, VER-007); they are not written here. See [Release notes](docs/development/release.md#release-notes).

## Unreleased

`vakr check health` and `vakr acceptance gaps` no longer call a collector healthy, or stopped, when it is not. The rest is work for developers: the long system tests run side by side in about 21 minutes; one after the other they took 110. A release runs only those whose area changed.

### New

- Developers: `make long-due` says which long test must run again for your commit, and why. `make long-run` builds the package, runs those side by side and keeps the record ([guide](docs/development/long-tests.md)). `tools/release` stops while one is due (QG-016, Appendix E.93).
- Developers: `make push-check` runs `make check`, the browser tests and the package test side by side, in about 6 minutes (Appendix E.94).

### Changed

- Developers: `make mpos-test` runs its tests in groups side by side, each on two nodes of its own: 11 minutes, not 55 (MPOS-T01 to MPOS-T12, Appendix E.91). A release's run cuts the nodes for 330 s with a poll each 30 s; `MPOS_SIZE=night` has the cut of 10 minutes. `MPOS_GROUPS` picks groups, `MPOS_UPDATE_FIRST=both` runs both orders of an update, and `MPOS_FEATURES` is every feature now. `MPOS_HOLD_SECONDS` is gone.
- Developers: `make resilience-test` uses two nodes side by side, 10 minutes, not 17, and `make package-test` two, 4 minutes, not 5.5 (MVP-ACC-06, MVP-ACC-07, PKG-002 to PKG-005, Appendix E.92). `RESIL_NET_PREFIX` is gone: each group takes a free network by itself.
- Developers: two runs of any system test can go on one host, `make hirdir-test` included, and a run that is stopped removes its containers, networks and image (Appendix E.91).
- Developers: a dependency that comes out after the release commit no longer stops the release. The release names it, and the next one takes it (TOOLS-002, TOOLS-005, ADR-036, Appendix E.94).
- Developers: CI runs the browser tests in five jobs (WEB-T01 to WEB-T12, Appendix E.94).

### Fixed

- `vakr check health` warns when a collector that has reported before does not run any more, from 3 minutes after its last report: stopped by a person, disabled, or masked and not started by a reboot. It names the command that starts it. It also warns when systemd starts the collector in vain, and when the collector runs and sends no report. Before, it said OK. A retired collector that is stopped raises no alarm any more (OPS-001, MPOS-012, Appendix E.95).
- `vakr acceptance gaps` no longer calls a running collector stopped. While the database takes no results, the gaps are `storage` and the report is incomplete, with exit status 3. A poll that was lost while the collector ran is `unexplained`, and the report fails. So does a time in which the host was suspended, which vakr can't tell from a loss (MVP-ACC-10, Appendix E.95).
- Developers: a name with a mistake in `RESIL_SCENARIOS` stops `make resilience-test`. Before, the run tested the steady state alone and passed (MVP-ACC-06, Appendix E.92).
- Developers: the nodes of the system tests take no kernel keys. Enough of them used up the keys of the host, and then Docker started no container of any project (Appendix E.91).

## 0.26.0 - 2027-01-01

With two collectors, a person now says for each device what each collector does: On, Ping only or Off, and a device that only one of them can reach has complete lists, graphs and sums on both nodes. A check on demand shows what each collector gets from a device before you turn it on. An admin adds the second collector with the mode that each device starts with, and retires one that is gone for good.

### New

- **Which collector polls a device** (MPOS-009, UI-009, Appendix E.83, E.84, E.88). For each device and each collector: On (ping and SNMP), Ping only, or Off, which sends nothing. Set it in the box **Collectors** on the page of a device, for the ticked rows of the list of devices, with `vakr device collector COLLECTOR on|ping|off DEVICE...`, or with `POST /api/v1/devices/collector`. Operators and admins may do it. Off at every collector is refused: use Disabled.
- **The same in files** (META-010, Appendix E.88): `collectors_off` and `collectors_ping_only` in `inventory.toml`, in a CSV or TOML import, and in the exports. For a device of `inventory.toml` the file decides, and the page names the file. A choice for a collector that vakr does not know yet waits, and the rest of the device is applied.
- **The peer discovers the devices that the primary does not read** (MPOS-010, Appendix E.84), with their hardware, and the primary takes over what it found. Up and down of their ports follow the peer's polls. The primary needs `node.peer_url` for this. From the choice to the first traffic it takes about 3 to 6 minutes.
- **Check now** (MPOS-011, UI-011, Appendix E.85) sends one ping and one SNMP read to a device, from every collector or from one, and shows what each of them got. It stands on the page of a device and in the panel of the ticked rows, for up to 100 devices. It works for every device but a retired one, and it changes nothing. Operators and admins may use it, on a peer too. `vakr device check DEVICE... [--from COLLECTOR]` does the same, and exits 0 only when every collector that was asked got a ping and an SNMP answer.
- **The API for a check** (API-011, Appendix E.85): `POST /api/v1/devices/check`, and the filters `kind` and `id` of `GET /api/v1/operations`. An operation has two new fields, `target_id` and `answer`.
- **Lists, rankings, graphs, sums, custom pages and wall displays show a device with the figures of the collector that reads it** (MPOS-008, UI-008, DASH-001, Appendix E.87), on both nodes. A small mark such as "West" names that collector.
- **A graph over the time of a change has a line of each collector** (UI-010, MPOS-008, Appendix E.87), each with its name. They are never joined. The volume and the state timeline go on over the change.
- **Retire a collector that is gone for good** (MPOS-012, ADR-042, Appendix E.89): `vakr collector list`, `vakr collector retire NAME` and `vakr collector restore NAME`, the part **Collectors** on the Admin page, and the API (`/api/v1/collectors/records`, `.../retire`, `.../restore`). Admins only. Its history stays, and a graph keeps its line until that moment. No state, list, check, choice or report has it any more, and its name is free. So a node that you built again without its identity file registers by itself under the old name. vakr refuses this node's own collector, one that reported in the last 10 minutes, and one without which a device would have no collector. After that, no edit, import or `inventory.toml` can leave a device that is in use without one. hirdir's pull can, and the list of devices then shows it as "Unknown — Off at every collector".
- **Add the second collector** (MPOS-013, ADR-042, Appendix E.90): `vakr collector add NAME [--position P] [--start on|ping|off]` on the primary, before the new node runs. Each device of today and each one that you add later gets that start mode, so a new node polls only what it may. The command makes the collector's replication token and prints the steps for both nodes. For a node that is lost it prints them with the old ID, and the node has its choices again. vakr has two positions, and refuses a third collector. `vakr collector start NAME MODE` and the Admin page change what a new device gets. A collector of which vakr has no report a day after it was added is named by `vakr collector list` and `vakr check health`.
- **`vakr setup` takes `--collector-name`, `--collector-id` and `--peer-url`** (MPOS-013, Appendix E.90), so nobody writes `identity.json` or `node.peer_url` by hand. It writes all or nothing, and refuses a node that has another ID.
- **`collectors_on` in `inventory.toml`, in an import and in the exports** (META-010, Appendix E.90) turns a collector on for a device where it starts with another mode. An export has it only then.
- **Two filters of the list of devices** (UI-009, Appendix E.88): **Reached by one collector only**, which is what is so now, and **Not On everywhere**, which is what is set.

### Changed

- **A collector that is Off for a device has no part in its state** from that moment on (MPOS-009, Appendix E.86), and hirdir no longer hears "degraded" for it. The page of a device says who polls it, such as "Polled by West". The list of positions, the list of devices, `vakr status DEVICE` and `vakr tui` name a collector that is Off or only pings. Without a choice every state is as before.
- **The state begins with "Ping:" while no collector that reads SNMP knows anything of the device** (MPOS-009, Appendix E.86), so a green "OK" has SNMP behind it.
- **The acceptance reports expect polls by the choice of each collector and its time** (MVP-ACC-02, MVP-ACC-10, Appendix E.86). What a collector was not to poll is no unexplained gap and no empty graph. Only the last change inside a window counts.
- **A sum takes each interface from one collector, and two interfaces may come from two** (MPOS-008, RATE-004, Appendix E.87). One counter is never counted twice.
- **Discover now works for a device that only the other collector reads** (MPOS-010, Appendix E.85): that node discovers it, and the primary takes what it found at once.
- **The replication token can do more** (SEC-018, Appendix E.85). With it the other node can ask for a check of a device that this node knows, and a primary can ask its peer to discover one. No new token is needed.
- **The quality marker of a poll without SNMP by intent** reads "Ping only: SNMP not polled" (Appendix E.86). It was "Ping state: ICMP only; SNMP not polled".
- **An exported ranking names the collector of each row, and a CSV export of devices has two more columns** (META-010, Appendix E.87, E.88): `collectors_off` and `collectors_ping_only`, before `tags`.
- **In the API description, `RediscoveryBatch` is now `OperationBatch`** (API-008, Appendix E.85). Its fields are the same.
- **`vakr collector once` on a device that is Off for this node's collector** sends nothing and says so (MPOS-009, Appendix E.84).
- **Retiring a collector revokes the replication token with its name** (MPOS-013, SEC-018, Appendix E.90), so a node that is gone copies no accounts any more. Its node is told why, and polls nothing. A token with another label stays, and vakr names it.
- **`vakr setup` with settings for the node ends well on a node that has an admin** (MPOS-001, Appendix E.90). It wrote the settings, and then said "nothing changed" with exit status 1. It now also changes a setting where a file in `conf.d` has it, and keeps a backup.
- **A third collector no longer registers itself** (MPOS-013, Appendix E.90). vakr has two positions. The primary refuses a node that comes under an unknown ID while two collectors are in use, stores nothing of it, and says what to do.
- **The collector of a node that ran alone takes `node.position`** when it starts (MPOS-013, Appendix E.90). It kept the name of the host as its position for good.
- **`vakr check health` warns of a retired collector that still runs** (MPOS-012, OPS-001, Appendix E.89), in its `collector` part: on that node, and on the other one while its reports come.
- **Updates** (TOOLS-002): eslint-plugin-jsdoc 65.12.2 (65.12.1), for the lint of the web UI.

### Fixed

- **The small graphs of the WAN list follow the collector that you choose for the list** (DASH-001, Appendix E.87).
- **A change of the state of many devices is no longer refused when a device of hirdir is at a retired site** (META-020, Appendix E.88).
- **Two groups of devices side by side stay at one height when a device has been down since yesterday** (UI-011, Appendix E.79). The words "no answer since 12-31 23:40" took a row more in the key, and that graph stood lower. The key now gives the day alone, and the words over the strips give the day and the time.
- **`vakr check health` no longer reports old observations for good after the other node was built again** under a new collector ID (MPOS-006, Appendix E.89). The record of the pull kept the collector that is gone, so the `replication` check stayed CRITICAL.
- **Discover now on the page of a device keeps the focus of the keyboard** (UI-011, Appendix E.85). The focus went to the top of the page.
- **The times under the state timeline of an interface no longer lie over each other on a narrow screen** (UI-011).
- **A long state, such as "Unknown — no fresh observation", no longer makes the page of a device scroll sideways on a narrow screen** (UI-011, Appendix E.88).

### Additional Notes

- **The update runs metadata migration 0025**, which adds the choice to each device and makes the table of operations again. Without a choice nothing changes: every collector is On for every device. No configuration migration is needed, and this release adds no option. No manual update is needed, so the update timer installs this release.
- **On two positions, update the primary, then the peer right after it.** Until both nodes run this release, the peer keeps its copy of the metadata without new changes (E.13 decision 6), and polls on by it. Set a choice, ask for a check, and add or retire a collector only when both are updated.
- **A rollback restores the backup from before the update.** `vakr self-update` first backs up `/etc/vakr` and `metadata.db`, and a rollback restores them. Every change of the inventory since the update is then lost, the choices too, and every collector polls every device again. A collector retired since is in use again, and one added since is gone. Replication tokens made since are gone, and those revoked since are in force again: revoke them anew.
- **The choices belong to the ID of a collector** (MPOS-009, MPOS-013, Appendix E.88, E.90). A node that you build again gets its ID back with `vakr collector add`, or starts new after you retired the old one. [Building a node again](docs/operations/two-positions.md#building-a-node-again) has the steps.
- **TypeScript 7.1.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-22). With 7.1.2, vakr's lint and the generation of its API types fail. It is tested again when TypeScript publishes its next release, or when one of the tools behind them moves.

## 0.25.0 - 2027-01-01

Several devices or interfaces can now share one graph: the delay of up to 8 devices, a line for each, or what up to 12 interfaces carry, added up. Where a circuit is down, the sum goes on with the others and says "at least". A person can also pick a time range on a graph with the mouse, and every graph of the page then shows it.

### New

- **Graph together** (UI-004, UI-011, Appendix E.81). Tick devices or interfaces in a list, on any of its pages, and press the button. The page that opens has the delay of 1 to 8 devices, or the sum of 2 to 12 interfaces of any devices. Everyone who signs in can do it. The address holds the choice, so a link or a bookmark opens the same graph. An operator or an admin turns it into a custom page with **Save as page**.
- **The section "Combined interfaces" for custom pages** (UI-004, UI-010, RATE-004, Appendix E.80). It adds up the traffic, the use of capacity, the packets, the errors and the drops of 2 to 12 interfaces. The newest figures stand on top, with the fullest single interface. The traffic is one total, stacked, or a graph for each interface. A tick beside each interface takes it out of the sum at once. A strip shows when each port was up, down, or shut by a person.
- **The section "Delay of a group" for custom pages** (UI-004, ICMP-009, Appendix E.79). One graph has the median delay of up to 8 devices, a line and a ping strip for each. Two sections of half the width stand side by side, such as four east routers beside four west routers. **Same scale** puts them on one scale. Each line has a number, and the key has the same one, so the lines can be told apart without colour. Point at a name in the key to make its line thick and the others faint.
- **A sum says "at least" where an interface is missing** (RATE-004, SNMP-006, Appendix E.78), such as "at least 3.2 Gbit/s (3 of 4)". That stretch is hatched. A line above the graphs says which one, when, and why, such as "was down 13:06 to 13:26".
- **A line warns of a port-channel beside another port of its device** (RATE-004, Appendix E.80), because a sum of both may count the same traffic twice. vakr does not know which ports belong to a port-channel.
- **The API has the packets and the errors of several interfaces in one answer** (API-005, Appendix E.80): `GET /api/v1/interfaces/history/packets` and `/errors`, like `/traffic`. A series has two new fields for a sum: `partial_steps`, the steps that were measured only in part, and `longest_interval_seconds`, the longest poll interval in the window.
- **Pick a range on a graph** (UI-002, UI-003, UI-010, Appendix E.77). Click where the range begins, move left or right, and click where it ends, or drag. A shaded box shows it on every graph of the page, and the bar says the two times. The browser's **Back** goes to the range before. It works on the page of an interface with its state timeline, on the page of a device with its ping strips, and on custom pages, with a mouse or a pen. **Escape** ends it.
- **The bar says a custom range in words** (UI-010, Appendix E.77), such as "2026-12-31 19:30 to 22:30, 3 h".

### Changed

- **Stacked bands go on when a circuit is down** (RATE-004, Appendix E.78). They had a gap there. The band of that circuit stops, those above it move down, and the sum says "at least".
- **Everyone who signs in can tick rows** in the lists of devices and interfaces (SEC-006, Appendix E.81). The panels that change the ticked rows are for the same roles as before. The ticks are still there when you come back with the browser's **Back**. A wall display has no ticks.
- **A viewer may call `POST /api/v1/dashboards/preview`** (SEC-006, Appendix E.81). It stores nothing, and answers no more than a viewer reads already.
- **Graphs take less work on the server** (12.9, Appendix E.82). A point without a quality flag skips the check of its flags.
- **The API no longer gives `probes_truncated`** (12.6, Appendix E.82). A graph of the delay with more polls than fit now shows all of them in steps, so none is cut off.
- **Updates** (TOOLS-002): pycparser 3.13 (3.12). For the lint of the web UI: eslint-plugin-svelte 3.26.0 (3.25.0), and for the SNMP simulator of the tests: pysmi 2.0.2 (2.0.1).

### Fixed

- **The state timeline of an interface says "down" for the time a port was down** (SNMP-006, 12.5, Appendix E.82). It said "no data", because vakr reads the counters of ports that are up alone. "No data" now means that vakr does not know.
- **A changed poll interval makes no false gaps** (UI-010, Appendix E.82). After a change from 5 minutes to 1, every graph had a gap at each older poll. Now each part of a window is judged by the interval of its time.
- **The slider of a custom page says the values of both graphs of one name** (UI-011, Appendix E.79), such as Inbound in two sections of stacked bands. It said only one.
- **The strip of key figures no longer runs out of a section of half the width** (UI-011, Appendix E.80).
- **Nothing under a graph of stacked bands moves when the words of its key come and go** (UI-011, Appendix E.78). The page jumped by a line each time the pointer came onto the graph or left it.
- **A line on the graph of the delay stops through a whole outage** (UI-010, invariant 1, Appendix E.79), also where two collectors poll the device at different moments. Pieces of it went on.
- **Leave without saving closes the box also where Back stays on the same page** (UI-011, Appendix E.77). The box stayed open with the text that was given up, and nothing asked about that text any more.

### Additional Notes

- The update changes no database schema and no configuration. **A release older than this one cannot open a custom page that was saved after the update,** also one without the new sections. After a rollback it names each such page and says "update vakr". Pages that nobody saved since the update open as before.
- **The build of the web UI fails when a page that people open all day loads more script than its budget** (12.9, Appendix E.82). The overview, the lists, and the pages of a device and an interface ask the API for the same as before.
- **TypeScript 7.1.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-22). With 7.1.2, vakr's lint and the generation of its API types fail. It is tested again when TypeScript publishes its next release, or when one of the tools behind them moves.

## 0.24.0 - 2026-12-31

SNMP now stays inside one packet of the path, 1400 bytes by default, so a link that drops larger packets no longer loses port descriptions or addresses. Every page names a device's maker the same way, and a discovery that was cut short says so. A poll of a Catalyst 9300 sends far fewer requests.

### New

- **`snmp.mtu`, the largest packet that SNMP may need** (SNMP-017, Appendix E.74). It is 1400 bytes until you change it, which suits most IPsec links. vakr asks a device for no more values than should fit, and tells an SNMPv3 device the limit. A discovery sends about 30 to 50% more requests, each smaller; a poll sends the same as before.
- **One name for one maker** (META-001, META-010, Appendix E.76). The device list, the CSV export, the device page, the API and `vakr device hardware` name the maker by the number in the device's SNMP ID, and the chassis' own code confirms it. A Catalyst 9300, which leaves its maker blank, now shows "Cisco". The device page and the command line say where the name comes from, and give the device's own words where they differ. If the two numbers disagree, vakr shows both and no name.
- **The software version** (Appendix E.76). The device page and `vakr device hardware` show it, from the device's description or its chassis.
- **An object set can read a value that is an OID** (DISC-002, Appendix E.76), with `syntax = "oid"`.
- **The field-kit guide has the steps for an SSH tunnel** (FIELD-002): how to walk a device that only another host can reach.

### Changed

- **A poll no longer asks for counters that a port does not have** (SNMP-010, Appendix E.75). The `VLAN-*` and `StackSub-St*` ports of a Catalyst 9300 are up and have no counters. After two polls vakr stops asking for them, and checks again after 7 days. A poll of a stack of three takes 29 requests in place of 88. The pages show the same as before.
- **A discovery that was cut short says so** (DISC-008, OBS-002, Appendix E.75). The daily discovery kept the old values and wrote nothing, so new ports and new descriptions could be missed. The log now has `discovery.incomplete` once, and `discovery.complete_again` when it ends. The Health page lists the device under the recent problems. `vakr check health` does not warn.
- **`vakr snmp discover` ends with status 1 only when a table was cut short** (DISC-008, Appendix E.75). It also did so when a device gave an address without its prefix, as most healthy devices do. A script that reads the status sees 0 where it saw 1.
- **`vakr snmp poll` ends with status 0 when a device lacks some counters** (DISC-008, SNMP-010, Appendix E.75). A Catalyst 9300 has ports without counters, and that is normal, but the command ended with 1. It ends with 1 when an answer was lost, or when no interface gave a counter.
- **`observed_vendor` is the maker's one name** (Appendix E.76), such as "Cisco", in the device list and the CSV export. It was the device's own words, such as "Cisco Systems Inc". The API still gives those, as `identity.vendor`, and the report to hirdir does not change.
- **The API's hardware answer has new fields** (META-023, Appendix E.76): `maker`, `identity.software`, `identity.chassis_number`, and `vendor_type` for each entry. A missing maker can have the new reason `conflict`.
- **The field kit takes 100,000 records a walk** in place of 50,000 (FIELD-002, Appendix E.74). A real stack of three had 17,782, so a stack of nine did not fit.
- **The field kit gives each walk 180 seconds** in place of 60 (FIELD-009, Appendix E.16). The hardware table of a Nexus 7718 took 71 seconds on a fast path. Once `--time-budget` is used up, the kit also stops between two walks of a device, and `manifest.json` names what it did not walk.
- **Updates** (TOOLS-002): FastAPI 0.170.9 (0.168.5), anyio 4.17.0 (4.16.0) and annotated-types 0.9.0 (0.8.0), and in the web UI Svelte 5.64.0 (5.63.0), SvelteKit 3.7.1 (3.7.0) and TanStack Svelte Query 6.4.15 (6.4.13). For its build, the tests and the lint: adapter-static 4.0.3 (4.0.2), httpx2 and httpcore2 2.18.4 (2.18.2), coverage 7.18.1 (7.18.0), typescript-eslint 8.79.0 (8.77.0), eslint-plugin-jsdoc 65.12.1 (65.10.3), eslint-plugin-svelte 3.25.0 (3.24.1), js-yaml 4.3.3 (4.3.2) and @redocly/openapi-core 1.34.25.

### Fixed

- **A discovery no longer loses port descriptions on a path that drops fragments** (SNMP-017, DISC-008, Appendix E.74). An answer above the path's MTU was lost, and vakr did not ask again for less. The field kit now walks such a table once more, with small answers.
- **A discovery no longer loses IP addresses on such a path** (SNMP-017, DISC-006, Appendix E.75). In the table of addresses the short IPv4 rows come first, and vakr then asked for too many of the longer IPv6 rows at once.
- **A lost answer is no longer called a counter reset** (RATE-003, Appendix E.75). When all counters of a poll were lost, the page said "interface counters were reset".
- **`vakr snmp discover` and the quality flag give the true cause of a smaller request** (SNMP-017, Appendix E.75). They said "after tooBig" also when an answer was lost.
- **A Catalyst 9300's stack ports are listed under their switch** (META-001, Appendix E.74). They are named `StackSub-St2-1`, and vakr did not read the switch number from it.
- **The field kit records "Timeout" for a device that does not answer** (FIELD-002, Appendix E.16). On a host without MIB files, `manifest.json` had only net-snmp's warnings about those files. The kit no longer loads MIB files, so a walk also reads the same on every host.

### Additional Notes

- The update changes no database schema and no configuration. `vakr self-update` first backs up `/etc/vakr` and `metadata.db`, and a rollback restores them. No manual update is needed, so the update timer installs this release.
- **After the update, each device gets a new line or two under "Hardware changes"** (Appendix E.76), at its first discovery: one for each chassis, and one for a stack's own entry. The maker's code appears there for the first time; the hardware did not change.
- **TypeScript 7.1.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-22). With 7.1.2, vakr's lint and the generation of its API types fail. typescript-eslint 8.79.0, which this release takes, still accepts no TypeScript from 6.1 on. It is tested again when TypeScript publishes its next release, or when one of the tools behind them moves.

## 0.23.0 - 2026-12-26

The graphs show more: the peak of each step, a 95th percentile, and the latency in the style of SmokePing, in new colours and with two themes for colorblind readers. The lists of interfaces, the WAN circuits, the custom pages and the first overview of a minute answer faster, above all on a large network with many unused ports. One small migration of the telemetry runs at this update.

### New

- **The longer graphs of an interface show the peak of each step** (UI-002, UI-010, RATE-004, Appendix E.72). A point of a long window stands for many polls, and the line was their average alone, so a short burst did not show. A thin line now has the highest poll of each step, over the average. It is on the graphs of traffic, use, packets, errors and drops, and on custom pages. Where the peaks would cover the graph, a light fill shows them in place of the line.
- **The 95th percentile of the window** (RATE-008, Appendix E.72). **Show the 95th percentile** draws a level line for each direction on the traffic and use graphs, and gives the figures and how much of the window was measured. It is on in windows of 10 days and more until you choose. It uses 15-minute averages. A carrier often uses 5-minute averages, so its bill may differ a little.
- **Smoke, a latency graph in the style of SmokePing** (ICMP-009, UI-010, Appendix E.71). The median of each poll has the colour of its loss: green for none, violet up to 20%, orange up to 60%, and red above. A mark under it grows with the loss, so nobody needs the colour. The grey around it is the spread of the probes.
- **The key of a graph works from the keyboard** (UI-011, Appendix E.72). **Tab** reaches it, the arrow keys go from line to line, and **Enter** or **Space** hides a line or shows it again. The key now has a short sample of each line in place of a square, on the graphs of an interface.
- **Two themes for colorblind readers, Light-cb and Dark-cb** (UI-018, Appendix E.70). Their lines and states keep apart for red-green and for blue-yellow blindness. A page prints in Light-cb from either of them.

### Changed

- **The graphs have new colours** (UI-018, Appendix E.70). Traffic is green in and blue out, errors are dark red in and amber out, and dropped packets are violet in and orange out. Green and blue never stand for errors, drops or losses. The median latency is green, and lime green from a second collector. Light themes have the darker shade of each colour and dark themes the lighter one. Inbound stays a solid line and outbound a dashed one.
- **The buttons of Light and Dark are blue** (UI-018, Appendix E.70). They were violet.
- **"Smoke" takes the place of "Line and range"** on a device's page and on custom pages (UI-010, Appendix E.71). Browsers and saved pages that had the old drawing show the new one. In it, two collectors have a graph each, one under the other on one scale. "Line" still draws both in one graph.
- **Graphs over 30 days go on to the present** (UI-010, RET-004, Appendix E.72). They ended with the newest 15-minute summary, up to 90 minutes earlier.
- **"Largest use", and the minimum and maximum in the tables of numbers, are the real extremes** (UI-002, Appendix E.72). They were those of the averages. The largest use and the maximum say when they were.
- **`vakr check health` names the build at the collector's start** and says since when (OBS-007, Appendix E.73). It warns after 15 minutes. It said that ingestion was behind, or that the collector did not report.
- **A search hit says when its record is retired** (UI-017, Appendix E.73), on the page and in the API (`retired`).
- **Command output, log lines and audit entries say "1 device" and "2 devices"** in place of "device(s)", and "1 interface discovered" in place of "1 interfaces discovered" (UI-011, Appendix E.73). A script that looks for the old words must look for the new ones.
- **The API** (API-005, Appendix E.72) has `p95` for each series of a traffic or use graph, and lines of the kinds `p95_in` and `p95_out` in `references`. A reader that takes every line of `references` for a capacity must look at its kind. An answer with `source=rollup` has native samples after the newest summary.
- **The lists in the order of traffic or of use answer faster** (UI-006, Appendix E.66, Appendix E.69). vakr now keeps one small row for each port with its newest sample and its last traffic, and no longer looks through 30 days of results for a port that is down. In a test with 78,000 interfaces and 30 days of results they took 4.6 to 4.9 s, and take 0.6 to 0.7 s now. The list of interfaces as the page opens took 3.2 s, and takes 0.8 s.
- **Custom pages with many sections answer faster** (UI-004, DASH-010, Appendix E.67, Appendix E.69). All sections of a page share one choice of ports, and one state of the inventory. In the same test a page with 22 tables took 16.5 s, and takes 1.6 s now.
- **The graphs of the WAN circuits, and every other graph, find their newest results at once** (DASH-010, Appendix E.69 decision 1). Each graph read the last 17 minutes of all ports. In a test with 78,000 interfaces the WAN page took 7 to 9 s in a browser, and takes about 1 s now.
- **The first overview of each minute answers faster** (DASH-003, DASH-004, Appendix E.68). The rankings run beside the rest of the overview. In the same test it took 4.3 s, and takes 2.2 s now.
- **A damaged result no longer hides the values of a whole list** (UI-006, Appendix E.69 decision 6). In the order of traffic or of use, only the page of the list that shows the damaged port now says "unavailable" and why. Before, one such result anywhere in the list did this on every page.
- **Updates** (TOOLS-002): eslint-plugin-jsdoc 65.10.3 (65.10.1), for the lint of the web UI.

### Fixed

- **A small use no longer reads as none** (RATE-008, Appendix E.73). A use above 0 and below 0.1% reads "under 0.1%". It read "0.0%", as an idle port does.
- **A custom range that begins or ends inside a quarter-hour no longer counts traffic from outside it** (RATE-004, Appendix E.72).
- **The small graphs of errors and drops always show the top of their scale** (UI-010, Appendix E.72).
- **An account that can't read vakr's files is told so** (OPS-001, Appendix E.73). Each check of `vakr check health` names the file and says to run as root. Four checks answered as if there was nothing yet. They are UNKNOWN now, so the exit code can go from 1 to 3 for such an account.
- **A printed page has each graph whole** (UI-010, Appendix E.71). The newest part of a graph and its newest values were off the sheet.
- **The slider under the range can be seen in forced colours** (UI-011, Appendix E.71), such as in a Windows contrast theme.
- **The search counts the interfaces of a carrier that its link opens** (UI-017, Appendix E.73). A carrier with only retired interfaces says so, such as "2 retired interfaces". The search says how many hits of a kind are shown when there are more, and when it did not read the whole inventory (`partial` in the API).

### Additional Notes

- **One migration runs at the update** (Appendix E.69): `0008_port_newest.sql` adds an index and two small tables to the telemetry. It is additive, so a rollback needs nothing.
- **The collector builds the new rows at each start.** Polling does not wait for it, and the results stand in the spool until the build has ended. That is a moment on a small network, and some seconds or more on a large one. If the build fails, it says so in its log (`telemetry.newest_failed`), goes on collecting, and every answer stays right.
- **vakr does a little more work for each result,** to keep the index and the rows. In a test with 100 devices and 1,600 interfaces it writes a minute of results in 0.07 s, where it took 0.04 s. With 78,000 interfaces it takes 3.4 s, where it took 2.1 s.
- **TypeScript 7.1.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-22). With 7.1.2, vakr's lint and the generation of its API types fail. It is tested again when TypeScript publishes its next release, or when one of the tools behind them moves.

## 0.22.0 - 2026-12-25

vakr now holds, counts and ranks up to 100,000 interfaces, where it stopped at 20,000. The rankings, the overview and the lists of interfaces in the order of traffic or of use answer faster. No migration runs at this update.

### Changed

- **vakr holds and counts up to 100,000 interfaces** (STATE-001, UI-006, DASH-003, DASH-004, Appendix E.64 decision 1). It was 20,000. On a larger network the lists, the WAN circuits, the rankings and the custom pages lacked the ports beyond that, and the device list said "too many interfaces to count". Polling never had this limit. The `offset` of a section of a custom page in the API goes to 100,000 too.
- **The lists in the order of traffic or of use answer in a third of the time** (UI-006, Appendix E.64 decision 2). In a test with 18,200 interfaces they took 1.8 s, and take 0.6 s now. With 78,000 interfaces they take about 3 s.
- **The rankings take about half the time, with the same results** (DASH-003, DASH-004, Appendix E.65). In a test with 78,000 interfaces the first overview of each minute took 5.0 s, and takes 3.3 s now. After that it took 2.1 s, and takes 1.2 s. People who open the overview at the same moment now share one calculation.
- **Updates** (TOOLS-002): FastAPI 0.168.5 (0.168.4), and TanStack Svelte Query 6.4.13 (6.4.12) in the web UI. For the lint: eslint-plugin-jsdoc 65.10.1 (65.10.0).

### Additional Notes

- **A network of about 78,000 interfaces still waits longer than the goal of 2 s** for the first overview of a minute, for the order by traffic or by use, and for the largest custom pages (Appendix E.64, Appendix E.65).
- **`vakr-api` needs more memory on a network with more than 20,000 interfaces,** because it holds them all. A test process with 78,000 held 534 MB; the service may use 1 GB.
- **An import file and an export still hold at most 20,000 interfaces** (Appendix E.64 decision 3). An export lists the interfaces with something set, so most large networks fit.
- **TypeScript 7.1.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-22). With 7.1.2, vakr's lint and the generation of its API types fail. It is tested again when TypeScript publishes its next release, or when one of the tools behind them moves.

## 0.21.0 - 2026-12-24

The overview shows the devices in trouble by name or every site as squares, each site has a page, and operators build pages of their own from every part of the standard pages. vakr compares the latency of each device with its usual, and it stores and shows the packets that a port dropped. The page of a device or an interface opens with its state, its figures and its graphs, and every list fits a laptop's window.

### New

- **The overview has two views** (UI-008, Appendix E.62 decisions 1 to 7). **Names** lists the devices in trouble with the loss and the delay from each collector, since when, and the last 24 hours; many devices of one site with the same fault are one line. **Squares** shows a network of any size by site, each site as large as its trouble. Each count opens the list of the devices that it counts, and the quick filters are under **Browse** at the foot.
- **Each site has a page** (UI-009, Appendix E.62 decisions 8 to 14): its state, its WAN circuits first, and its devices beside the chosen one or as rows that open. With more than 30 devices the list folds, trouble first. No row moves while you are in the list.
- **The overview lists the devices and the watched ports that went down and came back** in the last 24 hours (UI-008, Appendix E.56 decisions 8 to 12). A planned maintenance gives no entry, and one collector's trouble makes no outage. "Found down" means that nobody saw the moment.
- **Places are links** (UI-009, UI-017, Appendix E.62 decisions 19 to 22, Appendix E.63 decision 32). The region, the site and the device stand above a page, and the name of a site leads to its page in every table and plot. The time range goes along. **Previous** and **Next** go through the list that you came from, and a search with one hit opens it.
- **Lists are arranged by hand** (UI-005, LIFE-007, Appendix E.60 decisions 20 to 23, Appendix E.62 decisions 15 to 18). Operators and admins drag the devices of a site and the interfaces of a device, or move them by button, by place or by key. Each move is saved at once, with **Undo**. A star marks a key device, and **Clear our order** brings the standard order back. **Arrange** replaces the number boxes on the page of a device; `inventory.toml` and `vakr interface order` still set the numbers.
- **Operators write comments and tags, where they stand** (SEC-006, META-007, META-013, Appendix E.56 decisions 15 to 17, Appendix E.62 decisions 23 to 25). Enter saves, and so does leaving the box, with **Undo**. Every other field stays with admins.
- **Custom pages hold every section of the standard pages** (UI-004, DASH-006, DASH-007, SEC-006, ADR-041, Appendix E.61). A custom dashboard is a custom page now: up to 24 sections, each with a drawing, a width and a height. A section chooses its devices by site, region, organization, kind, tag, group, single device, or a name pattern such as `*-rtr-*`, each with or without. A page can also be made once and opened for any device. Operators make and change the pages, and everyone signed in sees them.
- **Copy to a custom page** stands on the overview, on the page of a site and on the page of a device (UI-004, Appendix E.63 decision 13). The copy starts with every section of that page.
- **The editor of a custom page is the page itself** (UI-004, UI-011, DB-003, Appendix E.63 decisions 9 to 12). Drag a section, or move it with keys or buttons, and see the result while you type. **Remove** has an **Undo**. When another person saved first, what you typed stays.
- **vakr compares latency with the usual** (MPOS-008, API-005, Appendix E.60 decisions 1 to 9). `GET /api/v1/latency` holds the last three polls of each device against the median of its last 14 days, for each collector apart. It says which devices are far from usual and gives the path of the last 5 hours. With fewer than 3 days of readings, the usual figure is "not known yet".
- **Custom pages have plots of latency** (MPOS-008, SEC-006, Appendix E.60 decision 19, Appendix E.63 decisions 14 to 20, 25 and 28): a radar, a map of the sites without coordinates, the delay against usual, delay and loss, ranked bars and columns, and dots on lines. The two scatter plots draw only the devices that stand out, 40 at most. A shadow or a trail shows how far a device moved from its usual, and a bracket in the rankings shows a wide spread of the last 5 hours. With two collectors you choose East, West or Both, never an average. An admin sets on the **Admin** page which moves count.
- **One ping graph has the delay, the jitter and the loss** (ICMP-009, Appendix E.63 decisions 21 and 22), for a device or for each site. On a custom page it can stand above the use of the site's WAN circuits, on the same time axis.
- **Stacked bands show up to four circuits together** (RATE-004, Appendix E.63 decisions 23 and 24): in, out, both, or three graphs, with the volume of each circuit from its counters.
- **One slider marks the same moment on every graph of a page** (UI-010, WEB-T08, Appendix E.58 decision 13, Appendix E.63 decisions 6 and 7), and so does the pointer. Each graph says its value there.
- **A ping strip for each collector stands above the delay graph** (ICMP-009, MPOS-008, Appendix E.58 decisions 4 to 6). It shows when a device answered, lost probes, gave no answer, was in maintenance, or was not measured. The delay graph has every collector, drawn as a line, a line and its range, or steps of colour.
- **A device that is down says since when, and when it last answered** (UI-015, Appendix E.56 decision 11, Appendix E.58 decision 7). What vakr does not know reads "not known".
- **The state of a port reads in one word:** Up, Down, Admin down (a person shut it) or Unknown (UI-011, Appendix E.56 decisions 1 to 7). A port that is down says since when, and when its last traffic passed. The page of a port says how often it lost its link in the last 24 hours (Appendix E.62 decision 28). On a High priority, Primary, sticky or WAN port the colour of Down says how recent that traffic was: red to 1 hour, orange to 24 hours, amber to 10 days, then grey. The web UI, `vakr status` and `vakr tui` use the same words. The [web guide](docs/operations/web-ui.md#the-state-of-a-port) has the table.
- **vakr counts dropped packets** (`ifInDiscards`, `ifOutDiscards`; SNMP-010, RATE-007, DASH-004, Appendix E.57). A full circuit drops packets without one error. The page of an interface has a small graph of them, and the ranking of errors, `vakr status`, `vakr tui`, `vakr snmp poll`, `vakr collector once` and the API show them beside the errors. A device without the counters says "not supported", and a time before this release says "not measured". Neither reads as 0.
- **The list of interfaces has two views and shows one state alone** (UI-002, Appendix E.59 decisions 2 and 7). **Two lines** has every value in its row, and **One line** more rows. A watched port that is down comes first.
- **WAN circuits are in the menu** (DASH-002, Appendix E.59 decisions 8 and 12): first the circuits that are down, then those whose device gives no answer, then the fullest. Each has a graph of its last 24 hours.
- **The API answers for many devices at once** (UI-008, API-006, Appendix E.60 decisions 10 to 18): `GET /api/v1/site-summaries` for every site at a glance, `/devices/history/reachability` for the pings of up to 24 devices, and `/interfaces/history/volume` for the octets of up to 12 interfaces. With `grid=true` the traffic of several interfaces has the same steps. `GET /api/v1/devices` has the filter `state`.

### Changed

- **The page of a device or an interface opens with what you came for** (UI-002, UI-003, UI-016, UI-017, Appendix E.58): the state, one line of facts, a strip of figures and the graphs. The other facts, the numbers of the graphs and the downloads are in parts that open, and a printed page has them all. The interface's page has two views, **Three graphs** and **One graph**.
- **No list scrolls sideways on a laptop** (UI-011, Appendix E.59 decisions 1, 4, 5, 10, 11 and 16). A cell may hold two values, a device's name has the room, and most filters are under **More filters**. The panel that changes many rows shows from the first tick. The age of a row says "(stale)" once for all its values.
- **Use of 80% or more has the mark ▲, and of 95% or more ■** (RATE-008, Appendix E.59 decision 3) in the lists. The marks change no state.
- **Every wall display is one screen, with fewer columns in its lists** (UI-013, Appendix E.59 decision 13, Appendix E.62 decisions 26, 27 and 30), because nobody can scroll it. Each list says how many more rows there are, and `view=squares` shows the sites of the overview as squares.
- **A device's name is shown without the domain that all names on the page share** (UI-011, Appendix E.62 decision 14, Appendix E.63 decision 16), in every list and in every plot. A long name is never cut at the letters that tell it from the others, and its title has all of it.
- **The state "Latency" reads "High latency"** (Appendix E.59 decision 5) in the web UI, `vakr status` and `vakr tui`. In those two commands the column Adm/Oper is now State, with new columns for how long a port is down and for its last traffic.
- **"Polls with loss" counts polls** (RET-008, Appendix E.56 decision 14). It counted the steps of the graph, and one step can hold many polls.
- **Pages with many devices answer much faster** (STATE-001, UI-008, DASH-010, Appendix E.60 decision 18, Appendix E.61 decisions 13, 16 and 22 to 25). With 2,600 devices at two collectors the device list took more than 6 s in a test, and takes 0.5 s now. With 19,200 interfaces the first page of them took 7 s, and takes 0.6 s; in the order by traffic it took more than 2 minutes, and takes 2 s. The largest custom dashboard took 2.2 s, and takes about 0.4 s. With 100 devices the overview takes 0.2 s. `vakr-api` uses about 5 MB more memory for this, and at most 20 MB.
- **Updates** (TOOLS-002): TanStack Svelte Table 9.3.8 (9.3.7) in the web UI. For the build, lint and tests: httpx2 2.18.2 (2.18.1), hypothesis 6.179.0 (6.177.3), Vite 8.4.6 (8.4.5) and eslint-plugin-jsdoc 65.10.0 (65.9.2).

### Fixed

- **No page shows the data of one device under the name of another** (UI-015, Appendix E.63 decision 8). While the next device loaded, its page could still show the graphs or the interfaces of the device before.
- **A page that this release cannot read hides no other** (DASH-007, Appendix E.61 decision 21). The list of dashboards names it with the reason. The whole list failed before.
- **Results that the other position sends late count in the summaries** (RET-004, MPOS-004, Appendix E.60 decision 24). After a break of the link of more than 10 minutes, this node stored the other one's results, but its 15-minute summaries never counted them. The graphs of older days then had holes. The hourly pass now summarises those quarter-hours again. A hole from before the update stays.
- **An error counter that goes back no longer reads as billions of errors on a fast port** (RATE-003, RATE-005, Appendix E.57 decision 17). On a port above about 500 Mb/s, a counter that was cleared on the device looked like a counter that had passed its end. The graph and the ranking then showed up to 4.29 billion errors. Now that one poll has no rates, as on a slower port. A false peak in the history stays until its retention ends.
- **Two people no longer undo each other's order of interfaces** (LIFE-007, DB-003, Appendix E.56 decision 18, E.59 decision 14). When somebody else changed a number since you began, nothing is saved. The page names those interfaces and shows the order of now.
- **Typed text is not lost without a word** (UI-011, DB-003, Appendix E.58 decision 18, Appendix E.63 decision 30). A form keeps its text while its box is closed, and a page with unsaved text, or with a state that is chosen and not saved, asks once before you leave it.
- **A graph no longer ends in a false gap** (UI-010, STORE-012, Appendix E.19, E.58 decision 19). For a part of each minute the newest step had no sample yet, so it was shaded as a gap and the key showed a dash. The key now has the newest measured value, with its time when it is older than one poll interval.
- **A part of a page that could not be read says so** (UI-014, UI-015, Appendix E.58 decision 3). It read "none", as if there were nothing.
- **A count reads "1 site" or "2 sites"** (UI-011) in the web UI and in the messages of the API. It read "1 site(s)".
- **A rate just under a round number keeps three digits**, such as "100 Mb/s" for 99.97 (12.5). It read "100.0 Mb/s". This holds for packets and delays too.
- **A ping taken in maintenance keeps that mark in the history** (RET-006, Appendix E.56 decision 13), so a graph of last month tells a planned outage from another one.
- **A warning after a save names its box** (UI-011, Appendix E.62 decision 32), such as "SNMP credential: not set". It read "Warning: not set".

### Additional Notes

- **Three migrations run at the update, in milliseconds** (Appendix E.57 decisions 6 to 8, Appendix E.60 decisions 9, 19, 20 and 24): `0024_site_order.sql` adds two empty tables to the metadata, and `0006_interface_discards.sql` and `0007_latency_usual.sql` add six columns and two tables to the telemetry. No device changes.
- **Going back to the older release** loses the dropped packets of up to about 17 minutes, because it does not know the new columns (Appendix E.57 decision 8); traffic and errors stay. A custom page that was saved since the update needs the metadata backup from before it, because the older release cannot read the new format (DASH-007, Appendix E.61 decision 3). Older dashboards open as they were.
- **The first usual figures come within minutes of the update,** from the rollups that vakr already has (Appendix E.60 decision 9).
- **A tag that an operator writes can change what vakr polls**, where a policy rule matches that tag: such a rule can stop or start the traffic polling of an interface and set its tier. The [users guide](docs/operations/users.md) says what a tag can change.
- **Two positions:** a node on the older release goes on copying from an updated one (MPOS-004, Appendix E.57 decision 12). What it copies before its own update has no drops in its copy.
- **A poll asks for two more objects of each port that is up** (Appendix E.57 decision 5). A device that reports `ifCounterDiscontinuityTime` gets as many requests as before. One without it gets up to half as many again in the second stage of a poll.
- **The default spool holds about 36 hours of a database outage** at the reference workload, before 40 (Appendix E.57 decision 5), because each interface sample is a little longer.
- **TypeScript 7.1.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-22). With 7.1.2, vakr's lint and the generation of its API types fail. It is tested again when TypeScript publishes its next release, or when one of the tools behind them moves.

## 0.20.0 - 2026-12-22

A reload of the collector says which options it applied and which wait for a restart, and a log line about one poll names that poll. The database guide shows how to restore vakr on a new host and how to check a restore, and the SBOM lists the bundled Python with its libraries. The panels that change many devices or interfaces at once stay on the page, and the API answers faster on a connection that stays open.

### New

- **A reload of the collector names each option that it applied** (CONF-010, Appendix E.55 decisions 1 and 2). The log line `collector.reloaded` lists the changed options: those that count now, and those that wait for a restart. It gives keys, never a value, and says when no option changed.
- **A log line about one poll names the poll** (SVC-006, Appendix E.55 decisions 6 and 7). `collector.step_failed`, `collector.sample_dropped` and `collector.bad_observation` give the poll's ID before the message, so one search finds every line about that poll. The poll's stored results carry the same ID. The [collector guide](docs/operations/collector.md#following-one-poll) shows how.
- **Two runbooks for a restore** in the database guide (SVC-008, Appendix E.55 decisions 9 to 11). One restores vakr to a clean installation: what a backup does not hold, and how the collector keeps its history on a host with another name. The other checks the data and the identity after a restore.

### Changed

- **A reload with an invalid `policies.toml` is refused whole** (CFG-003, CONF-003, Appendix E.55 decision 1). Before, the other changed options applied, and only the rules stayed as they were. Now nothing changes, and the log line `collector.reload_refused` names the file, the line and the problem. The line `collector.reload_inventory_failed` is gone.
- **The SBOM lists the bundled Python and the libraries inside it** (SEC-017, Appendix E.55 decisions 12 to 14): CPython, OpenSSL, SQLite, zlib, expat, mpdecimal, ncurses and zstd with their versions, and bzip2, libedit, libffi and xz by name. Each has its licence, from a list of its own in `packaging/licenses.json`, and the package build stops on a new library or one with no entry.
- **The package leaves out three parts of the bundled Python that vakr never uses** (Appendix E.55 decision 12): `_dbm` with Berkeley DB, `_uuid` with libuuid, and `ensurepip` with its copy of pip. The installed package is about 4 MB smaller.
- **A device's page shows its system values once** (DISC-004, Appendix E.55 decision 18): the name, description, object ID, contact and location are in the Summary, and no longer in Hardware too. The API and `vakr device hardware` give them as before.
- **Updates** (TOOLS-002): SvelteKit 3.7.0 (3.6.0) and TanStack Svelte Table 9.3.7 (9.3.6) in the web UI.

### Fixed

- **An option that needs a restart keeps its old value until the restart** (CONF-010, MPOS-003, Appendix E.55 decision 4). After a reload, the collector already used a new `node.primary_url` or `network.https_proxy` for its pulls from the other position. A reload after `vakr node promote --no-restart` could make the collector stop and start again. The next reload also no longer named the options that still waited.
- **A new `snmp.rediscovery_interval` counts at the reload** (DISC-002, Appendix E.55 decision 5). Before, each device kept its old time, up to 30 days away.
- **A new `polling.default_interval` reaches the rollups at the reload** (RET-009, Appendix E.55 decision 5). They counted the expected samples of a device without a recent poll by the old interval.
- **Two reloads close together end with the newest files** (CONF-003, Appendix E.55 decision 1). Both ran at once, so the first could put its older values over the newer ones.
- **The restore steps in the database guide work for an account outside the `vakr` group** (SVC-008, Appendix E.55 decision 11). `cd /var/lib/vakr` and the check of a backup were refused. The steps now use `sudo` and whole paths.
- **The database guide no longer says that self-update backs up all databases.** It backs up the metadata and `/etc/vakr`, never telemetry (UPD-002).
- **A collector that refuses its identity after a restore says how to go on** (MPOL-006, Appendix E.55 decision 22). It advised another collector name, which starts a new history. It now says to move `collector/identity.json` away, so the old history goes on.
- **The notice after `apt purge vakr` names a command that exists** (PKG-005, Appendix E.55 decision 23). It named `vakr data purge`, which vakr does not have. It now gives `sudo rm -r /var/lib/vakr`.
- **The package's copyright file names every library inside the bundled Python**, with its notice and licence text (QG-008, Appendix E.55 decision 15). It left out libedit, and held no licence text of the others.
- **The panel that changes the selected devices stays when the change empties the list** (UI-011, UI-014, Appendix E.55 decision 16). It vanished with its message, so the page did not say what it had done. The panel that tags interfaces had the same fault. A selection also stays in sight when a filter matches nothing, and the panel names the selected rows that the list does not show.
- **A change that empties the last page of a list shows the page before it** (UI-014, Appendix E.55 decision 16). The page said that nothing matched, and had no button to go back. This holds for devices, interfaces, a device's interfaces, and identity reviews.
- **"Yes, retire" stands only for the devices it asked about** (META-009, Appendix E.55 decision 16). It stayed after **Clear selection**, and then stood for the next devices selected.
- **A refused tag says why** (META-013, Appendix E.55 decision 20). The panel that tags interfaces said "Correct the marked fields." and marked none. It now names the box and the reason.
- **The keyboard keeps its place after a change to many interfaces** (UI-011, Appendix E.55 decision 21): the focus goes to the outcome or the refusal. It fell to the top of the page.
- **The API answers about 40 ms faster on a connection that stays open** (Appendix E.55 decision 17), as a reverse proxy or a script can keep it. In a test on one host, the median answer took 0.5 ms, where it took 42 ms before.

### Additional Notes

- **Developers:** a test restores a telemetry backup and compares each observation, rollup, current state and ranking (BAK-T02, STATE-002, Appendix E.55 decision 8).
- **Four requirements are deferred past the MVP** (Appendix E.55 decision 19): work assigned by estimated cost (SCALE-004), separate database roles (SEC-008), the all-in-one Lite mode (ARCH-003), and a read-only token for other tools (API-003). Nothing that works today changes. Another tool can read the API with a viewer account.
- **No migration, no new option and no manual update.** The update timer installs this release. On two positions, either node can update first.
- **Use hirdir 0.9.23 or later** as the inventory source, as before.
- **TypeScript 7.1.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-22). With 7.1.2, vakr's lint and the generation of its API types fail. It is tested again when TypeScript publishes its next release, or when one of the tools behind them moves.

## 0.19.0 - 2026-12-22

The web UI has seven themes, chosen from a menu on each page, and its buttons, boxes, tables and messages have one style. The Overview opens on an install with no telemetry database, use over the capacity has a mark, and a value above 0 never reads as 0.

### New

- **Seven themes for the web UI** (UI-018, ADR-035 decision 22, Appendix E.53): Light, Dark, America, Energy, Federal, Military and Texas. The theme button is at the right end of the bar, and in the top right corner of the sign-in page. Until you choose, the pages follow your device's light or dark. The choice stays in your browser (`vakr.theme` in its local storage): no cookie, and nothing on the server. Where the browser blocks its storage there is no button, as no choice could be kept. A theme changes no value and no meaning of a colour, and the graphs draw again in its colours.
- **A theme for a wall display** (UI-018, UI-013, Appendix E.53 decision 10): open `/kiosk/setup` on the display and choose one. You need no new token. The dashboards have no theme button.
- **Use over 100% of the capacity has the mark "▲ Over capacity"** on the web pages (RATE-008, UI-011, Appendix E.54 decision 4). The percentage stays as measured.

### Changed

- **Light and Dark have new colours, and controls one style** (UI-018, UI-011). Words keep a contrast of 4.5 to 1, and edges and graph lines 3 to 1, in every theme. No page's layout changed.
- **Search says which field matched in plain words, and finds a UUID only when you type it whole** (UI-017, Appendix E.54 decision 6). Before, a few letters or digits could match a part of any UUID.
- **The Admin page names the "Discover now" button** and says what can be edited on the pages (DISC-003, META-008).
- **Developers:** `web/static/themes/` is a pinned copy of the shared themes. A test compares it with its sums and measures vakr's colour pairs in all seven themes. The size budget of the first load also counts a script that the page's head names. The version check and the line count leave the copy out (Appendix E.53).
- **Updates** (TOOLS-002): SvelteKit 3.6.0 (3.5.3) and TanStack Svelte Table 9.3.6 (9.3.3) in the web UI, and pygments 2.21.1 (2.21.0), which `vakr tui` brings. For its build, lint and tests: adapter-static 4.0.2 (4.0.1), vite-plugin-svelte 7.4.0 (7.3.3), svelte-check 4.8.2 (4.8.1), typescript-eslint 8.77.0 (8.76.0), eslint-plugin-jsdoc 65.9.2 (65.9.1), globals 17.15.1 (17.15.0) and hypothesis 6.177.3 (6.177.1). The package is built with the newest images of Go 1.27.5 and Node.js 26.15.1.

### Fixed

- **The Overview opens on an install with no telemetry database** (UI-014). It stopped with "Something went wrong", because two parts of the page gave the same note. The wall display's Overview had the same fault.
- **Errors per million packets, and very small rates, no longer read as 0** when they are above it (DASH-004, Appendix E.54 decision 5).
- **The Overview's quick filters no longer offer retired sites, regions or circuits** (UI-009, META-014, Appendix E.54 decision 7).
- **A field that `inventory.toml` manages** says so in a plain note, and no longer as a "Problem" (META-008, UI-011, Appendix E.54 decision 1).
- **A refused save says "Correct the marked fields."** (UI-011, Appendix E.54 decision 3). The words are true wherever the message stands.
- **The letters of a graph's markers** no longer move down a little when the graph refreshes (UI-010).
- **A saved picture of the state timeline** has the page's colour behind it, as other graphs have (UI-016).

### Additional Notes

- **A wall display that is open keeps the old look** until its browser loads the page again.
- **No migration, no new option and no manual update.** The update timer installs this release. On two positions, either node can update first.
- **Not tested: Firefox, Safari and a printer.** The browser tests run in Chromium.
- **Use hirdir 0.9.23 or later** as the inventory source. This release was tested with hirdir 0.9.32.
- **TypeScript 7.1.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-22). typescript-eslint 8.77.0 refuses TypeScript 7 (lint), and openapi-typescript 7.13.0 crashes generating the API types (`check:api`). svelte-check 4.8.2 checks Svelte files with TypeScript 7 only through a content mapper, which the web UI doesn't use yet. 6.0.3 passes all of them. It is tested again when TypeScript publishes its next release, or when one of these three moves.

## 0.18.0 - 2026-12-21

The High-priority page shows a small 24-hour graph in each row, a policy rule's tier now counts on every page, and a device's summary shows its system group. Each release has an SBOM and a check of its contents, and `make check` holds the critical modules to 95% branch coverage. `profile.name` now takes only `compact`, a breaking change for a file that names another profile.

### New

- **A small graph of the last 24 hours in each row of the High-priority page** (DASH-001, UI-008, Appendix E.52 decisions 17 to 19). It stands beside the row's state and utilization, with the rules of the device page's graphs: a gap is a gap, never 0. The graphs load as you scroll, 12 rows in one request, and a row without a graph says why.
- **`GET /api/v1/interfaces/history/traffic`** (DASH-001, Appendix E.52 decision 18) answers the traffic graphs of 1 to 12 interfaces in one request, in the order asked, and names those that do not exist. Each series has at most 120 points, and the range is at most 7 days.
- **A device's summary shows its system group** (DISC-004, TUI-004, Appendix E.52 decision 22): `vakr status DEVICE`, `vakr tui`, the API and the web page show the system name, description, object ID, contact and location that discovery stored, in place of "not kept in inventory yet". Each value is on one line, at most 255 characters, with `?` for a character that can't be printed. A device that discovery never read says "not discovered yet".
- **A time-sync check** (SVC-007, MPOL-005, Appendix E.52 decision 2): `vakr doctor` and `vakr check health` say whether this host's clock is synchronized, from `timedatectl`. A clock out of step is a warning; collection goes on.
- **An audit record for each change of `policies.toml`** (SEC-018, Appendix E.52 decisions 3 and 5): the collector writes `policy.change` when it takes up a new, changed or removed file, at its start or a reload. The record gives the count of rules and the start of the file's SHA-256, never a rule. `vakr collector once` writes none.
- **An audit record for each migration run** (SEC-018, Appendix E.52 decision 4): `vakr db migrate` writes `db.migrate` for each database that it migrated, with who ran it. A record that it can't write is a note; the migration stands.
- **Each release has an SBOM** (SEC-017, QG-011, Appendix E.52 decision 13): `vakr-sbom.cdx.json`, CycloneDX JSON of the Python packages in the `.deb` and the npm packages the web UI bundles, each with its licence. `make deb` writes it beside the package, and `SHA256SUMS` lists it, so the signature covers it. It names no local path, and two builds of one commit write the same file.
- **`make licenses` checks the licence of each Python package the `.deb` ships** (QG-008, Appendix E.52 decision 12), and that `packaging/copyright` names it. `make check` and CI run it, and the package build runs it again on what it packages. A refused or unknown licence fails with the package's name. A `License` field in words, such as `MIT License`, gives way to the package's licence classifier; where none names a licence, a person declares it in the allow list, and the entry holds while the metadata says the same.
- **The release checks its contents** (QG-011, Appendix E.52 decision 14). After it signs, it stops unless it has the `.deb`, the field kit, the SBOM, `SHA256SUMS` and its signature, and the `.deb` holds the units, every migration of both databases, the web UI, the sample configuration and the defaults, the licence and the notices, and the release signers. `tools/release/release.py --check-contents DIR` checks a build's folder; `make package-test`, and so CI's package job, runs it.
- **`make check` holds each critical module to 95% branch coverage** (QG-006, Appendix E.52 decisions 15 and 16), beside the 90% gate for the whole. The 28 modules of counter math, interface reconciliation, scheduling, policy precedence, auth decisions and spool replay are listed in `[tool.check-coverage]`. `tools/check-coverage` reads the data the test run wrote, at the same time as the 90% gate, so no test runs twice and `make check` takes no longer. A module the data does not hold fails too.
- **The published documentation names its release** in each page's footer (VER-001, Appendix E.52 decision 10). md2html takes `--release`.

### Changed

- **A policy rule's `interest` now sets the tier on every page** (META-012, POLICY-004, Appendix E.52 decisions 20 and 21), after a mark and a description keyword: `high_priority = true` gives High priority, `interest = "primary"` gives Primary. Before, only `vakr policy explain` used it. **If your `policies.toml` sets `interest` or `high_priority`, interfaces that no mark and no keyword places move to that tier** at the collector's first plan after the update. The High-priority page, the overview and the kiosk show the rules' High priority interfaces. An Ignored interface stays Ignored. A rule's `sticky` and `wan_circuit` still count only in `vakr policy explain`.
- **The collector stores each interface's tier from the rules** when it plans a device, on the primary only (Appendix E.52 decision 21). Metadata migration 0023 adds the column; `vakr db migrate` runs it, and the peer copies it with the interface. An interface's page says "by a policy rule" where a rule gives the tier, and the annotation answer gives `rule_interest` and `unmarked_interest`.
- **`vakr policy explain` gives the tier that the pages show** (POLICY-004, Appendix E.52 decision 20): a keyword that ignores an interface with a circuit no longer wins there either (E.48 decision 21), and hirdir's circuit key counts as a circuit.
- **Every log line has an event ID** (SVC-006, Appendix E.52 decision 1). 25 lines that began with `[log]` now name their event, such as `snmp.undecodable_answer` or `auth.session_use_unsaved`. A test fails on a new log call without one (LOG-T01).
- **`profile.name` takes only `compact`** (CONF-009, Appendix E.52 decision 7). `vakr config validate` and the services refuse another value. See Additional Notes.
- **One licence allow list for the Python and npm packages** (QG-008, Appendix E.52 decision 12): `packaging/licenses.json`. PSF-2.0 joins the licences a shipped package may carry, for typing-extensions. Both checks read an SPDX expression the same way: only licence IDs joined by `AND` or `OR` can pass, and free text such as `MIT License` fails. A choice passes on one allowed licence, but an `AND` or a `WITH` with a licence off the list fails. Before, the npm check dropped the parentheses, so `(MIT OR GPL-3.0-only) AND X` passed. No package changes its result.
- **The field kit is a required release asset** (QG-011). Before, a release without it went ahead.
- **No sdist target** (QG-010, Appendix E.52 decision 8): `pyproject.toml` no longer configures one. vakr ships only the `.deb` and the field kit.
- **The 42 requirements that had no row in the traceability record now have one** (QG-012, Appendix E.52 decisions 23 to 25), each with its status, its code, tests and documents, and what is left to build.
- **Updates** (TOOLS-002): fastapi 0.168.4 (0.168.3), for `vakr-api`; for the web UI's lint, eslint-plugin-jsdoc 65.9.1 (65.9.0).

### Fixed

- **A new retention waits for a restart, and a reload says so** (CONF-010, Appendix E.52 decision 11). `telemetry.native_retention_days` and `telemetry.rollup_retention_days` were marked as applied on a reload, but the collector kept the old retention until its next restart, and the reload said nothing.
- **The "Not marked" hint of an interface with a circuit** names the tier that it gets without its mark (META-012, Appendix E.52 decision 20). Before, it named a keyword's Ignored, which a circuit refuses.
- **`packaging/copyright` names every Python package the `.deb` ships** (QG-008). pysnmp, pyasn1, textual, rich, pygments, platformdirs, markdown-it-py, mdit-py-plugins, mdurl and linkify-it-py fell under the paragraph for vakr's own files, as if they were vakr's Apache-2.0 code. Each now has its holders and its licence.
- **A missing value's reason keeps its space on the web pages** (UI-015, Appendix E.52 decision 22): "— (not read yet)", not "—(not read yet)". Svelte dropped the space at the start of the reason.
- **The README and the feature list say that vakr polls with SNMPv3.** They still called SNMPv3 planned. Older text that said the web pages and the rediscovery feed were still to come is corrected too.

### Additional Notes

- **Breaking: `profile.name` takes only `compact`** (CONF-009, Appendix E.52 decision 7). No release has read the option, so no migration handles it: remove the key, or set it to `compact`, before the update.
- **The SBOM does not list the bundled Python interpreter and the libraries it links yet** (SEC-017, Appendix E.52 decision 13). The release notes' versions table names them.
- **BAK-T01 checks a restored metadata backup in full** (Appendix E.52 decision 6): users, devices and interfaces with their identity history, keywords, dashboards, collection policies and the audit log keep their UUIDs and values.
- **New scenario tests bring each critical module to the floor** (QG-006): an account disabled or given a new password mid-login, a stored session of a disabled account, foreign and revoked tokens, storage trouble while vakr records a token's use, the replication tokens' bound and lifetimes, damage in a spool segment found at start and while running, and a module swap at the same port.
- **The update runs metadata migration 0023**, which stores the tier that the policy rules give each interface. `vakr self-update` first backs up `/etc/vakr` and `metadata.db`, and a rollback restores them. No configuration migration is needed, and this release adds no option. No manual update is needed, so the update timer installs this release.
- **On two positions, update the primary, then the peer right after it.** Until both nodes run this release, they hold different metadata schemas, and the peer keeps its copy without new changes (E.13 decision 6).
- **Use hirdir 0.9.23 or later** as the inventory source. This release was tested with hirdir 0.9.31.
- **TypeScript 7.1.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-17). typescript-eslint 8.76.0 refuses TypeScript 7 (lint), and openapi-typescript 7.13.0 crashes generating the API types (`check:api`). svelte-check 4.8.1 checks Svelte files with TypeScript 7 only through a content mapper, which the web UI doesn't use yet. 6.0.3 passes all of them. It is tested again when TypeScript publishes its next release, or when one of these three moves.

## 0.17.0 - 2026-12-21

vakr polls and discovers devices with SNMPv3; a credential names its devices' port and context, and each collector can set its SNMP source address. vakr keeps a record of each interface state change, refuses loopback poll targets unless allowed, and checks the address of each poll against the allow and deny lists. The schedule report for MVP-ACC-01 counts every poll, and the compare with MRTG and SmokePing is removed, a breaking change for anyone who ran it.

### New

- **vakr polls and discovers devices with SNMPv3** (SNMP-001, SNMP-003, Appendix E.51 decisions 1 to 8): every security level, SHA-2 and AES as recommended, and MD5, SHA-1 and DES for older devices. Each request carries the credential's context name. vakr learns each device's engine ID once, keeps it, and learns it again after a reboot or a change. A wrong passphrase, an unknown user, a clock outside the time window, or an unknown context is a credential problem, never the device being down.
- **`vakr snmp` polls and walks with an SNMPv3 credential** (SNMP-001, SNMP-016), with the credential's port and context, and says which SNMP version it used.
- **`make snmp-load VAKR_SNMP_LOAD_V3=1`** runs the 100-device load check with SNMPv3 authPriv (SNMP-T02).
- **A credential names its devices' UDP port, and an SNMPv3 credential its context** (SNMP-016, Appendix E.51 decision 9). Two optional keys of a `[credentials.NAME]` table: `port` (1 to 65535; else `snmp.port`) and `context` (SNMPv3 only, up to 32 octets). Old files stay valid. `vakr credentials check` and `list` show both, never a secret.
- **Each collector has an SNMP source address for each family** (SNMP-016, Appendix E.51 decisions 10 and 11): `snmp.source_ipv4` and `snmp.source_ipv6` in its own `config.toml`. Empty, the default, lets the kernel choose. `vakr config validate` refuses a value that is not one unicast address of its family, and notes one that this host doesn't have.
- **The device form says how vakr polls a device** (SNMP-016, Appendix E.51 decision 13): the SNMP credential field offers the credential names and says "SNMPv3, authPriv." or "SNMPv2c." for the one chosen. `GET /api/v1/credentials` (admin) lists them, never a secret.
- **The field kit walks SNMPv3 devices** (FIELD-002, FIELD-004, Appendix E.51 decision 14): `--snmpv3-file FILE` takes the user, the security level, the protocols and passphrases and the context, with a vakr credential's key names, in a file that only you can read. `--snmp-port` sets the port. No passphrase goes on a command line or into the bundle.
- **A record of each interface state change** (LIFE-006, Appendix E.51 decision 16). vakr keeps the prior and new state, the reason, the time, the source, and the administrator for an admin decision. Each interface keeps its newest 100. Metadata migration 0022 adds the table; the peer does not copy it.
- **Settings for the freshness threshold** (TIME-006, Appendix E.51 decision 15): `freshness.stale_multiplier` (2.5) and `freshness.min_margin` (30 s). The defaults keep today's 150 s at the 60 s interval. Every view, the status, and a collector's health use the one rule.
- **`lifecycle.stale_after`** (LIFE-003, Appendix E.51 decision 17): how long an interface stays down before it goes stale, 10 days by default.
- **`security.allow_loopback_targets`** (SEC-015, Appendix E.51 decision 19): allows `127.0.0.0/8` and `::1` as poll targets, for a lab or a test.

### Changed

- **The collector no longer refuses an SNMPv3 credential** (Appendix E.51 decision 7). The credential alone sets the SNMP version of each session, and each poll records that version.
- **One rule builds every SNMP target** (SNMP-016, Appendix E.51 decision 12): polling, discovery, rediscovery and `vakr snmp` take the port and the context from the credential, and the source address from this collector's key for the device's family. `vakr snmp --port` and `--source` still win for one command. A device named by a DNS name with no address family resolves in the family of the source address it takes.
- **The device list puts the most recent change first** within a status (TUI-002, Appendix E.51 decision 18): the device whose interfaces changed state last, then names in natural order. The TUI, the web UI and the API share the order.
- **Loopback is refused as a poll target by default** (SEC-015, NETSEC-001, Appendix E.51 decision 19). Before, any unicast address was allowed.
- **Each poll checks the address it sends to** (SEC-015, Appendix E.51 decisions 20 and 21), a resolved DNS name's too, against the fixed rules, loopback, and the allow and deny lists. A refused target gets no packet. Its device shows Unknown, never Down, and the message names the address and the setting. The collector lists the device and stays healthy, so its other devices are not affected.
- **`vakr acceptance schedule` counts every slot of every device that vakr polls** (MVP-ACC-01, Appendix E.51 decision 25). Device trouble and Maintenance no longer leave a slot out. Only a slot skipped because the device's previous poll was still running is left out. The JSON and the text say `counted` where they said `healthy`.
- **An import restores no region** (META-014, Appendix E.51 decision 27). A TOML import or `inventory.toml` that names a retired region, also by its UUID, is refused and says how to restore it, as for a site.
- **Updates** (TOOLS-002): for the web UI's build, vite 8.4.5 (8.4.4).

### Fixed

- **The inventory commands refuse a database folder that they can't search** (Appendix E.51 decision 28). `vakr inventory plan` and `validate`, the import's dry run, and the two reads of hirdir's inventory exit 4, name the folder, and say to use `sudo`. Before, they planned as if there were no database.
- **A pull's warning of unknown fields names at most five** (META-017, Appendix E.51 decision 29), each quoted, then a count of the rest.

### Additional Notes

- **Breaking: the compare with MRTG and SmokePing is removed** (MVP-ACC-03, MVP-ACC-04, Appendix E.51 decision 26). The Architect dropped both criteria (Appendix E.50 decision 22). `vakr acceptance export`, the field kit's `mrtg`, `smokeping` and `acceptance` profiles with their options, and `make acceptance-report` are gone. A field kit run that asks for one of those profiles stops with "unknown profile". No migration is needed: nothing in the configuration names them.
- **A lab that polls `127.0.0.1` sets `security.allow_loopback_targets = true` before it upgrades.** Without it, `vakr config validate` and the services' start refuse an inventory with a loopback address.
- **ICMP-T05 runs against the SNMP simulator** (ICMP-013, Appendix E.51 decision 24): no ping reply, then SNMP's answer, keeps ICMP failed and SNMP reachable.
- **The update runs metadata migration 0022**, which adds the record of interface state changes. `vakr self-update` first backs up `/etc/vakr` and `metadata.db`, and a rollback restores them. No configuration migration is needed: the six new options (`freshness.stale_multiplier`, `freshness.min_margin`, `lifecycle.stale_after`, `security.allow_loopback_targets`, `snmp.source_ipv4` and `snmp.source_ipv6`) take their defaults, and `vakr config new-options` lists them. No manual update is needed, so the update timer installs this release.
- **On two positions, update the primary, then the peer right after it.** Until both nodes run this release, they hold different metadata schemas, and the peer keeps its copy without new changes (E.13 decision 6).
- **Use hirdir 0.9.23 or later** as the inventory source. This release was tested with hirdir 0.9.31.
- **TypeScript 7.1.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-17). typescript-eslint 8.76.0 refuses TypeScript 7 (lint), and openapi-typescript 7.13.0 crashes generating the API types (`check:api`). svelte-check 4.8.1 checks Svelte files with TypeScript 7 only through a content mapper, which the web UI doesn't use yet. 6.0.3 passes all of them. It is tested again when TypeScript publishes its next release, or when one of these three moves.

## 0.16.0 - 2026-12-20

`vakr site` manages sites from the command line, an export refuses a name that vakr would refuse to read, and `vakr policy explain` and `vakr-api` follow every keyword in force. An upgrade restarts only the services that ran, the views name refused writes, and the traceability record says what is built. vakr's copy of the shared format is contract 1.4.0.

### New

- **`vakr site`** (META-006, Appendix E.50 decisions 10 and 11): `list`, `show`, `add`, `set`, `rename`, `retire` and `restore` sites on the node, as `vakr device` does devices. It takes a site by its name, code, path or UUID, has the web UI's checks, and audits each change as `cli:<login>`. A site that `inventory.toml` or hirdir manages is refused, and so is every change on a peer.

### Changed

- **The health advice for exit code 78 names the cause** (OPS-001, Appendix E.50 decision 4). When a service refused its start, `vakr check health` names what the check of the saved files found, and `sudo vakr config validate`. When the files pass, it names a database schema as the likely cause, and `sudo vakr db status`.
- **A refused inventory or `policies.toml` names the line** (CONF-009, Appendix E.50 decision 5), as `config.toml` does: `/etc/vakr/inventory.toml:9: interface_annotations[0].down_mbps: ...`. This holds for `vakr config validate`, the package's message, and `vakr policy validate`.
- **`vakr config validate` checks that `vakr-api`'s unit lets it write the socket folder** (CONF-009, Appendix E.50 decision 6). With the packaged `ProtectSystem=strict`, a socket folder outside `ReadWritePaths` is a problem, and the message names the drop-in that adds it. `vakr check health` warns of it too.
- **A download to a file gets 30 minutes as a whole** (EGRESS-001, Appendix E.50 decision 9). A server that sends a release package a byte at a time no longer holds a self-update. The message names the address and the limit.
- **An import restores no site** (Appendix E.50 decision 12). A TOML import that names a retired site, also by its UUID, is refused and says how to restore it. Before, a row with the UUID changed the site and left it retired.
- **`vakr inventory export` refuses a file that vakr would refuse to read** (META-010, Appendix E.50 decision 13). A stored name with a character that can't be seen or a look-alike space, such as one from hirdir, stops the export, and so do more sites than one file holds. The message names up to five records, the field and the character, and how to rename them. A name in another Unicode form is exported as stored.
- **`vakr policy explain` uses the Keywords page's keywords too** (META-012, Appendix E.50 decision 14), as the collector does. On a node, run it with `sudo`; it exits 4 when the database exists but can't be read.
- **`vakr-api` takes a change to the configuration files' keywords without a restart** (META-012, Appendix E.50 decision 15). The Keywords page, the try box and the next keyword change use it within 5 seconds.
- **vakr's copy of the shared format is contract 1.4.0** (CFG-016, Appendix E.50 decision 17; netops-contract `f9c68bd`). The `platform` of a model and of a device is known and passed over: vakr monitors without it. Nothing that vakr sends to hirdir changes.
- **Updates** (TOOLS-002): for the web UI, @tanstack/svelte-table 9.3.3 (9.3.2).

### Fixed

- **An upgrade no longer starts a service that you stopped** (PKG-003, Appendix E.50 decision 1). The package restarts only the services that ran before the upgrade. One that systemd gave up on is still started again while `vakr.target` runs.
- **Views name refused writes** (OBS-003, Appendix E.50 decision 2). While the telemetry database refuses the collector's writes, a device whose data has grown old reads "Unknown — telemetry refusing writes", not "Unknown — collector unavailable". This holds for `vakr status`, the TUI, the device list and page, and the overview, on the collector's own node.
- **`vakr check health` reports refused writes within about 15 seconds** (OBS-007, Appendix E.50 decision 3). It took about 50 seconds, because the collector said so only at the end of a cycle of five attempts.
- **The API counts a name's length as vakr keeps it, in NFC form** (META-006, Appendix E.50 decision 7). A name typed in NFD near its bound was refused before.
- **An order request that names an interface twice is refused** (LIFE-007, Appendix E.50 decision 8) with 422, naming the interface, before anything is saved. Before, the last number won.
- **Two timing tests no longer fail when a garbage collection lands in their window** (QG-013, SNMP-T12, OBS-001, Appendix E.50 decision 18). In the full suite, each test worker holds hundreds of thousands of objects from earlier tests, and a full collection over them stops it for up to half a second. `test_snmp_t12_slow_agent_does_not_block_the_event_loop` and `test_registration_and_health_cadence` now keep those objects out of their collections (the `frozen_heap` fixture). Their bounds are unchanged.
- **Test servers no longer use a port that was probed and let go** (QG-013, Appendix E.50 decision 19). The API and configuration tests hold their port until the test ends (the `loopback_port` fixture). snmpsim binds port 0, and the tests read its port from `/proc`. The silent-device test holds a socket that never answers.
- **The read of a series with no rows has its own test** (invariant 1), so the coverage total no longer changes with the order of two threads in another test.
- **The two-position update test fits a release with no metadata migration** (MPOS-T06). It expected the node still on the older release to stop copying at every update. Two nodes exchange metadata whenever they hold the same schema (E.13 decision 6), so the test now reads both schemas and checks that the older node goes on copying when they match.
- **Status lines keep the space between sentences** (UI-011, Appendix E.50 decision 16). **Change selected interfaces** showed "2 selected.Changed 2"; it and the other selection status lines now read "2 selected. Changed 2".

### Additional Notes

- The update changes no database schema and no configuration. `vakr self-update` first backs up `/etc/vakr` and `metadata.db`, and a rollback restores them. No manual update is needed, so the update timer installs this release.
- **The update from 0.15.0 already follows the new restart rule:** it restarts only the services that ran. On two positions, update the primary, then the peer right after it.
- **Use hirdir 0.9.23 or later** as the inventory source. This release was tested with hirdir 0.9.29. A node still on 0.15.0 logs a bundle's `platform` as a field it doesn't know, and keeps working.
- **A flaky stop test was not reproduced:** `test_a_clean_stop_while_storage_refuses_writes_loses_nothing_it_spooled` passed 368 copies at 16 to 48 workers. It stays as it is (Appendix E.50, gaps).
- **The traceability record says what is built** (QG-012, Appendix E.50 decisions 20 and 21). Each row of `docs/traceability.md` that was not plainly Implemented, Pass or Verified, 151 rows, was checked against the code and the tests. 74 are now Implemented, 22 Verified and 7 Pass; 41 stay In progress, each with a note that names what is left. Six rows that said Implemented, while their notes named a part not built, are now In progress too. Each status now means one thing, and a status carries no qualifier.
- **The Architect decided each row that is not built** (QG-012, Appendix E.50 decisions 22 to 30). MVP acceptance drops the NetOps sign-off, the compare with MRTG and SmokePing, and the manual screen-reader pass, and SNMPv3 moves into the MVP. The rest of the blueprint's deferred list and eleven smaller items are approved as deferred, three rows are not applicable, and fourteen items come in a later round.
- **TypeScript 7.1.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-17). typescript-eslint 8.76.0 refuses TypeScript 7 (lint), and openapi-typescript 7.13.0 crashes generating the API types (`check:api`). svelte-check 4.8.1 checks Svelte files with TypeScript 7 only through a content mapper, which the web UI doesn't use yet. 6.0.3 passes all of them. It is tested again when TypeScript publishes its next release.

## 0.15.0 - 2026-12-20

vakr shows the model that it recognizes on the device list, filters by it, and matches policy rules on it, and a catalog over its limit no longer stops the pull. Operators and admins set the order of a device's interfaces by number, and cancel a queued rediscovery. A typed name refuses look-alike spaces and is kept in NFC form, and `make check` runs the web audit and shellcheck.

### New

- **The device list shows the model that vakr recognizes, and filters by it** (META-001, UI-009, Appendix E.49 decisions 1 and 2). **Show hardware** adds a **Model** column, such as "Catalyst 9300 (C9300-48P)". A model's name links to the list of that model, and `GET /api/v1/devices?model=` takes the model's catalog entry. A device with no recognized model shows "—" with the reason. The device CSV export adds `observed_catalog_entry_hid` and `observed_model`; an import reads neither. The list reads the catalog at most every 5 minutes, so a new catalog shows there within that time.
- **Policy rules and object sets match on the recognized model** (POLICY-003, Appendix E.49 decisions 3 and 4). The new device fact `observed_catalog_entry_hid` is the catalog entry that vakr finds from what the device reports, never hirdir's. `vakr policy explain` shows it. A new catalog reaches the collector's plans within 5 minutes, with one re-plan and no SNMP request.
- **`vakr inventory report --dry-run` names model differences** (META-023, Appendix E.49 decision 6): each device where hirdir's model or vendor is not the one that vakr recognizes, as the device page marks it. `--json` gives them as `differences`.
- **The order by number** (LIFE-007, Appendix E.49 decisions 9 to 19). Operators and admins type a number from 0 to 1,000,000 in the new **Order** column of a device's Primary, Other and Ignored tables, and **Save order** saves them all in one step. A lower number comes first inside its tier; sticky interfaces and WAN circuits still lead their tier, ordered among themselves by number. The same change is `POST /api/v1/devices/{device_uuid}/interfaces/order` (1 to 1,000 interfaces of one device, all or nothing) and `vakr interface order DEVICE IFNAME=N...`. `inventory.toml` and the CSV keep setting `display_rank`, and an interface the file governs is refused. Each change is audited, and the peer copies it.
- **A Place box for each pinned interface** in the dashboard editor (Appendix E.49 decision 17). Type a place and press Enter to move the interface there; saving the dashboard keeps that order.
- **Each row of a device's interface list carries its number** (`display_rank`) in the API.
- **Cancel a queued rediscovery** (DISC-003, Appendix E.49 decisions 20 to 22). Operators and admins take back a rediscovery that no collector has picked up yet: **Cancel** on the device page, `POST /api/v1/operations/{uuid}/cancel`, or `vakr device rediscover --cancel DEVICE...`. A running discovery is never stopped. Each cancel is audited. Metadata migration `0021_operation_cancelled.sql` adds the state `cancelled`.

### Changed

- **A catalog over a limit no longer stops the pull** (the Architect, 2026-12-20; Appendix E.49 decision 5, replacing E.47's refusal). With more than 20,000 models or 2,000 vendors, the pull takes the devices, keeps the last copy of the catalog, and says "Catalog over 20,000 models: kept the last copy." The journal gets one warning with the counts.
- **Operators may set the order of interfaces** (Appendix E.49 decision 11): the new permission `set_order`, held by operators and admins. Every other annotation field stays with admins. Viewers and kiosk displays see the order, and no Order column.
- **One range for the number** (Appendix E.49 decision 13): 0 to 1,000,000 on every way that stores it: the record, `inventory.toml`, the CSV, the API, the command line and the page. Every `inventory.toml` and CSV that loaded before still loads.
- **`vakr config validate` checks that the API can serve** (CONF-009, Appendix E.49 decisions 25 to 27). While `vakr-api` runs or is enabled, the address must be this host's, the port free or held by the running `vakr-api`, a port below 1024 allowed to the service, and the socket folder usable. A problem exits with 78, and `vakr check health` warns (`next_start`).
- **Each HTTPS call that vakr makes gives its TLS handshake 10 seconds as a whole** (EGRESS-001, Appendix E.49 decisions 23 and 24). A server that sends its handshake a byte at a time no longer holds vakr. `vakr doctor --network`'s extra handshakes have the same limit, also through a proxy.
- **A name refuses look-alike spaces, and vakr keeps it in NFC form** (META-006, SEC-005, UI-004, Appendix E.49 decisions 29 to 36). Where a person types a name, it may hold no space but the plain one, U+0020: the no-break space U+00A0 and the 15 other spaces of Unicode category Zs are refused, and the message names the space by its code. vakr stores each typed name in Unicode's NFC form, so `Zürich` typed in either form is one name. This holds for regions, sites, devices and circuits (`inventory.toml`, imports, the API and the web UI), account display names, and dashboard names and widget titles. A name already stored stays as it is, and an edit that keeps it goes through. vakr compares names in NFC on both sides, so a file that names a stored site, region or device in another form still finds it, and `vakr inventory apply` renames it once. Names from hirdir are taken as hirdir sends them.
- **`make check` runs `make web-audit` and shellcheck** (QG-008, QG-015, Appendix E.49 decisions 37 and 38). `npm audit` fails it on a high or critical finding, as `make web-audit` does on its own. shellcheck checks every tracked shell script at every level, and `make check` fails where shellcheck is missing. Twenty notes are justified in the scripts, each with its reason, and one is fixed; no script does anything new.
- **Updates** (TOOLS-002): for the web UI, svelte 5.63.0 (5.62.0).

### Additional Notes

- An `inventory.toml` with a look-alike space in a name is refused like any other mistake: `vakr config validate` exits 78, so a self-update waits for a person and collection goes on (Appendix E.49 decision 36).
- The install guide now says how to set `net.ipv4.ping_group_range` in an unprivileged LXC container, where the kernel default admits no group (Appendix E.49 decision 28).
- **Descriptions are read at discovery, not every hour** (DISC-011, Appendix E.49 decision 39). Discovery reads each device's interface descriptions once a day. To apply an edited description sooner, use **Discover now** on the device. The hourly re-read that DISC-011 asked for is withdrawn.
- **TypeScript 7.1.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-17). typescript-eslint 8.76.0 refuses TypeScript 7 (lint), and openapi-typescript 7.13.0 crashes generating the API types (`check:api`). svelte-check 4.8.1 checks Svelte files with TypeScript 7 only through a content mapper, which the web UI doesn't use yet. 6.0.3 passes all of them. It is tested again when TypeScript publishes its next release.

## 0.14.0 - 2026-12-20

vakr recognizes each device's model from hirdir's catalog, and operators and admins ask vakr to discover devices now, from the device list, the device page or the command line. Admins keep description keywords on a new Keywords page, where a keyword may ignore an interface or put it on the WAN page. vakr's own server gives each request 10 seconds, and each HTTPS call that vakr makes gives the head of its answer 10 seconds.

### New

- **vakr recognizes each device's model from hirdir's catalog** (ADR-038 phase 1b, META-016, Appendix E.47). Each pull keeps the catalog that a bundle of contract 1.2.0 holds, hirdir's vendors and models, in `metadata.db` (metadata migration `0019_model_catalog.sql`), and the peer copies it. A bundle without a catalog leaves the copy as it was. vakr finds each device's model by the PID it reports, then by another spelling of that PID, then by its `sysObjectID`, and never guesses between two. The device page's **Model** row, `GET /api/v1/devices/{uuid}/hardware` and `vakr device hardware` show the model, and mark it where hirdir names another model or another vendor. Nothing new goes to hirdir.
- **Discover now for many devices** (DISC-003, DISC-010, Appendix E.48 decisions 10 to 17). Operators and admins select devices on the device list and press **Discover now**: the collector walks each one without waiting for its schedule. `POST /api/v1/devices/rediscovery` and `vakr device rediscover DEVICE...` do the same for 1 to 500 devices. It is all or none: when any device is unknown, in Ping, Disabled or Retired, or has nothing to discover, nothing is queued, and the answer names each device with its reason. A device that already waits is not asked twice. One audit event records each request.
- **Keywords on a page** (META-012, Appendix E.48 decisions 18 to 30). **Admin** → **Keywords** lists every keyword in force: the ones admins keep in vakr's database, and, read-only, the configuration files' and the packaged ones. Each row says how many interfaces it matches now. Admins add, change and remove keywords there, by `GET`, `POST` `/api/v1/keywords`, `PATCH` and `DELETE` `/api/v1/keywords/{id}`, and with `vakr keyword list|add|set|remove|try`. Metadata migration `0020_description_keywords.sql` adds the store; the peer copies it.
  - A keyword matches by **Word** (one whole word), **Contains** (the text anywhere, such as `shutdown`) or **Pattern** (a `re:` pattern for one word). **Match case** is off at first.
  - A keyword sets a **Tier** (Primary, Other or Ignored), a **Tag**, the **WAN page**, or more than one.
  - A change counts at once, from the descriptions vakr has stored: no SNMP request, and the collectors follow at their next plan. The answer says how many interfaces changed.
  - A box tries a description against the keyword before saving, and stores nothing.
- **A keyword may ignore an interface** (Appendix E.48 decisions 20 to 22, replacing E.45 decision 17). A mark still wins, and a keyword never ignores an interface with a circuit. When keywords disagree, Ignored wins, also over a keyword's WAN page: an interface described "WAN-ISP ... shutdown" is Ignored and leaves the WAN page. The interface's page and the device page's Ignored list say why, such as "Ignored (by keyword shutdown)". Each move into or out of Ignored is audited, also when a mark or a circuit ends a keyword's Ignored, so the gaps report counts no gap for it.
- **A mark "Not a WAN circuit"** (Appendix E.48 decision 24) takes an interface off the WAN page, whatever a keyword says: on the interface's page, in the annotation `PATCH` (`not_wan_circuit`), with `vakr interface annotate --not-wan-circuit`, and as `not_wan_circuit` in `[[interface_annotations]]` and in a CSV. A circuit from hirdir clears it.
- **`vakr-api` gives a client 10 seconds to send its request: the request line, the headers and the body** (SEC-019, Appendix E.48). Then it closes the connection with no answer, on its TCP port and on its local socket. So a slow or stuck client, such as another application on the same host that does not go through the reverse proxy, can't hold a connection. The clock starts again after each answer on a kept-open connection.

### Changed

- **Operators may rediscover a device** (Appendix E.48 decision 14). The device page's button is now **Discover now**, and operators see it too. `POST /api/v1/devices/{device_uuid}/rediscovery` takes the operator role. A rediscovery reads the device and changes no record, as setting a state does.
- **A queued rediscovery expires only when the queue stands still** (Appendix E.48 decision 16, replacing part of E.32). It expires an hour after the later of its request and the newest claim of any request, so a long batch is not lost while the collector walks two devices at a time.
- **A keyword with the WAN flag puts its interfaces on the WAN page** (Appendix E.48 decision 23, closing a gap of E.42). The packaged ISP and WAN keywords have it, so an interface described with ISP or WAN shows on the WAN page, with the WAN label, right after the update. Mark it "Not a WAN circuit" to keep it off.
- **Discovery uses the database's keywords too**, after the packaged ones and the files'. On a tie, the later keyword wins, so a keyword of the page wins over the files'.
- **The device page reads a device's hardware changes only after a new discovery** (META-001, Appendix E.48 decision 9). Before, the **Changes** list read up to 200 changes every 30 seconds. Now it reads them again when the page shows a new discovery of the device, or when you reload the page. A read that fails tries again every 30 seconds.
- **The nginx example sets `client_header_timeout 10s`**, the same limit, in [web access](docs/operations/web-access.md#2-configure-nginx). Add it to your own proxy's configuration.
- **Updates** (TOOLS-002): for the web UI's development, eslint-plugin-jsdoc 65.9.0 (65.8.8).

### Fixed

- **A device whose address or hirdir key changed while the collector was stopped is discovered within a minute of the start** (DISC-002, Appendix E.48 decisions 7 and 8). Before, it waited for its next discovery, up to a day, and hirdir waited as long for the new hardware. At its start, the primary's collector now compares each device with the address and hirdir key of its last discovery. A device in the Ping state is compared when it leaves that state.
- **An HTTPS answer whose header came one byte at a time had no time limit of its own** (EGRESS-001, Appendix E.48). The hirdir pull, the report to hirdir, the update check and the replication between two nodes now fail when the status line and headers take longer than 10 seconds. The message names the address and the limit, without the address's query. A proxy's answer to `CONNECT` has the same limit. The update check and replication also get 60 seconds for the whole body of an answer; before, a body sent a byte at a time held them for hours. No error message of an HTTPS call shows an address's query or user part any more.
- **The two-position test MPOS-T05 could fail at random** after the promote. West's collector restarts there, after a minute of polls that failed while its credentials file was unreadable, and the check of west's devices could come before their next poll. It now waits up to two poll intervals. vakr was not at fault: it reported the collector's trouble, never a device down.

### Additional Notes

- The update changes `metadata.db` to schema 20 (metadata migrations 0019 and 0020, MIG-002): hirdir's catalog, the keywords of the Keywords page, Ignored from a keyword, and the mark "Not a WAN circuit". It adds no rows and changes no device. `vakr self-update` first backs up `/etc/vakr` and `metadata.db`, and a rollback restores them. No manual update is needed, so the update timer installs this release.
- **With two positions:** update the primary, then the peer right after it. Until both run this release, the node still on 0.13.0 keeps its last copy of the inventory, says why, and goes on polling. Each node catches up after its own update (MPOS-003).
- **Use hirdir 0.9.23 or later** as the inventory source. vakr recognizes models with hirdir 0.9.28 or later, the first release that exports its catalog. This release was tested with hirdir 0.9.28.
- **The 10-second limit covers hirdir and the other node too.** A pull from a hirdir that takes longer than 10 seconds to begin its answer fails, and the next run tries again. A node waits 10 seconds, not 20, for the other node to begin a replication answer. The two-position test with 100 devices passed with it.
- **Keywords in the configuration files keep working,** and the Keywords page shows them, read-only. `vakr-api` reads them when it starts: after you change them, restart it. `vakr policy explain` reads only the files' keywords (Appendix E.48 gaps).
- **TypeScript 7.1.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-17). typescript-eslint 8.76.0 refuses TypeScript 7 (lint), and openapi-typescript 7.13.0 crashes generating the API types (`check:api`). svelte-check 4.8.1 checks Svelte files with TypeScript 7 only through a content mapper, which the web UI doesn't use yet. 6.0.3 passes all of them. It is tested again when TypeScript publishes its next release.

## 0.13.0 - 2026-12-19

vakr now keeps what each device reports of its hardware: the system group, ENTITY-MIB's chassis and stack entries, and a Cisco stack's members, with a history of changes (ADR-038 phase 1a). It takes hirdir's record of the hardware, shows both side by side on the device page, in the API and on the command line, and tells hirdir what it saw.

### New

- **A store for what devices report of their hardware** (ADR-038, Appendix E.46). Metadata migration `0018_observed_hardware.sql` adds one store for the values of object sets: the current values, the last read of each set on each device, and the newest 200 changes of each device. The peer copies it. A value a device doesn't give is missing, with a reason such as "unsupported" or "blank", never an empty string or a zero. The same migration adds hirdir's declared hardware to each device (vendor, PID, model name, catalog entry, kind, type, function, serial number, and a stack's members on record), read-only, as `form` is. It adds no rows and changes no device.
- **Two packaged object sets**, `entity-physical` (ENTITY-MIB's chassis and stack entries, for every device) and `cisco-stackwise` (a Cisco stack's switches and stack ports), as files in `/opt/vakr/share/defaults/objects/` (Appendix E.46 decision 15).
- **Discovery reads the object sets** (DISC-002, DISC-009, Appendix E.46 decisions 16 to 30, 61 and 62). On the primary, each discovery keeps the system group, then reads `entity-physical` and, on a Cisco stack, `cisco-stackwise`. Every read is bounded. A set a device does not answer is asked again only after `snmp.capability_reprobe_interval`. A set a device no longer takes is dropped; its history stays.
  - vakr walks the column that finds a table's rows, then reads the table's other columns at those rows by GET. A stack of three takes 6 SNMP requests for both sets.
  - When that walk stops early, at `snmp.max_walk_rows` or a timeout, vakr reads nothing more of the set and keeps every value it had. It does the same when the device doesn't answer a GET of the other columns. So a switch never shows its new serial number beside its old model.
- **Policy rules match on a device's hardware** (POLICY-003, Appendix E.46 decisions 13 and 14): `vendor`, `enterprise_number`, `pid`, `catalog_entry_hid`, `kind`, `type`, `function`, `form`, `observed_form` and `sys_object_id`. A facts file for `vakr policy explain` takes them in its `device` table.
- **`object_sets_exclude` in a policy rule** leaves object sets out of the devices the rule matches (POLICY-004). `vakr policy explain` shows which sets each device takes, and why.
- **vakr takes what hirdir has on record of the hardware** (META-018, Appendix E.46 decisions 31 to 34): each device's maker, model, model name, catalog entry, kind, type, function and serial number, and a stack's members and their expected number. Nobody edits the copy in vakr. The plan shows a change, and the apply takes it.
- **The first match compares `sysName`** (META-019, Appendix E.43 decision 8, E.46 decision 35). A device of vakr's whose `sysName` has hirdir's host name as its first label, or is hirdir's FQDN, is proposed as a match, and a person confirms it, as a match on a name. Before, such a device was added a second time unless a person paired it.
- **A device's hardware on its page, in the API and on the command line** (META-001, DISC-008, Appendix E.46 decisions 44 to 53). A new **Hardware** part on a device's page shows what the device reports beside what hirdir declares: the form, the vendor, the PID and the serial number, a stack's members as a table, and the system group. **Differs** marks each form, PID or serial number that hirdir records otherwise. A value the device doesn't give shows "—" and a short reason, such as "left blank". `GET /api/v1/devices/{uuid}/hardware` and `vakr device hardware DEVICE` give the same, with `--json` for the API's JSON.
  - A device is a stack when it reports more than one switch. A Catalyst 9300 alone is single, though it reports a stack entry.
  - The vendor isn't compared until hirdir's catalog comes (phase 1b).
- **The changes of a device's hardware, a stack's ports, and hardware columns in the device list** (META-001, DISC-008, Appendix E.46 decisions 63 to 68).
  - The Hardware part ends with **Changes**: each value the device reported otherwise at a later discovery, newest first, with the value before and after. The newest 10 show at first, and **Show all** shows up to the 200 that vakr keeps. `GET /api/v1/devices/{uuid}/hardware/history` and `vakr device hardware DEVICE --history` give the same.
  - A Cisco stack's ports show with their state, in the API, on the command line and on the page. Each is named by the interface that had its `ifIndex` at the last discovery, for display only, else "ifIndex" and the number.
  - On the device list, **Show hardware** adds the vendor, PID and serial number that each device reports. It is off at first, and the address keeps the choice.
- **The device list and the device CSV export show what each device reports** (ADR-038 decision 1, Appendix E.46 decisions 46 and 47): `observed_vendor`, `observed_pid` and `observed_serial_number`, from the chassis or a stack's active switch. `vakr inventory import` doesn't read these columns, so an export still imports as no changes.
- **The report to hirdir sends the hardware that vakr saw** (META-023, hirdir P-336, Appendix E.46 decisions 36 to 42 and 59): the maker, model and serial number of each device, and each member of a stack with its number, serial number, model and role. Only what vakr saw goes, never a blank. What a discovery saw counts while the device keeps the address and the hirdir key that it had when the discovery began, so a rename or a change of state doesn't hide it. `vakr inventory report --dry-run` shows it in short. hirdir 0.9.20 and later take it.
- **The field kit walks a device's hardware and a switch stack** (FIELD-002, FIELD-005, Appendix E.46 decisions 54 to 57). The `snmp` profile now also walks ENTITY-MIB's `entPhysicalTable` and CISCO-STACKWISE-MIB's `cswStackInfo`, so the developers can turn a real stack into test data. With `--pseudonymize`, serial numbers, asset IDs and the stack switches' MAC addresses are replaced. [The guide](docs/operations/field-data.md#a-switch-stack) says how to walk a stack, and a Catalyst 9300 alone.

### Changed

- **A device with a new address or new hardware is discovered within a minute** (DISC-002, Appendix E.46 decisions 25 and 60). Before, it waited for its next discovery, up to a day. Now hirdir gets the new hardware's model and serial number soon after the apply. This holds for a change made while the device was in the Ping state too. A set that the old hardware didn't answer is asked again at once.
- **The shared format is contract 1.2.0** (netops-contract D-21, Appendix E.46 decision 43). A bundle may hold hirdir's catalog, `vendors` and `catalog_entries`. vakr passes it over until it recognizes models (ADR-038 phase 1b).
- **Each walk of the field kit stops at 50,000 records** (FIELD-009, Appendix E.46 decision 55). Before, only `--walk-timeout` stopped a walk. At either limit the kit now stops the walk itself, so the device gets no more requests, and keeps what came before. `--max-walk-records` changes the limit, and `manifest.json` notes each walk that reached it.
- **Updates** (TOOLS-002): starlette 1.11.2 (1.10.0) and linkify-it-py 2.2.3 (2.2.2); in the web UI, svelte 5.62.0 (5.61.1) and @tanstack/svelte-query 6.4.12 (6.4.11), and for its development, eslint-plugin-jsdoc 65.8.8 (65.8.6). svelte 5.62.0 deprecates `class:` directives and `{@const}` tags, so the web UI now uses `class` objects and `{const … = $derived(…)}` in their place; the pages render the same.

### Additional Notes

- The update changes `metadata.db` to schema 18 (metadata migration 0018, MIG-002): the store for what devices report of their hardware, and hirdir's declared hardware on each device. It adds no rows and changes no device. `vakr self-update` first backs up `/etc/vakr` and `metadata.db`, and a rollback restores them. No manual update is needed, so the update timer installs this release.
- **A device's hardware shows after its next discovery,** within a day. `vakr inventory rediscover DEVICE` reads it at once. Until then, the Hardware part says "not read yet".
- **With two positions:** update the primary, then the peer right after it. Until both run this release, the node still on 0.12.0 keeps its last copy of the inventory, says why, and goes on polling. Each node catches up after its own update (MPOS-003).
- **Use hirdir 0.9.23 or later** as the inventory source. This release was tested with hirdir 0.9.26 and 0.9.27. vakr recognizes models from hirdir's catalog once a hirdir release exports it (ADR-038 phase 1b).
- **TypeScript 7.1.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-17). typescript-eslint 8.76.0 refuses TypeScript 7 (lint), and openapi-typescript 7.13.0 crashes generating the API types (`check:api`). svelte-check 4.8.1 checks Svelte files with TypeScript 7 only through a content mapper, which the web UI doesn't use yet. 6.0.3 passes all of them. It is tested again when TypeScript publishes its next release.

## 0.12.0 - 2026-12-18

A device's state is now a running status that a NOC operator sets on any device, whatever its source, and hirdir can put a device in Ping and see vakr's own state. An admin can add many devices at once, change the tier of many interfaces of a device at once, and mark interfaces Ignored so that vakr stops polling them. The Collectors page is now Health: it holds Trouble and the health checks, moved from the Admin page, and graphs of vakr's own CPU and memory against the host's.

### New

- **Set a device's state on any device, at any hour** (META-026, ADR-040, Appendix E.45 decisions 1 to 10). vakr's own state is a running status: Active, Maintenance, Ping or Disabled. It stays across restarts and reboots. [The guide](docs/operations/inventory.md#device-states) has the details.
  - **Set state** on the device list, the new **State** box on a device's page, `sudo vakr device state STATE DEVICE...` and `POST /api/v1/devices/state` now take every device: one that `inventory.toml` manages and one from hirdir too. Before, they took only devices added in vakr.
  - The state of `inventory.toml` and of hirdir is a second layer. The polling that stops most counts (all, ICMP only, nothing), and the device is in Maintenance when either layer says so. A Ping device that hirdir puts in Maintenance now gets ICMP alone and the Maintenance mark; before, it lost the mark.
  - A person can't make a device less strict than its source says: that change belongs at the source. The device page shows vakr's state, the source's state, and which one counts, such as "Disabled (by hirdir)".
  - Retiring and taking a device up again stay with its source and the admin.
- **A new role, `viewer`, that only looks** (SEC-006, ADR-040). `sudo vakr user add NAME --role viewer` makes one. Members of the `vakr-view` group are viewers on the local socket.
- **hirdir can put a device in the Ping state, and can show vakr's own state** (META-021, META-023, Appendix E.45 decisions 11 to 16). The shared format, now contract 1.1.0, adds `ping` to hirdir's state of a device. The pull stores it as hirdir's state, beside vakr's own. The report to hirdir gives each device's state as set in vakr, once hirdir's bundle is format 1.1.0 or later: hirdir 0.9.27 and earlier refuse a report with a column they don't know. `vakr inventory report --dry-run` shows each state, or says why it is left out.
- **Ignored interfaces** (META-011, Appendix E.45 decisions 17 to 26). Mark an interface Ignored when nobody needs its data, such as an unused port. vakr then polls nothing of it: no traffic, errors or status. No list, ranking, dashboard or graph shows it, and the acceptance reports expect nothing from it. It stays on its device's page, in a new **Ignored interfaces** section, so you can take it back. Its history starts again then: its graphs show no data for the time it was ignored, never zero. [The guide](docs/operations/policies.md#ignored-interfaces) has the details.
  - An interface that carries a circuit can't be ignored: the WAN rates need it. The web UI, the API, the command line and `inventory.toml` all refuse it and say why. When hirdir puts a circuit on an Ignored interface, the Ignore goes.
  - `inventory.toml`, an import, the API and `vakr interface annotate` take `interest = "ignored"`.
- **Change many interfaces of a device at once** (UI-017, Appendix E.45 decisions 20, 21, 23 and 24). On a device's page, an admin ticks interfaces, or **Select all** in a section, and sets High priority, Primary or Other, ignores them, or stops ignoring them. One change covers up to 1,000 interfaces of the device and is all or nothing. `sudo vakr interface tier DEVICE IFNAME... --tier TIER` (or `--unignore`) and `POST /api/v1/devices/{uuid}/interfaces/tier` do the same. Each interface that changes gets its own audit event: `interface.ignore`, `interface.unignore` or `interface.annotate`.
- **An `ifIndex` column on a device's page** (UI-017, Appendix E.45 decision 22): the number the device gave each interface at its last discovery, to compare with other tools. It can change after the device restarts, and vakr never uses it to tell interfaces apart. The API's interface lists give it as `if_index`.
- **Add several devices at once in the web UI** (META-010, Appendix E.45 decisions 27 to 36). On **Add a device**, choose **Several devices** and paste a list of names and poll addresses, one per line, from a spreadsheet or a CSV file. The site, SNMP credential, tags, groups, state, poll interval, reachability and comment beside the list go to every device. [The guide](docs/operations/inventory.md#adding-many-devices-at-once) has the details.
  - **Check** shows each line's problem, with the checks of `vakr inventory import`, and adds nothing. A name already in use is a problem, never an update.
  - **Add N devices** adds them all or none, up to 500 at once, with an audit event for each device. The page then links to each device added.
  - `POST /api/v1/devices/batch` does the same for an admin, with `check_only` for a check.
- **One Health page** (OBS-001, OBS-004, Appendix E.45 decisions 37 to 46). The Collectors page is now **Health**, at `/health`; `/collectors` still opens it. It holds the collectors and their reasons, the recent problems, now for every role, and, for admins, the checks of `vakr check health`. Both move there from the Admin page. A new part, Performance, draws over 1 h, 24 h or 7 d the collector's CPU against the host's, the collector's memory against the host's, event-loop lag, polls late and missed, and spool use. It lists the slowest devices by poll time and the API's slowest requests. A gap in the data shows as a gap, never as zero. `GET /api/v1/health/performance` answers it.
- **Each health report carries the kernel boot ID, CPU and memory** (OBS-001, Appendix E.45 decisions 37 to 39). vakr reads them from `/proc`, with no new dependency. A measure that can't be read is missing, never zero. Telemetry migration `0005_health_measures.sql` adds six columns to `obs_health_hot`. It is additive: 0.11.0 keeps reading and writing the file.

### Changed

- **Three roles: viewer, operator and admin** (SEC-005, SEC-006, ADR-040). A viewer only looks. An operator also sets a device's state. An admin does everything, as before.
- **An operator now sets a device's state** (SEC-006, ADR-040). The `operator` role views, and sets Active, Maintenance, Ping and Disabled, on the list, on a device's page, and through `PATCH /api/v1/devices/{uuid}` with `admin_state` alone. It doesn't retire a device, take up a retired one, or change anything else: that needs `admin`. Each change keeps its audit event, with the operator's name.
- **A kiosk token is now a `viewer`: it can no longer set a state** (E.12, ADR-040). It views as before. No stored token changes.
- **`inventory.toml`'s `admin_state` writes the file's layer, not vakr's own state** (Appendix E.45 decision 2). A file that says `retired` still retires the device, and a device left out of the file is still disabled. `vakr inventory export --owner file` writes the file's state, so its output still plans as no change.
- Members of the `vakr` group are operators on the local socket; members of `vakr-view` are viewers (Appendix E.45 decision 6).
- **A device's page lists its interfaces in three sections:** Primary interfaces (High priority first), Other interfaces and Ignored interfaces. The last two load when you ask for them. For an admin, each row starts with a check box.
- **The gaps report tells a host restart from a service restart** (MVP-ACC-10, Appendix E.45 decision 40). A stop across which the boot ID changed is now `host_restarted`. Reports stored before the update have no boot ID, and read as `collector_stopped`, as before.
- **Health reports stay in their staging table** (Appendix E.45 decision 38), as interface status records do. Retention deletes them after the native retention days.

### Additional Notes

- The update changes `metadata.db` to schema 16 (metadata migration 0016, MIG-002). For each device that `inventory.toml` manages, it moves the state into the file's layer and sets vakr's own state to Active, so no device changes what is polled. No version moves.
- The update then changes `metadata.db` to schema 17 (metadata migration 0017, MIG-002), so that an interface's mark can be `ignored`. No interface changes. It changes `telemetry.db` to schema 5 (telemetry migration 0005), which only adds columns. `vakr self-update` first backs up `/etc/vakr` and `metadata.db`, and a rollback restores them. No manual update is needed, so the update timer installs this release.
- hirdir takes `ping` and vakr's own state in its next release. Until then nothing changes there.
- **With two positions:** update the primary, then the peer right after it. Until both run this release, the node still on 0.11.0 keeps its last copy of the inventory, copies no observations from the updated node, says why, and goes on polling. A health report from 0.12.0 holds six new keys, which 0.11.0 refuses. Each node catches up after its own update (MPOS-003, Appendix E.45 decision 39).
- **Use hirdir 0.9.23 or later** as the inventory source. This release was tested with 0.9.26.
- **TypeScript 7.1.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-17). typescript-eslint 8.76.0 refuses TypeScript 7 (lint), and openapi-typescript 7.13.0 crashes generating the API types (`check:api`). svelte-check 4.8.1 checks Svelte files with TypeScript 7 only through a content mapper, which the web UI doesn't use yet. 6.0.3 passes all of them. It is tested again when TypeScript publishes its next release.

## 0.11.0 - 2026-12-17

A device can be put in a new state, Ping: vakr polls it with ICMP alone, and its SNMP polling and discovery stop until you change it back. A collector that is not healthy now says why, on the Admin and Collectors pages, in `vakr check health` and in its log. Three faults are fixed: a stack's packet counters, one bad value that cost a device all its counters, and a quick restart of vakr that left a gap unexplained.

### New

- **A new device state, Ping: ICMP alone, until you change it back** (META-025, Appendix E.44). Ping keeps checking that a device answers, and stops its SNMP polling and discovery. A device's label is then its ICMP result, such as "Ping: OK" or "Ping: Down". Its SNMP data shows as not polled, never as zero or down. [The guide](docs/operations/inventory.md#device-states) has the details.
  - The states are Active, Maintenance, Ping, Disabled and Retired. Where you pick one, each choice is one word. Active is what the device form called Enabled, and is still stored as `enabled`.
  - **Set state** on the device list, `sudo vakr device state STATE DEVICE...` and `POST /api/v1/devices/state` set the state of up to 500 devices in one change. Each device that changes gets its own audit event.
  - The gaps report counts Maintenance, Ping (for SNMP) and Disabled as explained, never as lost data. The report to hirdir takes a Ping device's status from ICMP.
  - Ping is vakr's own. hirdir keeps its four states. Where both give a state, the stricter one counts: Active, Maintenance, Ping, Disabled, Retired.
- **A collector that is not healthy says why** (OBS-006, OPS-001, Appendix E.44 decisions 10, 18 and 19). Until now the Collectors page, `vakr check health` and `vakr status` showed only the word, such as degraded. Now each reason has its count, such as "12 collector-side failures in the last 60 s (snmp_transport 12)" or "event loop 1.2 s behind (limit 1 s)".
  - The Collectors page shows the reasons beside the state.
  - `vakr check health` has a new `collector` check. It is WARNING with the reasons for a degraded or overloaded collector, and never CRITICAL.
  - `vakr status` says where to read the reasons.
  - The Admin page shows the reasons and every check of `vakr check health`, with its status and detail.
- **The collector's log names what failed, in one line for each health report** (OBS-002, Appendix E.44 decisions 11 to 17). Each health report (every 60 s, or every poll interval when that is shorter) logs one `collector.faults` event with the count of each kind of failure and at most five devices, "and N more", whatever the number of devices. It logs each change of its state once, as `collector.state`, with the reasons. The first failure of each kind logs its traceback, as `collector.step_failed`, and then at most once an hour. Known secrets are masked in it.
- **A list of recent problems on the Admin page** (OBS-002, Appendix E.44 decision 15): the device, what failed, and when, newest first, at most 50 rows from the last 24 hours. A problem can be the collector's or the device's. A collector's state shows only from a report at most 180 s old, as in `vakr check health`. `GET /api/v1/trouble` answers it for an operator, and `GET /api/v1/health/checks` answers the checks for an admin.
- **`vakr collector once` names every step that failed,** not only the ICMP step (OBS-002, Appendix E.44 decision 17).

### Fixed

- **A device whose packet counters sum past 2^64 is polled again** (SNMP-008, RATE-005, Appendix E.44 decision 20). vakr adds a port's unicast, multicast and broadcast counters into one total. On a stack, that sum passed what a 64-bit counter can hold, so vakr refused it and lost every interface's counters at each poll. The total now wraps at the counters' width, as each counter does, and its rate stays right across the wrap.
- **One interface's bad value no longer costs the whole device its counters** (Appendix E.44 decision 21). vakr now stores each interface on its own. When a device sends a value that can't be stored, vakr drops that interface's sample alone and marks the poll as missing fields. This is the device's fault, so the collector no longer shows degraded for it. The log's device-side `collector.faults` line and the recent problems name the device. A `collector.sample_dropped` line gives the value, at most once an hour. `vakr acceptance gaps` names the gap `snmp_error`.
- **A quick restart of vakr no longer leaves an unexplained gap** (MVP-ACC-10, Appendix E.44 decision 22). `vakr acceptance gaps` saw a stop only in a silence of more than 150 s. A restart of a few seconds, for operating-system patches or `vakr self-update`, left the poll that came due in it unexplained. Now a new collector process marks a restart, whatever its length. This holds for data stored before the update too. vakr being offline never counts against a device.
- Developers: `make resilience-test` now ends with `vakr acceptance gaps`, which must find no unexplained gap (MVP-ACC-06, Appendix E.44 decision 23). Before, the test kept only its own count.

### Additional Notes

- The update changes `metadata.db` to schema 15 (metadata migration 0015, MIG-002), so that vakr's own state can be `ping`. No device changes. It leaves the configuration and `telemetry.db` as they are. `vakr self-update` first backs up `/etc/vakr` and `metadata.db`, and a rollback restores them. No manual update is needed, so the update timer installs this release.
- **With two positions:** update the primary, then the peer right after it. Until both run this release, the peer refuses the primary's metadata, keeps its last copy of the inventory, and goes on polling (MPOS-003).
- **Use hirdir 0.9.23 or later** as the inventory source. This release was tested with 0.9.26.
- **TypeScript 7.1.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-17). typescript-eslint 8.76.0 refuses TypeScript 7 (lint), and openapi-typescript 7.13.0 crashes generating the API types (`check:api`). svelte-check 4.8.1 checks Svelte files with TypeScript 7 only through a content mapper, which the web UI doesn't use yet. 6.0.3 passes all of them. It is tested again when TypeScript publishes its next release.

## 0.10.0 - 2026-12-16

A circuit's rates now mean the same at both ends, and a blank rate takes the port speed. `vakr config edit` checks a file before it saves it, `vakr check health` warns of a mistake that waits for the next start, and names refuse characters that can't be seen. This release has breaking changes: read the Additional Notes before you update.

### New

- **A checked editor for the files in `/etc/vakr`: `sudo vakr config edit FILE`** (CONF-011, Appendix E.14 decision 9). It works like `visudo`. It opens a copy in your editor, and saves only a file that the services would start with. Otherwise it names the line and the problem, and lets you edit again. Until now, a mistake that you saved while vakr ran stopped it at the next reboot. [The guide](docs/operations/updates.md#editing-a-configuration-file) has the details.
  - It edits `config.toml`, the drop-ins, `inventory.toml`, `policies.toml`, and `credentials.toml`, and makes a new file with the right owner and mode.
  - A mistake in another file is named, and doesn't stop you. A change that makes two files disagree is refused.
  - It keeps a backup of the old file, but not of `credentials.toml`, so no second copy of the secrets is left.
  - It restarts nothing, and names the next step, also when a service is down because it refused the old file.
- **`vakr check health` warns of a mistake that waits for the next start** (OPS-001, Appendix E.14 decision 10). The services read their files only when they start. Until now the line said OK while a bad `inventory.toml` or `policies.toml`, or a file that only root can read, waited for the next reboot. The new `next_start` check is WARNING when `sudo vakr config validate` would refuse the files. It gives the kind of mistake; that command names it. It is never CRITICAL, because collection still works. `vakr doctor` shows it too.

### Changed

- **A blank rate of a circuit takes its port speed, and hirdir's rates mean the same at both ends of a circuit** (META-007, RATE-008, Appendix E.41 decisions 12 and 18, E.43 decision 25). A circuit runs at its port speed in both directions unless you set a rate. For example, a port speed of 1000 Mb/s with an upload rate of 40 measures download against 1000 Mb/s and upload against 40. Until now one rate alone counted in both directions.
  - One rate with no port speed is now refused in `inventory.toml`, a CSV import, the API, `vakr interface annotate` and the web UI. The message says to add the port speed or the other rate.
  - Today's numbers stay. Metadata migration 0014 and configuration migration 4 to 5 copy the one rate into the blank direction where only one is set. A CSV file has no version, so add the port speed or the other rate to such a row.
  - An interface on a circuit's Z side now reads hirdir's rates as given: download is what it receives, and upload what it sends. vakr no longer swaps them. So the first pull after the update changes such an interface where the two rates differ.
- **`telemetry.native_retention_days` and `telemetry.rollup_retention_days` can be 3653 at most, which is ten years** (RET-001, RET-002, Appendix E.10). The services refuse to start with a larger number, and name the file and the line. Before, a number from about 740,000 made every hourly retention pass fail, so nothing expired and the disk would fill in time, and one from 1,000,000,000 stopped the start with an internal error.
- **A name may not hold a character that can't be seen** (META-006, META-014, SEC-005, Appendix E.41 decision 19). Such a character, such as U+200B or U+202E, makes two names look the same, or shows a name in another order than the one stored, so a reader could take one name for another. vakr now refuses control and format characters, line and paragraph separators, variation selectors, and the other characters that Unicode lists as showing nothing, in the names of `inventory.toml`, an import, the API and the web UI, in an account's display name, and in a dashboard's name and its widgets' titles. A name already stored keeps working, and other fields of such a record can still be changed.
- Developers: the install test and the systemd test nodes take their package lists from Ubuntu's `main` component alone, which has every package they need (PKG-002 to PKG-005). The lists are 5 MB, not 29, so a slow Ubuntu server holds a test up for less time.
- Package builder: uv 0.13.17 (0.13.15), pinned by digest (PKG-004, TOOLS-002). The browser tests' image takes the same uv.

### Fixed

- **A `conf.d` that the `vakr` user can't open is no longer skipped without a word** (CONF-006, CONF-009, Appendix E.14 decision 11). Both services started without its settings, and `vakr config validate` said that all was well. Now the services refuse to start, `vakr config validate` names the folder, and `vakr check health` warns. The same holds for a `config.toml`, a drop-in or a `policies.toml` that is a link into a closed folder.
- **`vakr check health` no longer gives wrong advice to an account that can't read the databases** (OPS-001, Appendix E.14 decision 11). It said that a healthy node had no database yet, and to run `vakr db migrate`. Now the checks `metadata_db`, `telemetry_db`, `rollups` and `rankings` are UNKNOWN for such an account. `vakr db status` no longer calls such a database missing.
- **`vakr node promote` and `demote` no longer stop collection on a saved mistake** (MPOS-003, Appendix E.14 decision 8, E.39). Both restart the services, which read their files only at their start. Now both commands first make the check that `vakr config validate` makes. When a running service would refuse a file, they name the problem, change nothing, and exit with 78. Correct the file and run the command again. In an emergency, `--no-start-check` goes on anyway. `--no-restart` makes no check, because nothing restarts.
- **`vakr config upgrade` no longer ends in a traceback when `inventory.file` is not text,** such as `file = 5` (CFGM-002, CONF-009). It refuses the file with 78 and names the line, as `vakr config validate` does.
- **`vakr config validate --config-dir DIR` checks the inventory of `DIR`** (CONF-009, Appendix E.26 decision 5). It checked the installed inventory in its place.
- **The spool guide said that `vakr config validate` doesn't check the order of the thresholds.** It does, and also that the limit holds at least four segments.
- Developers: `test_cred_002_logging_filter_redacts_records` no longer fails when it runs twice in one process. pytest adds its own handler, without the filter, to a logger that doesn't propagate; the test now uses a logger outside the registry.
- **The guide named the wrong account for `vakr check health`.** It said that a member of `vakr-view` can run the command. Such an account can't read vakr's files, so it got a WARNING on a healthy node. [The guide](docs/operations/install.md#monitoring-vakr-with-checkmk-or-nagios) now gives a `sudo` rule for this one command.
- **The device and interface pages no longer scroll sideways on a phone** (UI-011). At 375 px the table under each graph, and a long status on the device page, made the page wider than the screen. Now such a table scrolls in its own box, which the keyboard can reach. On a narrow screen a fact goes under its name, so a long value has the whole width.
- **On the device pages the keyboard focus no longer falls to the top of the page** (UI-011, WEB-T08, WEB-T09). After a save, a retirement, or a change to many devices, the focus goes to the message that says what happened, or to the next control. The site and region pages already worked this way.
- **Restore on a retired site or region keeps what you typed in its form** (META-009, DB-003). Before, the form opened again on the restored version, and the text was lost. When someone else changed the record in between, the form still opens on the newest version, as Reload does, so their change is never sent back.

### Additional Notes

- **Before you update, check three things that this release refuses and 0.9.0 took.** With any of them, the update doesn't finish, and collection goes on with the previous release. `vakr self-update` puts that release back by itself.
  - If you set `telemetry.native_retention_days` or `telemetry.rollup_retention_days`, the number must be 3653 or less.
  - If you have a folder `/etc/vakr/conf.d`, the `vakr` user must be able to open it: `sudo -u vakr ls /etc/vakr/conf.d`. If not, run `sudo chmod 0755 /etc/vakr/conf.d`. vakr then uses the settings in it, which it skipped until now, so read them first.
  - A name in `inventory.toml` may not hold a character that can't be seen, such as U+200B or U+202E. `sudo vakr config validate` names any such name.
- The update changes the configuration to `config_version` 5 and `metadata.db` to schema 14 (configuration migration 4 to 5, metadata migration 0014, MIG-002). It leaves `telemetry.db` as it is. `vakr self-update` first backs up `/etc/vakr` and `metadata.db`, and a rollback restores them. No manual update is needed, so the update timer installs this release.
- **With two positions:** update the primary, then the peer right after it. Until both run this release, the peer refuses the primary's metadata, keeps its last copy of the inventory, and goes on polling (MPOS-003).
- **Use hirdir 0.9.23 or later** as the inventory source. This release was tested with 0.9.24. hirdir's pages still call download the rate toward the A side until its next release; vakr reads it as what each end receives.
- **TypeScript 7.0.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-14). TypeScript 7.0 has no JavaScript API until 7.1. typescript-eslint 8.76.0 refuses it (lint), SvelteKit 3.5.3 reports `typescript_unsupported` and asks for TypeScript 7.1 or later (svelte-check), and openapi-typescript 7.13.0 crashes generating the API types (`check:api`). None of them has moved since, so 7.0.2 was not tested again. 6.0.3 passes all of them. It is tested again when TypeScript publishes its next release.
- **Node.js 26.15.1 is held back; the web UI is built with Node.js 26.15.0** (TOOLS-004, recorded 2026-12-17). This holds Node (web/.node-version) and Node (installed). 26.15.1 came out on the day of this release, before its official Docker image, in which the package builds the web UI. It is a regular patch release, not a security one, and the package never ships Node.js. It is applied as soon as the image is published.

## 0.9.0 - 2026-12-14

vakr can now take its regions, sites, devices and circuits from hirdir, follow it every hour, and tell it which devices it reaches. Interfaces have three tiers: High priority, Primary and Other. This release has breaking changes: read the Additional Notes before you update.

### New

- **vakr can take its regions, sites, devices and circuits from [hirdir](https://github.com/robert-patrick-texas/hirdir)** (ADR-037, Appendix E.43; META-017, META-018). Set `[inventory.source]`, then run `vakr inventory pull`, look at `vakr inventory plan`, and run `vakr inventory apply`. [The guide](docs/operations/inventory.md#taking-the-inventory-from-hirdir) has the steps.
  - The bundle comes over HTTPS, with a token of a View-only account, or from a file. A bad, old or foreign bundle changes nothing.
  - A record that can't be applied waits and is listed with the reason.
  - Health check `inventory_source`: warns when the last pull failed, and says why.
- **A vakr that runs already can join hirdir, and leave it again** (META-019, META-020, Appendix E.43).
  - `vakr inventory match` shows which of vakr's regions, sites and devices may be hirdir's, what agrees and what differs. You confirm one, or with `--all` every one where only the name differs. `--undo` takes a match back. A match that is not unique is named, and you choose. Nothing is joined before you confirm it.
  - A matched device keeps its graphs, credential, tags and intervals, and misses no poll. A device with no match stays yours and is polled as before.
  - A circuit that you typed, and that hirdir has with other values, waits until you confirm it.
  - `vakr inventory adopt` gives every record back to vakr after you take `[inventory.source]` out of the configuration. A later return needs no new match.
  - [The guide](docs/operations/inventory.md#joining-a-vakr-that-runs-already) has the steps.
- **With hirdir as the source, hirdir adds the records** (META-020, Appendix E.43).
  - The web UI, the API, `vakr device add`, an import and `inventory.toml` refuse a new device, site or region, and say to tick vakr's box in hirdir. A vakr that works alone adds them as before.
  - The web UI shows only the fields of a record that stay vakr's own. With `inventory.source.address`, it links to the record in hirdir, and so does a refused edit.
  - API: the session answer has `inventory_source`, and a device in a list has `source` and `form`.
- **vakr can follow hirdir every hour** (META-022, Appendix E.43). Turn on `vakr-inventory.timer`. It runs `vakr inventory sync`, which pulls the bundle. With `inventory.source.apply = "auto"` it also applies it, once a person has applied a plan on that node. [The guide](docs/operations/inventory.md#every-hour-by-itself) has the steps.
  - A plan that would stop more than one device, and more than 10% of them, waits for a person, and `vakr check health` warns. `inventory.source.auto_stop_percent` sets the share.
  - By hand, `vakr inventory apply` asks before such a plan. `--yes` answers, unless a newer bundle came after the plan that you read.
  - `auto` needs a list in `security.allowed_target_cidrs`.
  - The timer can be on on both nodes of a pair. It does nothing on the peer, nor on an old primary that came back and was not demoted yet.
- **vakr can tell hirdir what it sees** (META-023, Appendix E.43). Name a token of an Inventory account in `inventory.source.report_token`. hirdir then shows each device as online, degraded or unreachable, and when vakr saw it. [The guide](docs/operations/inventory.md#telling-hirdir-what-vakr-sees) has the steps.
  - The hourly timer sends the report. `vakr inventory report` sends it now, and `--dry-run` only shows it.
  - A device with no fresh reading is reported without a status, never as down. So is one that just got a new address or new hardware, until vakr has polled it.
  - Health check `inventory_source`: warns when a report failed, and names the devices that hirdir did not take.
- **Interfaces have three tiers: High priority, Primary and Other** (META-011, Appendix E.42). Until now High priority and Primary were one thing.
  - High priority interfaces show on the High-priority page, the overview and the kiosk, and in the device's Primary table. Primary ones show in that table alone. The rest are the device's Other interfaces.
  - You can set an interface to High priority, Primary, Other, or Not marked: on its page in the web UI, through the API, with `vakr interface annotate --interest`, in `inventory.toml`, and in a CSV file.
  - Everything that you marked before stays High priority. Move down to Primary what does not belong on the High-priority page.
- **A keyword in an interface's description now puts it in the Primary table** (META-012). The packaged keywords are ISP, WAN and UPLINK. Until now a keyword only gave a tag. A mark always wins, and a keyword never gives High priority. See [the three tiers](docs/operations/policies.md#the-three-tiers).
- API: the fields of a record from hirdir (Appendix E.43; META-016, META-021). A vakr that works alone leaves them empty.
  - A device, a site and a region have `hid`, their key in hirdir, and a circuit has `circuit_hid` and `carrier_hid`. A device's record adds `hostname`, `fqdn`, `operator` and `form`.
  - `GET /api/v1/devices?hid=` and `device-lookup?key=` find a device by its `hid`. Lists and rankings filter by `operator` and `circuit_hid`. In the web UI, `/devices?hid=` opens the device.
  - A record has `closed_fields`, the fields that hirdir decides.
- Developers: `make hirdir-test` runs a pair of vakr nodes against hirdir's own package ([system test with hirdir](docs/development/hirdir-tests.md)).

### Changed

- API: a device's `admin_state` is the state that counts. The new `own_admin_state` is the one that you set in vakr, and `source_admin_state` is hirdir's (META-021). Without hirdir, the first two are always the same.
- API: `circuit_type` in an answer can be a type that is not in vakr's list, because a team can add types in hirdir. A type sent to vakr still comes from vakr's list.
- **An interface's short and long names now mean the same interface** (META-024, Appendix E.43). Where the device reports `Gi0/0/1`, you can write `GigabitEthernet0/0/1` in `inventory.toml`, in an import, and in `vakr interface claim`, `annotate` and `tag`. The Ethernet types, Port-channel, Loopback, Vlan, Tunnel and Null have two forms. Before, only capitals could differ, and such an entry waited as "not discovered yet". vakr still shows the name that the device reports. A file that lists one interface in two forms is now refused, as one that lists it twice always was. See [the inventory guide](docs/operations/inventory.md#interface-annotations-and-vakr-interface-claim).
- **Interface lists have a new order** (UI-006, TUI-006): High priority, then Primary that is sticky or a WAN circuit, then other Primary, then Other. Before, sticky interfaces and WAN circuits came first, whatever their tier. A sticky interface or a WAN circuit that is neither High priority nor Primary now stands first among the Other interfaces.
- API: `interest` can be `high`. The filter `interest=primary` finds High priority interfaces too. An interface's annotation gives `interest` as its mark, which is `null` when it has none, and adds `keyword_interest` and `effective_interest`. In lists, the marker of a High priority interface is `high`, where it was `primary`.
- The small interface graphs on a device's page and on dashboards (UI-016, TIME-003):
  - In, Out, and Errors follow the pointer and the slider, with the time under the slider. Before, they always showed the latest reading.
  - The numbers stand above the description, and the description is cut after two lines, so the graphs and the sliders line up across a row.
  - The time zone is named once above the graphs, not in each box.
- Runtime: fastapi 0.168.1 (0.168.0), uvicorn 0.57.0 (0.56.0), platformdirs 4.15.1 (4.14.10), and linkify-it-py 2.2.1 (2.2.0). The web UI built into the package: SvelteKit 3.5.3 (3.5.2) and Svelte 5.61.0 (5.60.2) (TOOLS-002).
- Developers: typescript-eslint 8.76.0 (8.75.0), eslint-plugin-jsdoc 65.8.3 (65.8.0), Prettier 3.10.3 (3.10.2), jsdom 31.3.0 (31.2.0), Vite 8.4.3 (8.4.2), and hypothesis 6.173.3 (6.173.2) (TOOLS-002).
- Developers: the browser tests' container draws the pages in DejaVu Sans, the wide font of CI's runner, so a layout that only a wide font breaks fails before a push too (UI-011, WEB-T01 to WEB-T11). The first `make web-e2e` after this change builds the image again.

### Fixed

- The browser's **Save image as** and **Copy image** work on a graph (UI-016). In Edge and Chrome both did nothing, because a transparent layer lay over the picture. The picture now also has a background, so its text is readable in any viewer.
- When `inventory.toml` lists a device, a site or a region that the web UI, the API or an import manages, vakr now says to remove the entry from the file (CONF-008). Before, it also offered to retire the record, which doesn't help: a retired record keeps its name, and the file was still refused. Such a device is reported once, not also by its address.
- The policies guide said that vakr reads descriptions again every hour. It reads them at each discovery, every 24 hours by default. To read them at once, run `vakr inventory rediscover DEVICE`.

### Additional Notes

- **Before you update, look through your `inventory.toml`** for an interface that is listed twice, once by its short name and once by its long one, such as `Gi0/0/1` and `GigabitEthernet0/0/1`. Remove one of the two entries. 0.8.0 took such a file, and this release refuses it. `vakr self-update` then fails and puts the previous release back by itself.
- The update changes the configuration to `config_version` 4 and `metadata.db` to schema 13 (metadata migrations 0012 and 0013, MIG-002). It leaves `telemetry.db` as it is. `vakr self-update` first backs up `/etc/vakr` and `metadata.db`, and a rollback restores them. No manual update is needed, so the update timer installs this release.
- **Use hirdir 0.9.23 or later** as the inventory source. This release was tested with 0.9.23. Without `[inventory.source]`, vakr works alone as before.
- **In the first day after the update, interfaces move from Other to Primary:** those described as ISP, WAN or UPLINK that nobody marked. Each device's interfaces move at its next discovery. The High-priority page does not change. To keep an interface out of the Primary table, mark it Other.
- **Don't import a CSV file that 0.8.0 or an older release exported, if it has an `interest` column.** There `primary` meant High priority, and `secondary` stood for every interface that nobody marked. Export again, or delete the column.
- **`vakr config upgrade`, which self-update runs, changes `interest = "primary"` to `"high"` in the annotations of `inventory.toml`** (configuration migration 3 to 4). It leaves keywords and policy rules alone. A file that states no `config_version` counts as version 1, so vakr reads its `primary` as `high`. `interest = "secondary"` had no effect before. Now it marks the interface Other.
- Scripts that call the API: `interest=primary` now finds both upper tiers, and a High priority interface is `high` where it was `primary`. A saved dashboard that filters on High priority keeps its interfaces.
- **With two positions:** update the primary, then the peer right after it. Until both run this release, the peer refuses the primary's metadata, keeps its last copy of the inventory, and goes on polling (MPOS-003).
- **TypeScript 7.0.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-14). TypeScript 7.0 has no JavaScript API until 7.1, which is only a release candidate. typescript-eslint 8.76.0 refuses it (lint), SvelteKit 3.5.3 reports `typescript_unsupported` and asks for TypeScript 7.1 or later (svelte-check), and openapi-typescript 7.13.0 crashes generating the API types (`check:api`). 6.0.3 passes all of them. It is tested again when TypeScript publishes its next release.

## 0.8.0 - 2026-12-12

Regions are now records that can be inside one another, and a circuit has its own download and upload rates, against which vakr measures utilization. Sites and circuits take the field names that hirdir uses, so some names change in files, CSV columns and the API. This release has breaking changes: read the Additional Notes before you update.

### New

- **`vakr check health` is CRITICAL when systemd gave up on the collector or the API** (the Architect's decision of 2026-12-12; OPS-001, Appendix E.27 decision 19). Before, it could stay OK while both were dead. The new `services` check names the service, the reason that systemd gives, such as `start-limit-hit` or exit code 78, and the commands to run next. A service that a person stopped, that is starting or stopping, or that is disabled raises no alarm. The `update` check is now also WARNING while the update timer is on and its last run failed, such as when GitHub could not be reached. See [Monitoring vakr with CheckMK or Nagios](docs/operations/install.md#monitoring-vakr-with-checkmk-or-nagios).
- **Regions in the web UI** (ADR-037, Appendix E.41; META-014, META-015). The Sites page shows the sites under their regions, as a tree, and says which sites have no code. Admins add, move, retire and restore regions there. Every list, the rankings and the dashboard editor filter by region. Wherever a site shows, its region's path shows with it, so two sites of one name can't be confused.
- **Filter by region** (ADR-037, Appendix E.41; META-014). The API's lists of sites, devices, interfaces and WAN circuits, both rankings and their exports take `region`, and a dashboard widget takes `region_id`. A region includes every region inside it. `GET /api/v1/regions` lists the regions with their paths, and how many sites and regions are in each. Search finds a region by its name or code, and regions and sites by a path such as `Americas > Cen`.
- **A circuit has its own fields, the ones hirdir uses** (ADR-037, Appendix E.41; META-007). An interface takes `enterprise_circuit_id`, `circuit_type`, `port_mbps`, `down_mbps` and `up_mbps`, in `inventory.toml`, CSV files, the API, and `vakr interface annotate`. Rates are in Mb/s with at most two decimals, as the interface sees them: traffic downloads into it and uploads out of it. One rate alone applies in both directions. Search finds both circuit IDs, and the API's device, interface and WAN circuit lists filter by `enterprise_circuit_id`.
- **The web UI shows and changes a circuit's fields** (Appendix E.41; META-007, RATE-008). The annotation form says which direction each rate is, and that one rate alone counts in both directions. Where a circuit is faster one way than the other, lists, WAN circuits, rankings and the kiosk show both capacities, and a traffic graph draws a line for each. Search says which circuit ID matched.
- **`inventory.toml` and `policies.toml` have a version, and new releases upgrade them for you** (CFGM-007). Both files take `config_version`, the same number as in `config.toml`; a file without one counts as version 1. `vakr config upgrade`, which self-update runs, rewrites an older file together with the other configuration files. It changes only the lines it must, keeps your comments in place (one at the end of a line that it removes goes with the line), makes a backup, and shows a diff. If one file cannot be upgraded, none is changed. A file outside `/etc/vakr` is upgraded only with `--include-outside`. Until then the collector and every command read an older file as it is. A file from a newer release is refused. A TOML export of the inventory states its version. See [the inventory guide](docs/operations/inventory.md#the-file-and-new-releases).

### Changed

- **`vakr config validate` makes the whole check that the services make at their start** (CONF-009). It now reads the credentials file and `policies.toml` too, where the collector is enabled or runs. It refuses an inventory under `/home` or `/root`, which the services' units hide. It prints a note about one under `/tmp`, and about an API address, port or socket folder that may not work on this host. Run as root, it reads the files as the services' user, so it finds a file that they can't read. It exits with 78 when a service would refuse a file, where it was 1, and so does `vakr config upgrade`. Every problem goes to stderr, followed by the count. `vakr db migrate` makes the same check first. `--no-start-check` migrates anyway.
- **The API refuses a query parameter that the endpoint does not take** (the Architect's decision of 2026-12-12; API-004, API-T03). Before, it ignored one, so a misspelled or renamed filter answered with everything. The answer is 422 `invalid_request`. It names the parameter and the ones the endpoint takes, and `fields` lists each unknown one. Check scripts and links that call the API: remove any parameter that [the API page](docs/operations/api.md) does not list. Sign-in and role are still checked first, with 401 and 403. A list page in the web UI names an address parameter that it does not know, such as `provider` in an old bookmark, and still shows the list. The OpenAPI document ignores unknown parameters as before.
- **Three fields have new names, the ones hirdir uses** (ADR-037, Appendix E.41; META-006, META-007). A site's `timezone` is now `time_zone`. An interface's `provider` is now `carrier`, and its `circuit_id` is now `carrier_circuit_id`. The names changed everywhere: `inventory.toml`, CSV and TOML imports and exports, the API's bodies, answers and filters, policy rules, and the options `--carrier` and `--carrier-circuit-id` of `vakr interface annotate`. `vakr config upgrade`, which self-update runs, changes the names in `inventory.toml` and `policies.toml`, short forms such as `exclude_provider_patterns` included (configuration migration 2 to 3), so you do not edit these files. Nothing else accepts an old name (ADR-031): a CSV column, an API body, or a file at `config_version` 3 that uses one is refused, and the message gives the new name. `provider` still names the source of credentials, and `time.timezone` is still the master time zone.
- API: the overview's `filters.providers` is now `filters.carriers`, the search hit kind `provider` is now `carrier`, and a graph's `window.site_timezone` is now `window.site_time_zone` (ADR-037). The utilization and error ranking exports have the columns `carrier` and `carrier_circuit_id`.
- Metadata migration 0009 renames the three columns and changes no value (MIG-002). Custom dashboards that filter by provider keep their filter: they are read in the old format and saved in the new one, widget schema 2 (DASH-007).
- **Utilization is measured against the circuit's rate, in each direction** (ADR-037, Appendix E.41; RATE-008). An interface with a circuit rate, or a contracted rate from before this release, now shows its percentages against that rate, not against the port's speed: a full 100 Mb/s circuit on a 1 Gb/s port reads 100%, where it read 10%. The order is the capacity override, the circuit's rate, the circuit's port speed, then the reported speed, and every view names the one it used. A tunnel or a subinterface with a circuit rate now gets a percentage too. A percentage is worked out when it is read, so those of past samples change as well. A burst above the rate reads above 100%. The collector still flags a sample only when it is more than the port can carry (RATE-009).
- API: an interface row's `capacity` is now `in_capacity` and `out_capacity`. A utilization ranking row, and its CSV and JSON export, give `in_capacity_bps`, `in_capacity_source`, `out_capacity_bps` and `out_capacity_source` in place of `capacity_bps` and `capacity_source`. The interface list, the WAN circuits and the kiosk show the capacity in place of the contracted rate, so a row has no `contracted_bps` any more. A traffic graph has one `capacity` line, or `capacity_in` and `capacity_out` when they differ, and no `contracted` line. A utilization graph names its capacity in `notes`.
- **A site's code is optional and unique, and its region is a record** (ADR-037, Appendix E.41; META-014, META-015). A blank code stays blank; before, vakr stored the name in capitals. Two sites can't share a code, and `dal1` and `DAL1` are the same code. A site names a region that exists, by its name, code, path or UUID.
- **`contracted_bps` is replaced by `down_mbps` and `up_mbps`** (ADR-037, Appendix E.41; META-007). Metadata migration 0011 sets both from the contracted rate, rounded to 0.01 Mb/s: a T1's 1,544,000 bit/s becomes 1.54 Mb/s. `vakr config upgrade` does the same in `inventory.toml`. The exact old value stays in the database, where nothing reads it. `capacity_override_bps` still takes an exact rate. A CSV column, an API body or a policy facts file that says `contracted_bps` is refused, and the message gives the new names.
- API: a site's `region` is now `{"id", "name", "path"}` or `null`, not a text (META-014). Two sites may have one name, in two regions, so device rows and interfaces have `region` beside `site`, and the ranking exports have a `region` column after `site` (META-015). The overview's quick filters and a widget's heading write a site with its region, as in `Dallas (Americas > Central)`. The TUI's device screen and `vakr status DEVICE` show the region too.
- Admins add, change, move, retire and restore regions through the API: `POST`, `PATCH` and `DELETE` on `/api/v1/regions` (META-014). A region may be inside another one, at most 16 deep.
- `inventory.toml`, TOML imports and exports have `[[regions]]` tables, in any order (META-010, META-014). A site's name is unique in its region, so two regions may each have a `lab`. A site's region, a region's parent and a device's site take a name, a code, a path such as `Americas > US-South > dal1`, or a UUID; a text that fits two records is refused and both are listed (META-015). See [Naming a region or a site](docs/operations/inventory.md#naming-a-region-or-a-site).
- Configuration migration 2 to 3 also makes a `[[regions]]` table of each region text in `inventory.toml`, and removes a site code that is also another site's code or name, as metadata migration 0010 does in storage (CFGM-007). `vakr config validate` and `vakr config upgrade` warn about a region or site name with `>`.
- A policy rule finds a site by its name, its code, or its path (POLICY-003). A name that two sites share matches both.
- Two sites may swap names or codes in one `vakr inventory apply` or import (META-015).
- Metadata migration 0010 makes a region of each region text that a site has, and texts that differ only in case become one region (MIG-002). It clears a site code that is also another site's code or name, in capitals or not, because a code now names a site too, and a device that named a site by its name must still find it. A site's own name in capitals stays its code. The old codes and region texts stay in the table `site_before_0010`.
- Package builder: uv 0.13.15 (0.13.14), pinned by digest. With it, the package bundles CPython 3.15.3 (3.15.2), which is no longer held back (PKG-004, TOOLS-002, TOOLS-004). The browser tests' image takes the same uv.
- Documentation: [ADR-037](docs/adr/ADR-037-inventory-from-hirdir.md), still a proposal, now says how vakr's inventory joins hirdir: regions as records, devices rolled up to sites with locations left in hirdir, unique site codes, utilization measured against a circuit's rate, inventory read from a bundle that hirdir writes, first matches confirmed by a person, who adds, removes and moves devices, and a build in two parts (META-006, META-008, RATE-008). Blueprint Appendix E.41 holds the bounds and the rules of the first part (META-014, META-015).

### Fixed

- After a save, the page of a device, a site, a region or an interface keeps the saved values. Before, a slow read that began earlier could bring the old ones back, and **Retire** was then refused (DB-003).
- **Classification** on an open interface page refreshes with the facts above it (META-013). Before, a change that someone else made showed only after you left the tab and came back.
- **Two or more updates or rollbacks within ten minutes no longer leave the collector and `vakr-api` stopped** (UPD-006, SVC-009, Appendix E.14 decision 7). systemd refuses a service's sixth start in ten minutes, and each update counted. The package and self-update now clear that count before they restart the services.
- **Self-update checks that the services run again** (UPD-006). Before, it could say `health check: ok` and `updated` while both services were stopped. Now each service that ran before must run steadily after an update, or self-update takes the update back and names the service. It must be a new process, so a service that runs without `vakr.target` is now restarted too. It checks a rollback the same way. An update takes a few seconds longer.
- **A mistake in a configuration file no longer stops collection at the next update** (CFGM-003, UPD-006, Appendix E.14 decision 8). The running services read their files only at their start, so an update restarted them onto a file that they refuse, and a rollback could not bring them back. Now `vakr self-update` checks the files first, and changes nothing if a service would refuse one. With `apt`, the package migrates and restarts nothing then: the running services stay on the previous release, and needrestart, which restarts services after `apt` runs, is held back for vakr. Until that installation is finished, `vakr check health` is WARNING, and self-update doesn't start. The package's message names the file and the key, and gives the command that finishes the installation. See [When a configuration file is refused](docs/operations/updates.md#when-a-configuration-file-is-refused).
- When `vakr config upgrade` refuses `inventory.toml` or `policies.toml`, the message gives the line, and the old name of a key that this release renamed, such as `contracted_bps` (CFGM-006). Control characters in a key are replaced, and a long key is cut.
- Device, site, annotation and dashboard forms keep what you typed when you leave the tab and come back. Before, a version that someone else had saved meanwhile replaced it without a word (DB-003).
- The list pages and the forms no longer scroll sideways on a narrow screen, or with a long name (UI-011).
- The graphs and rankings on an open page use a circuit's new rate as soon as it is saved. Before, they kept the old one for up to 60 s (RATE-008).
- The collector and `vakr-api` start when a device in `inventory.toml` names a site that was created in the web UI (CONF-009, META-006). Before, `vakr config validate` called the site missing, and both services stopped at start with exit code 78. `vakr inventory validate` and `apply` read the stored sites, so they still refuse a site that doesn't exist. `vakr config validate` and the services now leave every check of regions and sites to them, and `vakr config validate` says so.
- A refused import of a circuit's rate names the column in the file, such as `down_mbps` (CONF-008).
- Lists and filters now read up to 10,000 sites, as many as vakr stores. Before, they read 5,000, and a device at a site beyond that showed no site (E.26, E.29).
- Enter in a list page's **Carrier** box now applies the filter. Before, the page dropped it and showed every row (UI-009).
- A dashboard widget's carrier filter takes up to 255 characters, as long as an interface's carrier may be. Before, it stopped at 128 (DASH-006).
- The peer copies two records that exchanged a unique name or code between two pulls, such as two devices that swapped names (MPOS-003). Before, the copy failed every minute until someone renamed one of them.
- When a record that only the peer has stops the copy, because the primary has another record of that name, the error names the peer's record (MPOS-003). The guide [two positions](docs/operations/two-positions.md#taking-the-primarys-records-whole) says how to make the peer take the primary's records. A site never stops the copy: the peer's own site gets another name, or loses its code, and the log says so.
- The box that shows the capacity on a traffic graph now draws the line. Before, ticking it changed nothing (UI-010).
- A graph on an open page now draws the quality markers and the scale of each new answer. Before, a refresh moved the lines but kept the shaded stretches from when the page was opened (UI-010, UI-013).
- `vakr config upgrade` shows the diff of a long file in seconds; a full-size inventory file would have taken minutes (E.26).
- `vakr config upgrade` and the other commands that change configuration files write through a link instead of replacing it, keep an edit that someone saves at the same moment, and name each file that they could not put back after a failed write (CFGM-003).
- `vakr config validate` notes an `inventory.toml` or `policies.toml` at an older version, as it does for `config.toml`.
- A `config_version` that the upgrade adds to a file now goes on its first line, so no comment is parted from the table below it. A file outside the configuration directory keeps its full path in the backup, where it cannot replace another file (CFGM-002).

### Additional Notes

- **Before you update from 0.7.0 or earlier, check the files as the services read them,** and correct what is reported: `sudo -u vakr vakr config validate`, and if you have a `policies.toml`, `sudo -u vakr vakr policy validate /etc/vakr/policies.toml`. The old release's self-update doesn't check them first. If a file holds a mistake that the running services haven't read yet, the restart at the end of its update or rollback stops them. From this release on, `sudo vakr config validate` makes the whole check.
- **Also before you update:** if `inventory.toml` has a `contracted_bps` above 10,000,000,000,000 (10 Tb/s), correct it. It can only be a typing error, and vakr refuses the file. `vakr self-update` then goes back to the previous release by itself. With `apt`, the services keep running the previous release: don't restart vakr or reboot, correct the file at once, then run `sudo dpkg-reconfigure vakr`.
- The update changes the configuration to `config_version` 3 and `metadata.db` to schema 11. It leaves `telemetry.db` as it is. `vakr self-update` first backs up `/etc/vakr` and `metadata.db`, and a rollback restores them. No manual update is needed, so the update timer installs this release. If the timer is on, do the checks above before its next daily run.
- **After an update from 0.7.0 or earlier, look once:** `sudo vakr check health`, and `systemctl is-active vakr-collector vakr-api`. If the health check says that the installation is not finished: run `sudo vakr config validate`, correct what it names, then run `sudo dpkg-reconfigure vakr`. The old release's self-update runs this update. It takes the update back when a service has failed, because it asks this release's `vakr check health`. But it doesn't notice a service that starts and dies again and again. Nor can it tell a service that had already failed before the update: put that one right first, or disable it. If a service that you use isn't `active`, `journalctl -u vakr-collector` or `journalctl -u vakr-api` says why. To start the services again, run `sudo systemctl reset-failed vakr-collector.service vakr-api.service`, then `sudo systemctl restart vakr.target`.
- **After you update, three things look different.** The percentages of every circuit with a contracted rate change, those of the past included, because they are now measured against that rate. A code that was also another site's code or name is gone: the Sites page shows which sites have none. And the first `vakr inventory plan` may list changes that you didn't make (next note).
- **Run `vakr inventory plan` after the update, before you apply.** It can show three kinds of lines that come from the update itself:
  - `site lon1: code: LON1 -> none`: vakr had filled in this code from the site's name, and the file states none. To keep it, write it in the file.
  - `region EMEA: name: Emea -> EMEA`: your sites spelled one region in two ways. The database kept one spelling, and the file decides.
  - `site lab: code: none -> LAB9`: a site made by hand had the same code or that name, so the update cleared it on both. The file still states it, and `apply` gives it back to the file's site.
- **If a site made by hand has the name that a site in `inventory.toml` has as its code,** the update clears that code in the database, and the file keeps it. If a device in the file names the site made by hand, `vakr inventory plan` and `apply` then refuse the file and name both sites: give the other site another code.
- **In a new `inventory.toml`, write `config_version = 3` at the top.** Without it, vakr reads the file in the oldest format, where a site's region also declares that region.
- If you keep `inventory.toml` or `policies.toml` in version control, commit the files that the update rewrote. If a deployment tool puts the older files back, vakr still reads them.
- If `inventory.file` names a file outside `/etc/vakr`, the update leaves that file as it is, and vakr reads it in the old format. To rewrite it, run `vakr config upgrade --include-outside` once you will not roll back: the previous release's collector and `vakr-api` do not start on the new format.
- **With two positions:** update the primary, then the peer right after it. Until both run this release, the peer refuses the primary's metadata, says which schema each node runs, and keeps its last copy (MPOS-003).
- Scripts that call the API or import CSV files need the new field names.
- **TypeScript 7.0.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, last tested 2026-12-12). TypeScript 7.0 has no JavaScript API until 7.1, which is only a release candidate. typescript-eslint 8.75.0 refuses it (lint), SvelteKit 3.5.2 reports `typescript_unsupported` and asks for TypeScript 7.1 or later (svelte-check), and openapi-typescript 7.13.0 crashes generating the API types (`check:api`). 6.0.3 passes all of them. It is tested again when TypeScript publishes its next release, and whenever SvelteKit or typescript-eslint adds support for the 7.x API.

## 0.7.0 - 2026-12-12

Every time that vakr shows to a person is now in one master time zone, America/New_York unless you set another. The collector now stops within its time limit, and an internal scheduler error no longer loses track of polls. This release has breaking changes: read the Additional Notes before you update.

### Changed

- **One master time zone for every person and view, `America/New_York` by default** (the Architect's decision of 2026-12-10, ADR-039; TIME-002, TIME-003). Until now an empty `time.timezone` meant the host's zone; the host's zone no longer counts. To keep another zone, set `time.timezone` in `/etc/vakr/config.toml`, for example `"UTC"` or `"Europe/Berlin"`. `vakr config upgrade`, which self-update runs, writes `America/New_York` in place of an empty value (configuration migration 1 to 2), and a file at `config_version` 2 must name a zone. The web UI, the TUI, and command-line text show every time in this zone, on the 24-hour clock, with the zone named, such as `2026-12-10 14:03:22 EST`; no page uses UTC or the browser's zone any more. New backup and download file names carry the time in the master time zone with its offset, as hirdir writes them: `metadata-20261112T210000-0500.db`. Backups named by earlier releases are still found. Field-kit bundle names, `vakr check health` messages, and audit summaries use the master time zone too. `time.timezone` and a site's time zone must name an IANA zone; `localtime`, `posixrules` and `Factory` are refused. A command that cannot read the zone uses America/New_York and says why on stderr. After `time.timezone` changes, reload open pages and kiosk displays. Storage, the API, `--json` output, export content, and logs stay in UTC (TIME-004). The session answer (`GET /api/v1/auth/session`, sign-in, kiosk setup) gains `timezone`, the zone's IANA name.
- Runtime: opentelemetry-api 1.46.1 (1.45.3), which fastapi depends on, is no longer held back (TOOLS-004). fastapi 0.165.2 fixed the call that made `vakr-api` answer 500 with opentelemetry-api 1.46.0. The full suite passes with fastapi 0.168.0 and opentelemetry-api 1.46.1.
- Runtime: fastapi 0.168.0 (0.165.1), uvicorn 0.56.0 (0.55.0), pysnmp 7.1.36 (7.1.34), idna 3.22 (3.21), and platformdirs 4.14.10 (4.14.9). The web UI built into the package: SvelteKit 3.5.2 (3.5.0) and TanStack Svelte Query 6.4.10 (6.4.7) (TOOLS-002).
- Package builder: uv 0.13.14 (0.13.13), Go 1.27.5 (1.27.4), nfpm 2.49.2 (2.49.0), and Node.js 26.15.0 (26.14.0), each pinned by digest or checksum (PKG-004, TOOLS-002). The bundled CPython stays 3.15.2, with python-build-standalone's build of 2026-12-01. The builder image now installs `tzdata`, so the build can check the default time zone (ADR-039).
- Developers: the web UI builds on Node.js 26.15.0 (26.14.0). `web/.node-version` and the package builder move together; `engines` in `web/package.json` stays `>=26.14.0 <27` (ADR-035, TOOLS-002).
- Developers: ruff 0.17.7 (0.17.6), ty 1.4.0 (1.1.0), hypothesis 6.173.2 (6.170.28), pytest-xdist 3.9.0 (3.8.0), httpx2 2.18.1 (2.18.0), snmpsim 1.3.0 (1.2.2), and pysmi 2.0.1 (2.0.0) (TOOLS-002).
- Developers: `make test` waits for a busy host only when the host has 8 CPUs or fewer (the Architect's decision of 2026-12-11; QG-013, Appendix E.40 decision 6). A busy host with more CPUs starts the tests at once with the CPUs that are free, at least one worker. Before, any busy host could wait up to 10 minutes. The CPUs that count are the ones the tests may use, so a container with a 4-CPU quota still waits. `small-host-cpus` in `[tool.testrun]` holds the size.
- Developers: `make check` runs its gates side by side, so it takes about as long as its slowest gate, the test suite (blueprint 17.8, QG-013, Appendix E.40 decision 7). With the faster tests below, it now takes about 21 s on a 64-CPU host, down from about 58 s, and about 43 s on 4 CPUs, down from about 78 s. Every gate still runs when another fails, and any failed gate fails `make check`. Each gate's output appears in one piece when the gate ends. `make check` measures the tests' worker count before the other gates start, so their load never makes the tests wait.
- Developers: the full two-position test cuts 100 devices for 10 minutes, not 8 devices for 30 (the Architect's decision of 2026-12-11; MPOS-T01). It builds a larger backlog in a third of the time, and checks that each node's health warns of the replication lag. It takes 34 minutes with every feature on. Simulated devices now take addresses from `.40`: from `.11`, a fleet of 10 or more gave two devices the nodes' own addresses. A fleet has at most 20 switches and 100 devices, the sizes the simulated IOS XE data supports. Release step 4 runs this test and the resilience test side by side, only at a release.
- Developers: the package, update, two-position and resilience tests try `apt-get update` up to 3 times, 20 s apart, so a mirror caught mid-sync no longer fails a run. A failed fetch now counts as a failure: plain `apt-get update` only warns about it. Installs are not retried, so a real install failure still shows.
- Developers: pytest-repeat 0.9.4, a new development dependency. `uv run pytest --count 20 -n 16 TEST` runs 20 copies of a test at the same time, to check a changed test for flakes in seconds (QG-013).
- Developers: `make package-test` takes about 100 s on a 64-CPU host, down from about 178 s, with the same checks (PKG-002 to PKG-005, QG-010). It builds release N and test release N+1 side by side, then runs the install test and the systemd test side by side. The systemd test node boots while the packages build, and CI's reproducibility build runs beside the tests. The N+1 build skips lintian, because it differs from N only in its version and N is linted in the same run; `build-deb.sh --no-lintian` refuses any build without `VERSION_OVERRIDE`. Each job writes its own log under `dist/package-test/logs/`, printed whole when the job ends. Each package build runs its builder image by a tag of its own and removes its container on Ctrl-C.
- Developers: `make test` runs at most 16 workers, up from 8 (the Architect's decision of 2026-12-11; QG-013, Appendix E.40).
- Developers: `make test` is about 4 s faster with the same checks (QG-006, QG-013, Appendix E.40). `coverage report` prints the coverage and holds the 90% gate, and reads the source files once; pytest-cov's report read them twice. Each pytest process exits without Python's final garbage collection, which took each worker about 1.4 s.
- Developers: the tests wait less, with the same checks (QG-013). Test servers stop at once, the API tests share one app for each middleware setting, the collector, stop and spool tests wait for the event or use short test-only cadences, and the simulated-day load test shares its step results. The tests' summed time fell from about 177 s to about 129 s, and pytest on 16 workers from about 34 s to about 16.5 s. A rediscover test no longer stalls for 300 s on a loaded host (DISC-003).
- Developers: `make web-e2e` runs the browser tests side by side, and in a container with no network (QG-013, WEB-T01 to WEB-T11, Appendix E.40 decision 5). They took about 31 s on 16 workers on a 32-CPU host, down from about 167 s on one worker, and about 85 s on 4 CPUs. Each spec file gets fresh test servers, so no file depends on another. Other containers that start or stop on the host no longer break the tests with `net::ERR_NETWORK_CHANGED`, so they can run beside `make package-test`. The first run builds the test image, which took about 75 s. `VAKR_E2E_CONTAINER=0` runs the tests on the host, as CI does. The remote-browser setting `PW_WS_ENDPOINT` is gone: the container has its own Chromium.
- Developers: Playwright 1.66.0 (1.65.2), ESLint 10.17.0 (10.16.0), typescript-eslint 8.75.0 (8.74.0), eslint-plugin-jsdoc 65.8.0 (65.7.1), svelte-check 4.8.0 (4.7.9), jsdom 31.2.0 (31.0.1), Vite 8.4.2 (8.4.1), and @types/node 26.6.12 (26.6.11) (TOOLS-002). Playwright 1.66.0 needs its own Chromium build: run `npx playwright install chromium` in `web/`.

### Fixed

- `scheduler.shutdown_grace` now allows at most 60 seconds, down from 300 (SVC-003, SVC-T06, Appendix E.27 decision 18). The rest of a stop is planned for 45 seconds more, and systemd kills the collector when its stop takes longer than 120 seconds. A larger grace could therefore get the collector killed in the middle of its stop. **If your configuration sets a grace above 60 seconds, lower it before you update.** Otherwise the configuration fails validation: the collector and `vakr-api` do not start, and `vakr self-update` rolls the update back. `vakr config validate` shows the file and line.
- An internal error in the collector's scheduler now ends polling the way a stop does (SVC-003, SVC-009, SVC-T07, Appendix E.25 decision 11). Polls already running get `scheduler.shutdown_grace`, and every poll that will not run is recorded. Before, such polls were neither finished nor recorded. The error is logged once as `collector.component_failed`, and the collector exits 1, so systemd restarts it. An error during a stop is now logged and exits 1 too; before, the stop hid it and exited 0.
- When a collector stop begins, ingestion and database maintenance now start nothing new (SVC-003, SVC-T08, Appendix E.36 decision 11). Before, they learned of the stop only after the running polls ended, so a new database write, with its retries, or a new maintenance pass could still start and make the stop longer. A write or a pass already under way still finishes, and the stop still makes a last write. If a write failed just before the stop, the last write now tries that batch again and then writes what was spooled after it, with one attempt each. Before, it tried only the failed batch, so the records spooled during the stop, the last health report among them, waited for the next start. What the stop cannot write stays in the spool for the next start, as before.
- A collector stop now ends the ingester's wait between write cycles at once (SVC-003, Appendix E.36 decision 11). Before, the ingester looked for a stop only every 0.5 s, so a stop could take up to 0.5 s longer.

### Additional Notes

- **Before you update, check three things:**
  - **Time zone.** If `time.timezone` is empty, vakr changes from the host's zone to America/New_York. To keep another zone, set it, for example `"Europe/Berlin"`. If it holds `localtime`, `posixrules` or `Factory`, set an IANA name, or the configuration fails validation.
  - **Stop grace.** If `scheduler.shutdown_grace` is above 60 seconds, lower it. Otherwise `vakr self-update` rolls the update back.
  - **File names.** If a script looks for backup or download files by name, change it: the time in a name now ends in the zone's offset, such as `-0500`, not `Z`.
- The update changes the configuration to `config_version` 2, and no database schema. `vakr self-update` first backs up the configuration and the databases, except `telemetry.db`, and a rollback restores them. No manual update is needed, so the update timer installs this release. On two positions, update the peer right after the primary.
- **CPython 3.15.3 is held back; vakr stays on 3.15.2** (the `make updates` row `Python (interpreter uv selects)`; TOOLS-004, recorded 2026-12-10). 3.15.3 came out on 2026-12-08. python-build-standalone built it on 2026-12-10, after uv 0.13.14, the newest uv, came out. uv installs only the builds its own release lists, so neither development hosts nor the package builder can install 3.15.3 yet. It is tested again when uv publishes its next release.
- **TypeScript 7.0.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, retested 2026-11-14, 2026-11-26, 2026-12-03, 2026-12-04, 2026-12-10, and 2026-12-12). TypeScript 7.0 has no JavaScript API until 7.1, which is only a release candidate. typescript-eslint 8.75.0 refuses it (lint), SvelteKit 3.5.2 reports `typescript_unsupported` and asks for TypeScript 7.1 or later (svelte-check), and openapi-typescript 7.13.0 crashes generating the API types (`check:api`). The unit tests and the build pass with it. 6.0.3 passes all of them. TypeScript 7 is tested again when TypeScript publishes its next release, and whenever SvelteKit or typescript-eslint adds support for the 7.x API.

## 0.6.4 - 2026-12-04

Admins now add, change, and retire sites in the web UI and the API, and move or retire devices in bulk. A collector restart during a storage outage resumes collection sooner, and every component and dependency is on its newest release, with TypeScript held on 6.0.3. The update migrates `metadata.db` to schema 8 after backing it up, so the update timer installs it; on two positions, update the peer right after the primary.

### New

- Documentation: [a feature list](docs/features.md) of what vakr does, by functional area, with what is planned after the MVP, what is out of scope, and a comparison with MRTG and SmokePing. The README now links to it, and its status line describes MVP acceptance instead of "pre-alpha".
- Release notes on GitHub end with a lines-of-code table and a versions table, generated by `tools/release` (VER-006, VER-007, owner 2026-11-14). cloc counts the files git tracks at the release commit by language, and leaves out generated files: the lockfiles and hash pins that record third-party packages, the OpenAPI document, and the ADR-021 benchmark digests. A statement under the table says the counts cover first-party content only. The versions table lists Python, from the built package, and the prominent components and dependencies. From this release on it shows the previous release's versions and this release's side by side, with each change in bold. The 0.6.3 notes on GitHub now carry both tables, in their single-column first form. Developers: cloc must be installed on the release host (`sudo apt install cloc`), and `uv run tools/release/release.py --print-notes` shows the notes a release would publish.
- Admins add, change, retire, and restore sites in the web UI (**Sites** → **Add a site**, and each site's **Edit**) and through the API (`POST /api/v1/sites`, `GET`, `PATCH`, and `DELETE /api/v1/sites/{uuid}`) (META-006, Appendix E.37; the owner's decisions of 2026-11-26). Only admins can change sites; operators see them read-only. A site has the fields of a `[[sites]]` table, with a free-text region. A site that `inventory.toml` manages stays read-only. Retiring a site is a soft delete: it keeps its name and can be restored, and no device may name it meanwhile. A site that still holds devices, retired ones included, is not retired. A device that `inventory.toml` manages, even a disabled one, moves only in the file.
- Admins select devices on the device list and move them to a site, or to no site, or retire them, in one change of up to 500 devices that is all or nothing (`POST /api/v1/devices/move` and `/devices/retire`, Appendix E.37). A device that `inventory.toml` manages refuses the whole change. Each changed device is audited on its own.
- Documentation: two proposed decisions for working with the owner's inventory, hirdir, and network map, sunstone. [ADR-037](docs/adr/ADR-037-inventory-from-hirdir.md): hirdir's HID as the key of a site, a device, an operator and a circuit; the fields vakr shares with hirdir under hirdir's names; a circuit's IDs and rates as hirdir and sunstone hold them (`enterprise_circuit_id`, `carrier`, `carrier_circuit_id`, `down_mbps`, `up_mbps`); the inventory pulled from hirdir and what vakr sees reported back; and an integration reader (API-003). To be built before the production install. [ADR-038](docs/adr/ADR-038-observed-hardware-and-object-sets.md): serial numbers and models from ENTITY-MIB, a copy of hirdir's catalog, a device's form (stack, cluster), and object sets that add SNMP objects by model and form, so that a switch stack is polled for more than a router. After the 14-day parallel run. Nothing of either is built yet (owner, 2026-11-26).
- Developers: `make test` runs the Python tests on parallel workers, one for each idle CPU, as far as the free memory and any container limit allow, and at most 8 (QG-013, Appendix E.40, owner 2026-11-14). On a busy host it checks again every 15 seconds, for at most 10 minutes, and then starts anyway. Coverage is combined over the workers, and the 90% gate is unchanged. On a shared 32-CPU host the suite took about 35 seconds instead of 161. `make test TEST_WORKERS=1` runs one process, as before. pytest-xdist 3.8.0 runs the workers, a new development dependency with its own dependency execnet 2.1.2, and `tools/testrun`, a new portable tool, chooses how many. `make check` and CI run the full suite as before.
- Developers: `make test-changed` runs fewer tests for the work between releases (QG-014, owner 2026-11-14). A change inside a tool folder runs the tool's own tests and the tests that name it, a change to a test file runs that file, and a change to a document runs the tests that name it. Every other change, including any change under `src/`, runs every test, without coverage. It is not a gate: run `make check` before a push. [Running the tests](docs/development/testing.md) gives the rule.

### Changed

- Release notes follow one layout from this release on: a summary of one to three sentences, then New, Changed, Fixed, and Additional Notes, skipping empty topics, then the two tables (VER-005, owner 2026-11-14). The release preflight stops a release whose changelog section breaks the layout. Dependencies held back after a failed test are named under Additional Notes, which replaces "Held dependencies" and "Notes for operators". The preflight also stops when a hold in `tools/check-updates/update-exceptions.toml` is not named there (TOOLS-004).
- The release checklist starts with checking for, and updating to, the latest version of every component and dependency. A dependency is held back on its known-good version only when its new release fails vakr's tests and there is no simple fix. The release notes name the obstacle, and the dependency is tested again when it publishes its next release (TOOLS-002, TOOLS-004).
- Runtime: cryptography 51.0.1 (50.0.2), fastapi 0.165.1 (0.162.0), uvicorn 0.55.0 (0.54.0), pysnmp 7.1.34 (7.1.30), pydantic 2.14.4 (2.14.1), pydantic-core 2.50.5 (2.50.1), anyio 4.16.0 (4.15.1), click 8.5.1 (8.5.0), platformdirs 4.14.9 (4.13.7), tomlkit 0.15.3 (0.15.2), markdown-it-py 4.3.0 (4.2.0), mdit-py-plugins 0.7.0 (0.6.1), argon2-cffi-bindings 26.2.0 (26.1.0), annotated-doc 0.0.7 (0.0.5), idna 3.21 (3.20), and typing-inspection 0.4.5 (0.4.4). The web UI built into the package: SvelteKit 3.5.0 (3.1.0), Svelte 5.60.2 (5.57.3), devalue 6.0.4 (5.9.4), TanStack Svelte Query 6.4.7 (6.3.6), and TanStack Svelte Table 9.3.2 (9.3.1) (TOOLS-002). cryptography 51.0.0 is a major release: its wheels are built with OpenSSL 4.1.1, and it deprecates DSA. vakr's certificate inspection (EGRESS-003) needed no change.
- Package builder: uv 0.13.13 (0.13.6), Go 1.27.4 (1.27.3), nfpm 2.49.0 (2.48.0), and Node.js 26.14.0 (24.22.1), each pinned by digest or checksum, and the wheel's build backend hatchling 1.33.0 (1.32.4) with packaging 26.4 (26.3) and tomlkit 0.15.3 (0.15.2), pinned by hash in `packaging/build-constraints.txt` (PKG-004, TOOLS-002). The bundled CPython stays 3.15.2; uv 0.13.13 takes python-build-standalone's build of 2026-12-01 (2026-11-24).
- Developers: the web UI builds on Node.js 26.14.0, the 26 LTS line since 2026-10-28 (24.22.1). `web/.node-version`, `engines` in `web/package.json` (now `>=26.14.0 <27`), the package builder, and `@types/node` 26.6.11 (24.19.2) move together (ADR-035, TOOLS-002). Install Node 26 on development hosts and the release host; with `engine-strict`, npm refuses Node 24.
- Developers: ruff 0.17.6 (0.17.3), ty 1.1.0 (0.0.93), coverage 7.18.0 (7.17.0), hypothesis 6.170.28 (6.170.12), httpx2 2.18.0 (2.16.0), and md2html's inline pins markdown-it-py 4.3.0 and mdit-py-plugins 0.7.0. ty renamed the rule `unresolved-attribute` to `missing-attribute`, and no longer needs one ignore in `vakr.api.app` (TOOLS-002).
- Developers: Playwright 1.65.2 (1.64.1), typescript-eslint 8.74.0 (8.72.1), ESLint 10.16.0 (10.13.0), eslint-plugin-jsdoc 65.7.1 (65.4.2), eslint-plugin-svelte 3.24.1 (3.23.1), svelte-eslint-parser 1.13.0 (1.10.0), globals 17.15.0 (17.13.0), Prettier 3.10.2 (3.9.10), prettier-plugin-svelte 4.2.0 (4.1.1), svelte-check 4.7.9 (4.7.7), Vite 8.4.1 (8.3.5), Vitest 5.1.2 (5.0.5), jsdom 31.0.1 (30.1.3), @axe-core/playwright 4.14.1 (4.14.0), @sveltejs/adapter-static 4.0.1 (4.0.0), and @sveltejs/vite-plugin-svelte 7.3.3 (7.3.1). The new Prettier puts the text of 30 Svelte elements on its own lines; only whitespace changed, and Svelte trims it, so the pages render the same. CI uses astral-sh/setup-uv 10.4.2 (10.3.2) (TOOLS-002).
- Developers: `make check` now runs `make audit` as its last gate (QG-008), so a local check finds a known vulnerability before CI does. It is the one gate that needs network access, to read the vulnerability database. From 2026-11-14 a vulnerability failed only CI's `audit` job while local checks passed.
- Developers: S3 of `make resilience-test` restarts the collector during a poll, 0.3 s after a device's slot (owner, 2026-12-03). The telemetry store refuses writes at that time. The run fails unless systemd stopped the collector during that poll and the poll is stored after the outage. In `make check`, a new test holds a poll in flight at a clean stop and refuses every write. The next run must then store everything the first run spooled. A second test checks that the spool pump keeps a record that arrives as it stops (`tests/unit/app/collector/test_col_stop_in_flight.py`; SVC-T03, STORE-004, STORE-014, SPOOL-T04, E.36 decision 9).
- Developers: `tools/check-updates` compares every exact `name==version` pin of the requirements files that `[pypi] requirements` names (TOOLS-001, TOOLS-T11). vakr lists `packaging/build-constraints.txt`, the package build's hash-pinned build backend, which `uv.lock` does not cover, so the release gate (TOOLS-005) now stops while a pin there is behind. A missing file, or one without an exact pin, is `unknown`. `[pypi]` now rejects unknown keys.

### Fixed

- Runtime: opentelemetry-api 1.45.3 (1.45.1), which fastapi depends on. pip-audit reports CVE-2026-126360 in 1.45.1, fixed in 1.45.2, so CI's `audit` job failed from 2026-11-14 on (QG-008).
- Developers: cross-spawn 7.1.2 (7.0.6), which ESLint depends on. npm reports GHSA-ghv9-86vm-4v8m, a critical command injection on Windows, in 7.0.0 to 7.0.6, so `make web-audit` and CI's `audit` job failed from 2026-12-01 on (QG-008). It is a development tool only: nothing in the package uses it.
- Developers: the systemd test nodes of `make package-test`, `make mpos-test`, `make resilience-test`, and `make github-update-test` set `net.ipv4.ping_group_range` themselves, with one shared `docker run` option, `ICMP_RANGE_OPT` in `packaging/container/testlib.sh` (owner, 2026-12-03). Docker leaves the range at the kernel default when Docker itself runs in a user namespace, such as nested in an unprivileged LXC container. The collector's ICMP startup check then failed in the node (exit 78), and every check that needs a running collector failed with it (ICMP-012, PKG-003, MVP-ACC-06). Nothing in the package changed.
- Developers: a field kit test failed about once in 500 runs: the check that a pseudonymized bundle leaks no identity found `77123` inside random text, such as a pseudonym, a SHA-256 digest, or a clock reading (FIELD-005). The test's fake device now uses identities that random text cannot hold by chance, such as the circuit ID `QZ77123` and the whole MAC address, and the check still searches the bundle for each as plain text. 3,000 runs passed. Nothing in the field kit changed.
- Developers: `make resilience-test` could log a stop up to 1 s late. It then reported a slot as silent loss, although the stopped collector rightly never polled it. One run of 2026-12-03 failed this way in S3, and the collector lost nothing. The harness read the time with `date +%s%6N`. On Ubuntu 26.04, `date` (uutils coreutils 0.10.0) drops the leading zeros of the nanoseconds before it cuts six digits. It therefore read late in the first 0.1 s of every second. The harness now reads bash's `EPOCHREALTIME` (MVP-ACC-06, E.36 decision 8). Nothing in the package changed.
- Developers: the package build installs the locked dependencies without reading `pyproject.toml`'s uv settings (PKG-004, TOOLS-004). A held package's `NAME<VERSION` constraint there stopped the hash-checked install, which accepts exact pins only. The first held Python package, opentelemetry-api, showed it.
- A restart of the collector while the telemetry database refuses writes now resumes collection within about 12 seconds, instead of about 30 (SVC-003, Appendix E.36 decision 10). The stopping collector used to make every write attempt left in its retry cycle, each one waiting 5 seconds for the database, and to start every telemetry upkeep pass that was due. Now it makes one last write attempt and finishes only the upkeep pass in progress. Observations it cannot store stay in the spool, and the next start stores them, as before.

### Additional Notes

- Metadata migration `0008_site_retired.sql` adds a site's retired state to `metadata.db` (schema 8) when the package runs `vakr db migrate`. Every existing site stays in use, and no record's version changes, so collectors do not re-plan. Self-update backs up `metadata.db` before migrating and restores it on rollback, so no manual update is needed. On two positions, update the peer right after the primary, as for every release: the metadata pull requires both to have the same schema.
- **opentelemetry-api 1.46.0 is held back; vakr stays on 1.45.3** (TOOLS-004, recorded 2026-12-04). 1.46.0 came out on the release day. fastapi 0.165.1, the newest release, calls `opentelemetry._logs.get_logger()` in a way 1.46.0 no longer accepts, so `vakr-api` answered 500 to every request and 138 tests failed. 1.45.3 passes all of them and has no known vulnerability. It is tested again when fastapi or opentelemetry-api publishes its next release.
- **TypeScript 7.0.2 is held back; the web UI stays on TypeScript 6.0.3** (TOOLS-004, first recorded 2026-10-27, retested 2026-11-14, 2026-11-26, 2026-12-03, and 2026-12-04). TypeScript 7.0 has no JavaScript API until 7.1. typescript-eslint 8.74.0 refuses it (lint), SvelteKit 3.5.0 reports `typescript_unsupported` and asks for TypeScript 7.1 or later (svelte-check), and openapi-typescript 7.13.0 crashes generating the API types (`check:api`). The unit tests and the build pass with it since SvelteKit 3.5.0. 6.0.3 passes all of them. TypeScript 7 is tested again when TypeScript publishes its next release, and whenever SvelteKit or typescript-eslint adds support for the 7.x API.

## 0.6.3 - 2026-10-28

Fix release. `vakr self-update` restarts the services once instead of twice, installing the version already installed really reinstalls it, and the package depends on `tzdata`. It changes no database schema and adds no options, so the update timer installs it, and `sudo vakr self-update --rollback` returns to 0.6.2. The update to 0.6.3 itself still restarts the services twice, because the installed 0.6.2 updater runs it; updates from 0.6.3 on restart once. From this release on, releases are normal GitHub releases, never marked pre-release.

### Fixed

- `vakr self-update` restarts the collector and the API once, not twice (UPD-002, Appendix E.36 decision 6). The package's install script already restarts `vakr.target`, and a post-install hook restarted it again, so collection paused twice, about 3 seconds each in the resilience test. The hook is gone; only a rollback restarts after restoring the configuration and the database. The installed release's updater runs an update, so updating *to* this release from an earlier one still restarts twice. Updates from this release on restart once.
- `vakr self-update --version X` or `--file` with the version already installed now reinstalls it, as the update guide says, so it repairs a damaged install (UPD-004, Appendix E.36 decision 7). Before, `apt-get` reported "already the newest version" and changed nothing, and self-update still reported success.
- The package now depends on `tzdata` (TIME-002, TIME-003). The bundled Python finds time zones only in the host's database. On a host without it, such as a minimal or container image, the display zone fell back to UTC, and a configured timezone or a site's timezone in the inventory was rejected as "not an IANA timezone". A full Ubuntu Server install normally has `tzdata` already.

### Changed

- Releases are published as normal GitHub releases, never marked pre-release unless the owner asks (owner, 2026-10-28; VER-004). Every packaged version downloads like any other release, and GitHub's latest links point at the newest one. `tools/release/release.toml` now sets `prerelease = "never"`. Releases 0.1.0 to 0.6.2, marked pre-release under the earlier rule for 0.x versions, are now normal releases too. The `update.channel` default stays `prerelease`, which accepts every release.
- Field kit: a pseudonymized run's final line now ends with `pseudonym key id <16 hex digits>`, a one-way id of the pseudonym key (FIELD-005, FIELD-009). The key belongs to the collection: every host that pseudonymizes for it, the vakr nodes and the MRTG and SmokePing host alike, must use the same key, or the parallel-run report cannot join their bundles (Appendix E.34 decision 7). After the first run on each host, check that they all show the same id.
- Runtime: platformdirs 4.13.7 (4.13.6). Developers: ty 0.0.93 (TOOLS-002).
- Developers: `make resilience-test` now starts the node on the previous published release and, as its first scenario (S0), updates it to the package under test with `vakr self-update --file` while the collector and the API run (MVP-ACC-07). The accounting covers the update, so a poll lost to it fails the run. `RESIL_FROM` picks another starting release. The package is signed for the run with a throwaway key that only the starting node trusts (Appendix E.36 decision 5). S0 then reinstalls the package with its own updater and checks that it restarts the collector exactly once.

## 0.6.2 - 2026-10-27

Fix release. Editing a down interface's annotation or tags no longer restarts its stale countdown. Metadata migration `0007_interface_inactive_since.sql` adds one column; self-update backs up `metadata.db` first and restores it on rollback, so this release carries no manual-update marker, the update timer installs it, and `sudo vakr self-update --rollback` returns to 0.6.1. On two positions, update the peer right after the primary, as for every release: the metadata pull requires both to have the same schema. No options are added.

### Fixed

- A down interface's 10-day stale countdown no longer restarts when its annotation or tags are edited (LIFE-003, Appendix E.6). vakr now stores when each interface became inactive and counts the ten days from then; only a lifecycle change moves that time, so editing a comment, tags, or the annotation of a down port, or claiming it for `inventory.toml`, leaves its countdown alone. Before, the countdown started again at every edit, and a port edited every few days never went stale. On two positions the peer takes the time from the primary with the rest of the interface.
- Metadata migration `0007_interface_inactive_since.sql` adds that time to `metadata.db` (schema 7) when the package runs `vakr db migrate`. Interfaces that are already inactive or stale at the upgrade count from their last change, the best evidence the old schema kept, so one edited shortly before the upgrade may take a little longer than ten days to go stale, once. Self-update backs up `metadata.db` before migrating and restores it on rollback, so `sudo vakr self-update --rollback` still works and no manual update is needed.

### Changed

- Developers: pytest 9.2.0 (TOOLS-002).
- Developers: `make secrets` scans every tracked file for secrets with gitleaks 8.30.1 (QG-007), and CI's `secrets` job runs it after the gitleaks action. The action scans only the first-parent commits of a push, so commits that arrived on a merged branch were never scanned. `.gitleaks.toml` keeps the default rules and allows only interface names such as `GigabitEthernet0/0/0`, which read as access keys. The action now installs the same gitleaks release, and `make updates` watches both pins. `make secrets-history` scans every commit on every branch. A full-history scan on 2026-10-27 found no real secret, only a test fixture's made-up key id, which `.gitleaksignore` records.

## 0.6.1 - 2026-10-27

Fix release for two-position deployments. It changes no database schema and adds no options, so the update timer installs it, and `sudo vakr self-update --rollback` returns to 0.6.0. A single-position node behaves exactly as on 0.6.0.

### Fixed

- Two positions: a replication page now counts the interface status records it carries against its 6 MiB budget (E.13, ADR-024 decision 31). Before, a page near the budget whose polls carried many status records, such as the baseline recorded at every collector start, could pass the partner's 8 MiB answer limit and be refused on every retry, stopping observation replication at that point. Only two-position deployments are affected.

### Changed

- Developers: `make version` (VER-003) no longer counts another package's pin at the same number as a hard-coded copy of vakr's version, so a dependency pinned at `==`, `>=`, `<=`, `~=`, `!=`, or `===` that number passes; a pin of vakr itself still fails (`--project vakr`).

## 0.6.0 - 2026-10-27

The first M6 (MVP acceptance) release. It adds the tools that turn the parallel run with MRTG and SmokePing into acceptance evidence, manual device entry, bulk inventory import and export, and node promotion. It adds no options. Telemetry migration `0004_interface_status.sql` is additive (`compat: additive`), and every release that can be rolled back to (0.4.0 and later) reads it, so this release carries no manual-update marker and the update timer installs it (E.14).

### Added

- **Manual device entry** (27.4, META-008, META-009; Appendix E.37; [inventory](docs/operations/inventory.md)).
  - **Ways to do it:** admins can add, change, and retire devices in the web UI (**Devices → Add a device**, **Edit device**), with `vakr device add|set|remove|show`, or through API v1 (`POST /api/v1/devices`, `PATCH` and `DELETE /api/v1/devices/{uuid}`). The same checks as `vakr inventory apply` apply.
  - **Effect:** devices added this way are managed in vakr, and collectors discover them within a minute. Retiring a device keeps its history.
  - **Ownership:** devices that `inventory.toml` manages are shown read-only, naming the file.
- **Classifying interfaces in vakr** (META-007, META-011, META-013; E.37).
  - The interface page shows and edits the annotation: interest, sticky, WAN circuit, provider, circuit, rates, vakr tags, and comment.
  - The interface list can select interfaces and tag them at once, and both interface lists offer **Only not yet classified**.
  - The same is available as `vakr interface annotate` and `vakr interface tag`, and as `PATCH /api/v1/interfaces/{uuid}/annotation` and `POST /api/v1/interfaces/tags`.
- **Bulk inventory import and export** (META-010, META-013; E.38; [bulk import and export](docs/operations/inventory.md#bulk-import-and-export)).
  - **Import:** `vakr inventory import FILE` reads a device CSV, an interface-annotation CSV, or a TOML file in the `inventory.toml` format, and shows what it would change. `--apply` writes it in one transaction, audited per change. Problems are listed by row and column, and any one of them stops the whole import.
  - **Ownership:** an import writes the same records the web UI writes, and new ones are `api:import`. It never changes what `inventory.toml` manages or claims, never moves a record between owners, and never disables or deletes anything. A column left out keeps what is stored; an empty cell clears it.
  - **Export:** `vakr inventory export [--format toml|csv]` writes the stored sites, devices, and interface annotations with their UUIDs and owners, byte for byte the same for the same records. Importing an export unchanged plans as no changes, and a TOML `--owner file` export is a valid `inventory.toml`. `--unannotated` lists every interface with its description, for classifying interfaces in a spreadsheet.
- **Node promotion** (MPOS-003, MPOS-006, ADR-024 decisions 23–30, E.39; [losing the primary](docs/operations/two-positions.md#losing-the-primary)).
  - **Promote:** `sudo vakr node promote` makes a peer the metadata primary when the primary is lost. It reports the newest metadata pull and its age, and refuses without `--force` while the old primary still answers or when that cannot be told. It rewrites `[node]` for you, with a backup, records the old values, audits the change, and restarts only `vakr-collector` and `vakr-api`. Observations keep replicating both ways.
  - **Two primaries:** while the partner's latest "primary" answer is at most 5 minutes old, the `replication` check of `vakr check health` is CRITICAL and names the node to demote. `vakr status`, the TUI, and the web UI show `TWO PRIMARIES`. After 5 minutes with no newer answer, for example when the old primary was switched off instead of demoted, the check is a WARNING saying when the partner was last seen as a primary. No device's state changes.
  - **Demote:** `sudo vakr node demote` makes a returning old primary a peer of the new one. It writes its resync marker before it changes the role; if it cannot, nothing changes and it exits 1. At its next pull the node takes one backup of `metadata.db`, however many attempts the resync needs. It writes its report of discarded edits before it discards anything, then takes the new primary's metadata exactly.
  - **Status:** `vakr node status [--json]` shows the role, the primary, the newest pull, any conflict, and the newest resync.
- **Acceptance evidence from the node's own data** (MVP-ACC-01, MVP-ACC-02, MVP-ACC-10; E.35; [acceptance reports](docs/operations/acceptance.md)).
  - `vakr acceptance schedule` reports on-time poll starts, same-device overlap, and drift.
  - `vakr acceptance gaps` lists every period without data, with the recorded evidence that explains it.
  - `vakr acceptance coverage` checks graph coverage from 1 h to 400 d, with resets rather than spikes across reloads.
  - Each prints text or `--json`, per position, and ends in a `RESULT` line. `vakr field collect --profile vakr` brings all three back.
- **The parallel run with MRTG and SmokePing** (MVP-ACC-03, MVP-ACC-04, FIELD-002, FIELD-004, FIELD-005; E.34; [field data](docs/operations/field-data.md)).
  - `vakr acceptance export` writes this node's interface samples and ICMP cycles over a window (50 h by default). It is read-only and bounded.
  - The field kit gains `mrtg`, `smokeping`, and `acceptance` profiles. They collect MRTG's and SmokePing's targets and recent data without any credential, plus vakr's export. Run `vakr field collect --profile host,mrtg,smokeping,acceptance,vakr --pseudonymize` daily during the parallel run, never more than 48 hours apart. rrdtool is needed for RRD files.
  - New field kit options: `--mrtg-config`, `--smokeping-config`, `--compare-hours`, `--max-targets`, `--acceptance-targets`, `--acceptance-max-rows`, `--rrdtool`.
- **Interface status records** (E.35, MPOS-004).
  - Telemetry migration `0004_interface_status.sql` (additive). Stage 1 records an interface's admin and oper status when it changes, and once per interface after each collector start. They are status records, not samples: down interfaces still get no traffic records.
  - A link that goes down and comes back while its device answers is now explained as `interface_down` by `vakr acceptance gaps`.
  - The records replicate to the partner with their poll and expire with native data. They cost about 73 MB per node at a pessimistic rate.
- `inventory.toml` interface annotations accept an optional `uuid`, so an annotation keeps applying after its interface is renamed. Existing files need no change.
- Developers:
  - `make resilience-test` runs the MVP-ACC-06 resilience system tests (restart, reboot, telemetry store unavailable, power loss) against the package (E.36; [resilience tests](docs/development/resilience-tests.md)).
  - `make acceptance-report` turns the parallel-run field bundles in `inbox/` into the ACC-03 and ACC-04 report (`docs/development/parallel-run.md`, removed in Appendix E.51).
  - The two-position harness has a promote scenario, MPOS-T05 (`MPOS_FEATURES=promote`).

### Changed

- Interface lifecycle now follows each Stage 1 poll (blueprint E.6). An interface that goes down shows `inactive` in `vakr status`, the TUI, and the web within seconds, instead of at the next rediscovery. The interface table says "not up/up" only when a Stage 1 status record says so, and shows that status, such as "not up/up (up/down)". Stale, retired, and unsampled interfaces keep their usual wording. On a peer, lifecycle comes from the primary.

### Fixed

- After a crash or power cut, the `unclean_stop` telemetry-loss incident now estimates the loss from the busiest second among the newest spool records. Its time range now runs from the last durable record to the restart (SPOOL-T08, E.24). Before, after a quiet spell, it could undercount a lost burst of poll results and give a time range that did not contain them.
- `vakr replication status --json` no longer fails on a peer that has a pull record.
- Observation and metadata replication keep running when a state file under `/var/lib/vakr/replication` cannot be written, for example on a full disk. The failure is recorded as node health (MPOS-006). Before, the replication task stopped until the collector restarted.
- `sudo systemctl reload vakr-collector` on a peer now applies a copied `policies.toml` and interface keywords. Before, they took effect only after a restart.

### Notes for operators

- From 0.5.0, nothing is needed: the update timer installs this release, or run `sudo vakr self-update`. `sudo vakr self-update --rollback` returns to 0.5.0, which reads the new telemetry schema because the migration is additive.
- During the parallel run, run the field kit daily as described in [field data](docs/operations/field-data.md), and send the bundles as before.

## 0.5.0 - 2026-10-27

Maintenance release. vakr now ships on the newest release of every tool and dependency, checked again when the release is cut, and holds one back only after it fails vakr's tests (ADR-036). This release bundles CPython 3.15.2 and updates FastAPI, Starlette, and pyasn1, the SNMP codec. It changes no database schema and adds no options. Upgrades are supported from 0.4.0 on, because no earlier release is in operation (owner, 2026-10-27), so this release carries no manual-update marker and the update timer installs it.

### Changed

- Developers: vakr now ships on the newest release of every tool and dependency, however recently it was published. An update is held back only when it fails vakr's tests, as a recorded exception that is retested when the dependency publishes again (ADR-036, TOOLS-002, TOOLS-004; [keeping tools and dependencies current](docs/development/updates.md)).
  - `tools/release` runs `check-updates --gate` in its preflight, when the release starts. It stops for any available update, any item it could not check, and any stale exception (TOOLS-005).
  - `make updates` shows a held item as `held` and an item vakr does not pin as `reference`. It also checks the uv, Go, and nfpm pins of the package builder image, and compares `@types/node` with the newest release on the Node 24 line.
  - Holds are recorded in `tools/check-updates/update-exceptions.toml` and listed under "Held dependencies" in each release's notes. They replace "Deferred updates".
  - Nothing waits for a release to age. Dependabot's default 3-day cooldown is off for every ecosystem, `web/.npmrc` sets `min-release-age=0`, and the lockfile check overrides any local uv `exclude-newer`.
- Toolchain and dependencies (TOOLS-001, TOOLS-002), every update `make updates` listed on 2026-10-27:
  - The package bundles CPython 3.15.2 (3.15.1 before), through uv 0.13.6 in the builder image (0.13.5 before).
  - Runtime: FastAPI 0.162.0 (0.159.1), Starlette 1.10.0 (1.9.0), pyasn1 0.6.5 (0.6.4) and platformdirs 4.13.6 (4.13.5), both published the day of this release, and certifi 2026.10.23. FastAPI's two breaking changes, in 0.160.0 and 0.162.0, concern parameter models and form fields, which vakr does not use.
  - Web UI: Svelte 5.57.3 and TanStack Svelte Query 6.3.6.
  - Developers: ruff 0.17.3, ty 0.0.92, coverage 7.17.0, hypothesis 6.170.12, eslint-plugin-jsdoc 65.4.2, svelte-eslint-parser 1.10.0, typescript-eslint 8.72.1, and `astral-sh/setup-uv` 10.3.2 in CI.

- Upgrades are supported from 0.4.0 on (`OLDEST_UPGRADE_SOURCE`, Appendix E.14 decision 5). Every supported release reads newer additive telemetry schemas, so a release that adds only additive telemetry migrations no longer needs the manual-update marker; one with a breaking migration still does.

### Fixed

- `vakr setup`'s closing checklist no longer says the web UI arrives in a later release. It now ends with starting `vakr-api` behind the HTTPS reverse proxy and signing in, then giving read-only people and monitoring agents the `vakr-view` group, as the [install guide](docs/operations/install.md#first-run) does.

### Held dependencies (TOOLS-004)

- **TypeScript 7.0.2** (staying on 6.0.3): typescript-eslint refuses TypeScript 7.0 (8.72.0 and 8.72.1 both), and SvelteKit 3.1.0 crashes loading `tsconfig.json`. Lint, svelte-check, the unit tests, the API-types check, and the build all fail; all pass on 6.0.3. Tested 2026-10-27; revisited with the next TypeScript release.

### Notes for operators

- **A new installation** needs nothing beyond the [install guide](docs/operations/install.md).
- **From 0.4.0** nothing is needed: the update timer installs 0.5.0, or run `sudo vakr self-update`. `sudo vakr self-update --rollback` returns to 0.4.0, which reads the same schemas.
- **Releases before 0.4.0 are no longer upgrade sources**, because none is in operation. A 0.3.x node's timer would still stop at 0.4.0's marker, but a 0.2.x node's timer would install 0.5.0 straight over two telemetry migrations. Reinstall such a node from the install guide instead.

## 0.4.0 - 2026-10-22

Milestone M5, two positions: node roles, `vkr_` replication tokens, metadata pull to a read-only peer, and observation replication in both directions. Each position keeps working through a partition and backfills afterwards; the composite status reads "Reachable from <position> only". Also read-compatible telemetry versioning, and a security fix: self-update's archives, record, and lock now live where only root may write. **This release is marked `manual-update-required`** for nodes updating from 0.3.x (telemetry schema 3); a new installation is unaffected.

### Security

- Self-update keeps its pre-update archives and its `update-state.json` in `/var/lib/vakr-update`, which only root may write (UPD-005, Appendix E.14 decision 6). Rollback runs as root and restores the newest archive into `/etc/vakr` and the metadata database. Before, the archives lived in `/var/lib/vakr/backups`, which the `vakr` service account owns, so a compromised service could have planted one for root to restore. The update lock moved there too, from `/run/vakr`, and is opened without following links. Rollback now restores only a regular archive that root owns, with one link, that nobody else may write. Self-update refuses its directories if anyone else owns or may write them. The first `sudo vakr self-update` of this release moves an older release's root-owned archives and record across (`update.storage.adopted`). `apt purge` removes `/var/lib/vakr-update`, whose archives copy the configuration and its secrets.

### Added

- Two positions, part A (MPOS-001 to MPOS-003, MPOS-006; ADR-024, [two positions](docs/operations/two-positions.md)): `[node] role = "peer"` makes a node copy its primary's metadata (inventory, interface identity and annotations, sites, tags, groups, policies, accounts, dashboards, identity reviews) every 60 s. The copy is row for row, UUIDs and versions kept, and is applied only when it matches the primary's digest. A peer refuses local metadata changes, naming the primary (409 `peer_read_only`, and the CLI likewise), keeps polling with its last-known copy while the primary is away, and reports a failing pull as node health only.
- Replication tokens (`vkr_`): `sudo vakr replication token create|list|revoke` issues the token a partner node installs in `/etc/vakr/secrets/replication.token`. It grants only `/api/v1/replication/*` (`GET /api/v1/replication/metadata/state` and `/metadata`); `vakr replication status` shows a node's role and its newest pull.
- `vakr setup --role --position --primary-url` writes the `[node]` table, asking at a first-install terminal; on a peer it creates no admin. `GET /api/v1/version` and the web and TUI headers show the node's position and role.
- A `replication` check in `vakr check health` and `vakr doctor` (warning after 5 min, critical after 30 min without a successful pull, E.13), and the metrics `vakr_replication_metadata_age_seconds` and `vakr_replication_metadata_pulls_total`.
- Metadata schema 6 adds the `replication_token` table. The package runs `vakr db migrate`, which takes a backup first.
- Two positions, part B: observation replication (MPOS-004 to MPOS-008; [two positions](docs/operations/two-positions.md#observation-replication)). Each node pulls the other position's observations every 30 s from `GET /api/v1/replication/observations` with its replication token, oldest first and idempotently, so every device view shows both positions' verdicts side by side and the composite ("Reachable from east only"). After a partition the backlog drains without starving local ingestion. A primary pulls from the new option `node.peer_url`; a peer from `node.primary_url`.
- The `replication` check, the self-metrics (`vakr_replication_observation_lag_seconds`, `vakr_replication_backlog`, `vakr_replication_observations_total`, `vakr_replication_gaps_total`), the collector health page, and the TUI header show each partner's lag, backlog, last exchange, and gaps (27.5 item 7). Warning at 5 min, critical at 30 min (E.13). A replication failure is node health, never a device state.
- Telemetry schema 3 (`0003_replication.sql`) adds the replication log and cursors: two new tables, about 40 bytes per locally ingested observation, purged with native retention.
- Read-compatible telemetry versioning (Appendix E.14; [writing migrations](docs/development/migrations.md)). Telemetry migrations from 0003 on declare `compat: additive` or `compat: breaking`, and each telemetry database records a reader floor in a new `schema_compat` table.
  - This release and later ones keep running on a newer telemetry schema whose later changes were all additive. A self-update rollback, which never restores `telemetry.db`, therefore no longer strands them.
  - `vakr db status` then reports "schema M (readable by schema F and later)" and exits 0, and `vakr db migrate` does nothing.
  - A newer schema with a breaking change is still refused, naming the migration.
  - Older releases refuse every newer telemetry schema, so releases that add telemetry migrations still carry `manual-update-required`.

### Changed

- Developers: `make mpos-test` runs the two-position system tests, MPOS-T01 to MPOS-T04 ([two-position tests](docs/development/two-position-tests.md)). It starts two systemd nodes, `east` and `west`, and a simulated fleet in privileged containers, and applies nftables partitions and netem delays. `MPOS_QUICK=1` takes about 7 minutes with a prebuilt package; the full run holds a 30-minute partition. The checks that need node roles or observation replication (M5 parts A and B) print SKIP until `MPOS_FEATURES` names them. A manual GitHub workflow, **Two positions**, runs quick mode. Not part of `make check`.
- Developers: `make github-update-test` reads the update timer's log from a whole-journal cursor, because the unit has none before its first run. For a `manual-update-required` release, it accepts either answer from the rolled-back release: it may refuse the new telemetry schema, or, when FROM already has that migration, accept it. Verified against the published releases, 0.2.1 → 0.3.1 and 0.3.0 → 0.3.1.
- Toolchain and dependencies (TOOLS-001): the package bundles CPython 3.15.1 (from `.python-version`'s 3.15 line; 3.15.0 before), the builder image has uv 0.13.5, `pycparser` is 3.12, and the developer dependency `eslint-plugin-jsdoc` is 65.4.1.

### Deferred updates (TOOLS-001)

- **Node.js 26 and `@types/node` 26:** Node 26 is a Current release, not LTS. The web build stays on 24 LTS (E.31 decision 9), and Dependabot ignores `@types/node` majors.
- **TypeScript 7:** SvelteKit 3.1, svelte-check, and typescript-eslint support only 6.x (E.31 decision 9).

### Notes for operators

- **A new installation** needs nothing beyond the [install guide](docs/operations/install.md). A single node needs no `[node]` settings. For two positions, see [two positions](docs/operations/two-positions.md).

- **This release is marked `manual-update-required`.** It migrates the telemetry schema to 3 (`0003_replication.sql`), and self-update never copies `telemetry.db`, so an automatic rollback could not restore it. The update timer skips this release; install it with `sudo vakr self-update`. The migration adds two empty tables in milliseconds.
- To go back to 0.3.x after updating, stop `vakr-collector` and `vakr-api`, then drop the two tables and the journal row of version 3, as [the database guide](docs/operations/database.md#going-back-before-telemetry-schema-3) shows, before installing the older release. Observations a partner replicated stay, as ordinary rows of its collector.
- **After updating, self-update keeps its files in `/var/lib/vakr-update`.** The first `sudo vakr self-update` of this release moves an older release's pre-update archives and update record from `/var/lib/vakr` and logs `update.storage.adopted`. A file there that root doesn't own, or that others may change, is left behind and never restored.

## 0.3.1 - 2026-10-22

Fixes the update from 0.2.x. `vakr self-update` to 0.3.0 failed, and rolled itself back to 0.2.x, on a node where an earlier self-update had created `/var/lib/vakr/backups`. Install 0.3.1 instead of 0.3.0.

**This release is marked `manual-update-required`**, as 0.3.0 is: it carries 0.3.0's telemetry migration. The update timer skips it, so install it with `sudo vakr self-update`.

### Fixed

- The package now gives `/var/lib/vakr/backups` to `vakr` (mode 0700) before it migrates the databases (PKG-003). A 0.2.x self-update had created the directory as root, so the migration, which runs as `vakr`, could not write its pre-migration backup. dpkg then failed, and self-update rolled back to 0.2.x, as designed. Installing the 0.3.0 package with `apt` on a node that had never self-updated was not affected.
- Developers: `make github-update-test` understands a release marked `manual-update-required`. After the rollback it expects the older release to refuse the new telemetry schema, and it expects the timer to skip the release; it then updates as an operator would.

### Notes for operators updating from 0.2.x or 0.3.0

- Everything in the 0.3.0 notes below applies: the migrations, enabling `vakr-api`, the first admin, and `vakr-view`.
- If your self-update to 0.3.0 failed: 0.2.x is running and its data is as it was. Run `sudo vakr self-update`; the failed version recorded is 0.3.0, so nothing holds back 0.3.1.
- On 0.3.0, the timer also skips 0.3.1 because of the marker. 0.3.1 changes no schema or option, so `sudo vakr self-update` is all it takes.

## 0.3.0 - 2026-10-21

Milestone M4, viewing: the web UI and JSON API v1 (`vakr-api`, shipped disabled), local accounts, `vakr status` and `vakr tui` over the API socket, kiosk displays with dashboard rotation, custom dashboards, manual rediscovery, rollups and retention, the ranking projection, and self-metrics. **This release is marked `manual-update-required`**: the update timer skips it, so install it with `sudo vakr self-update` (see the notes at the end).

### Added

- Custom dashboards (UI-004, DASH-006, DASH-007, Appendix E.31 #17; [dashboards](docs/operations/dashboards.md)). Admins build them under **Dashboards** → **New dashboard**, or pin an interface from its page with **Pin to dashboard**; everyone signed in views them, and kiosk displays show them at `/kiosk/dashboard/<uuid>` or as `dashboard:<uuid>` in a rotation.
  - Widgets: pinned interfaces across devices (up to 50, in your order, with optional graph cards), interfaces or devices selected by site, tag, group, provider, WAN, or interest, and top utilization or errors within a selection.
  - A dashboard refresh is one bounded request (`GET /api/v1/dashboards/{uuid}/view`); every bound is in E.31.
  - A pinned interface that is retired or gone keeps its place with a note. Saving over someone else's change is refused (409) with an offer to reload. Creates, changes, and deletes are audited.
  - API: `GET`/`POST /api/v1/dashboards`, `GET`/`PATCH`/`DELETE /api/v1/dashboards/{uuid}`, and `/view`.
  - Metadata schema 5 adds the `dashboard` table (`0005_dashboards`; the package runs `vakr db migrate`, which takes a backup first). Not yet: dashboards from `/etc/vakr/dashboards.toml`, public publication, and a `vakr dashboard` command.
- Manual rediscovery (DISC-003, DISC-010, API-011, Appendix E.32): **Rediscover now** on a device's page (admins), `POST /api/v1/devices/{uuid}/rediscovery`, and `sudo vakr inventory rediscover DEVICE [--wait]` queue an operation and answer at once; `vakr-collector` picks it up within about 5 seconds, runs the same discovery as a scheduled one, and records the counts (interfaces, new, renumbered, missing, identity reviews opened) or the reason. `GET /api/v1/operations[/{uuid}]` and `vakr inventory operations` follow them, the overview's rediscovery events list them, and every request is audited. One active operation per device, 1,000 in all; unclaimed requests expire after 1 hour; finished ones are kept 30 days.
- Metadata schema 4 adds the `operation` table. The package runs `vakr db migrate`, which takes a backup first.
- The web UI (ADR-035, UI-001 to UI-017): a static SvelteKit app that `vakr-api` serves at every path outside `/api/`, same origin as the API, so the reverse proxy needs nothing new. It has sign-in and sign-out, global navigation and search, the overview (device state, health, high-priority interfaces, WAN circuits, top utilization and errors, events, quick filters), the device list in Attention, Active, Offline/Retired order with filters and browsing by site, tag, group, provider, collector, freshness, and admin state, device and interface pages, graphs (traffic, packets, errors, utilization, the interface state timeline, and SmokePing-style latency with every probe, the median, and loss) with range presets from 1 hour to 400 days or a custom range, rankings, high-priority and WAN pages, collector health, and identity reviews with the admin's decision. Missing data is a gap, never zero; every graph names its resolution and time zone and has a table of exact values and CSV/JSON downloads. Every page tells loading, empty, stale, partial, permission-denied, and backend-unavailable apart, and status always has an icon and words beside its colour. See [the web UI guide](docs/operations/web-ui.md).
- The package installs the web UI in `/opt/vakr/share/web/` and the bundled front-end packages' licence and notice files in `/opt/vakr/share/doc/web-licenses/` (all MIT, Apache-2.0, BSD-3-Clause, or 0BSD; listed in the copyright file).
- Pages carry a Content-Security-Policy without `unsafe-inline` or `unsafe-eval`: SvelteKit's bootstrap script is allowed by its SHA-256 hash, read from the build's manifest. Content-hashed files are cached for a year; pages revalidate. Without the web files, `vakr-api` logs `api.web_unavailable` once and serves the API alone.
- `GET /api/v1/devices` filters by evidence freshness (`freshness=fresh|stale|never`, repeatable) and by collector (`collector=<uuid>`), as the device list of blueprint 12.3 requires; `GET /api/v1/devices/{uuid}/interfaces` takes `interest=primary|secondary` (UI-017). `docs/api/openapi.json` is regenerated.
- Developers: `web/` (Node 24 LTS, npm, exact pins, `npm ci --ignore-scripts`). `make check` now also runs ESLint (300-line files, 50-line functions, TSDoc, no raw HTML, no inline styles), svelte-check, Prettier, Vitest, a drift check of the TypeScript types generated from the OpenAPI document, the production build with its size budget, and a licence allowlist. `make web-e2e` runs the Playwright suite (WEB-T01 to WEB-T11, with axe for accessibility) against a real `vakr api serve` on seeded databases, and `make web-audit` runs `npm audit`. CI runs all of them. See [developing the web UI](docs/development/web.md).
- `tools/check-updates` reports newer npm packages of `web/` and newer Node LTS releases; the release preflight checks that Node and npm are installed and that Node is the release `web/.node-version` pins.
- The hourly 15-minute rollup job (RET-004 to RET-009): the collector now rolls up every complete quarter-hour before retention runs, so native data finally expires after 30 days (ROLL-T04). A 0.2.x backlog drains in bounded passes of at most 7 days and 2 minutes each. A new `rollups` check in `vakr check health` and `vakr doctor` warns when rollups fall behind. The rollups themselves need no schema change. See [rollups](docs/operations/rollups.md).
- Local accounts for the web UI and API (SEC-005, SEC-006): `sudo vakr setup` creates the first admin, and `sudo vakr user list|add|passwd|disable|enable|role|revoke-sessions` manages accounts. Passwords are asked for twice at a hidden prompt and never accepted as arguments. Every change is audited with the invoking operator. See [the users guide](docs/operations/users.md).
- The authentication layer below HTTP (`vakr.auth`): Argon2id hashing with transparent rehash on login (SEC-009); opaque server-side sessions with idle and absolute expiry, rotation, and revocation (SEC-010); kiosk tokens for wall displays; CSRF tokens bound to sessions (SEC-011); per-account-and-address login throttling (SEC-012); and the Unix-socket peer-credential roles from Appendix E.12. The `vakr-api` service will use it.
- New `[auth]` options: `session_idle_timeout` (30 min), `session_lifetime` (12 h), `kiosk_token_lifetime` (30 d), `login_throttle_after` (5), `login_throttle_max_delay` (30 s), `login_failure_reset` (15 min), and `password_min_length` (15). Their defaults apply without any edit.
- Metadata schema 3 adds accounts, sessions, kiosk tokens, and failed-login counts. The package runs `vakr db migrate`, which takes a backup first.
- New runtime dependency `argon2-cffi` (MIT).
- The `vakr-api` service (`vakr api serve`, `vakr-api.service`, shipped disabled): JSON API v1 on loopback HTTP (`127.0.0.1:8080`) for a TLS reverse proxy, and on the local socket `/run/vakr/api.sock`, where root and `vakr-admin` members are admins, `vakr` members operators, and everyone else is refused (E.12). It serves the device list, device and interface detail, traffic, packet, error, utilization, status, and reachability history with disclosed resolution and one series per position, the overview, rankings, high-priority and WAN views, search, sites, tags, groups, collector health, identity history and reviews, bounded CSV/JSON exports, and the admin's identity-review decision (API-001 to API-008, API-012). See [the API guide](docs/operations/api.md).
- Sign-in over HTTP (SEC-010 to SEC-013): `POST /api/v1/auth/login` sets an `HttpOnly`, `SameSite=Lax` session cookie, `Secure` and `__Host-` prefixed over HTTPS; sign-in over plain HTTP is refused except from loopback. Every cookie-authenticated change needs the session's `X-CSRF-Token`; cross-site browser requests are refused; CORS is off. Failed sign-ins are delayed and throttled with `Retry-After`. Forwarded headers count only from `api.trusted_proxies`. [Web access](docs/operations/web-access.md) has a complete nginx configuration.
- Every API answer has a stable error envelope (`code`, `message`, `request_id`, `fields`), the security headers of blueprint 15.4, and `Cache-Control: no-store`; request bodies are limited to 64 KiB.
- The OpenAPI document of API v1 is checked in as [`docs/api/openapi.json`](docs/api/openapi.json); `vakr api openapi` prints it and `make openapi` regenerates it (API-008).
- A new `api` check in `vakr check health` and `vakr doctor` asks the running API over its socket. It is OK while the service is not installed or not running.
- New `[api]` options: `listen_address` (`127.0.0.1`), `port` (8080), `socket_path` (`/run/vakr/api.sock`), `trusted_proxies` (none), and `max_body_bytes` (65536). Their defaults apply without any edit.
- The ranking projection (E.28 decision 1, DASH-003, DASH-004): the collector keeps exact per-quarter-hour and per-hour ranking partials for the last 25 hours, so 6-hour and 24-hour top-utilization and top-error rankings answer within the 2 s of blueprint 12.9 with the same values as before. At the MVP workload the 24-hour ranking's p95 fell from 4.7 s to 0.84 s and the 6-hour one's from 1.2 s to 0.33 s. The projection is rebuilt from native data at every collector start and updated every 15 minutes; it takes about 220 MiB. Telemetry schema 2 adds its two tables. See [ranking projection](docs/operations/rollups.md#ranking-projection).
- A new `rankings` check in `vakr check health` and `vakr doctor` warns when more than an hour of recent data is not projected (rankings then stay exact but slower). It is never CRITICAL.
- `GET /api/v1/device-lookup?key=` (operator) answers the device screen for an exact display name, else a device UUID, exactly as `vakr status DEVICE` looks devices up (E.30 #15). `docs/api/openapi.json` and the web UI's generated types are regenerated.
- `vakr status --local` and `vakr tui --local` read the local databases directly, as before, even while `vakr-api` runs.
- Kiosk displays (UI-013, [kiosk displays](docs/operations/kiosk.md)): `/kiosk/overview`, `/kiosk/high-priority`, `/kiosk/wan`, and `/kiosk/rankings` show the built-in dashboards on a wall screen without navigation, in larger type, with names as plain text and a "Data as of … · refreshes every N s" line. `?refresh=` (15 s to 1 h) and `?window=` adjust them. Refreshes update rows in place; a failed refresh keeps the rows marked stale; an expired or revoked token fills the screen with what to do; a mistyped address is a full-screen error.
- Dashboard rotation for kiosk displays (owner decision 2026-10-21): `/kiosk/rotate?pages=overview,wan,rankings&every=60` shows 2 to 8 dashboards in turn, 15 s to 1 h each. Only the dashboard on screen reads data; the next one reads ahead 5 s before the switch, so it appears complete. The header shows "2 of 3 · next: WAN circuits in 40 s"; rotation pauses while the tab is hidden or with **Pause rotation**.
- `vakr kiosk create LABEL [--lifetime DURATION]`, `vakr kiosk list [--json]`, and `vakr kiosk revoke ID|LABEL` manage kiosk tokens; `create` prints the token once. The Admin page does the same in the browser, with a copy button.
- `POST /api/v1/auth/kiosk` exchanges a kiosk token once for an `HttpOnly`, `SameSite=Strict` kiosk cookie (`__Host-vakr_kiosk` over HTTPS), and `POST /api/v1/auth/kiosk/forget` clears it; a display is set up by pasting its token at `/kiosk/setup`. `GET`, `POST`, and `DELETE /api/v1/kiosk-tokens` (admin) list, create, and revoke tokens. A session cookie in the same browser wins over the kiosk cookie. Setups are audited as `kiosk.setup` (E.30 #17).
- A new `vakr-view` group (Appendix E.12, E.30 #16), created by the package: its members get read-only operator access on the local API socket, so they can use `vakr status`, `vakr tui`, and the API there, and nothing else. Unlike the service group `vakr`, it cannot read the SNMP credentials file or `metadata.db`. Give it to people and monitoring agents (such as NRPE's `nagios`) that only look. The socket's refusal message now points to `vakr-view`, and an account that cannot read the databases is told so, instead of "no data yet", when `vakr-api` is not running or `--local` is given.
- New runtime dependencies `fastapi` (MIT) and `uvicorn` (BSD-3-Clause), with `starlette`, `pydantic`, `pydantic-core`, `h11`, `anyio`, `idna`, `click`, `annotated-types`, `typing-inspection`, `annotated-doc`, and `opentelemetry-api`; licenses are listed in the package's copyright file.
- Self-metrics (OBS-001, OBS-004, OBS-005, OBS-007; Appendix E.33): `GET /api/v1/metrics` answers vakr's own figures in Prometheus text format: poll latency percentiles, step outcomes and durations, ICMP probes, queues, spool fill and replay lag, ingestion, telemetry upkeep, CPU, memory, event-loop lag, API requests and durations by route group, connections, inventory counts, database sizes and schema versions, and rollup and ranking-projection lag. It needs the operator role: scrape it over the local socket as a `vakr-view` member, or through the HTTPS proxy with a kiosk token as the bearer credential ([self-metrics](docs/operations/metrics.md)). A figure that cannot be measured is absent, never 0, and `vakr_collector_metrics_up` / `vakr_state_metrics_up` say why. No label names a device, interface, user, address, or path.
- The collector writes its metrics snapshot to `/run/vakr/collector-metrics.json` every 15 s (mode 0640) and removes it at a clean stop; `vakr-collector.service` may now write `/run/vakr`.

### Changed

- `vakr status` and `vakr tui` now read through the running `vakr-api` over its local socket (blueprint 13.1, TUI-007, Appendix E.29 #10), with the same answers, text, JSON, and exit codes as before. Root and members of `vakr-admin` or `vakr` can run them without `sudo`; another account is told how to join `vakr`. When there is no socket (the API is shipped disabled), they read the databases directly, as before. A socket that exists but does not answer makes both exit with status 3, naming the socket and what to check, rather than quietly reading the databases. The output says where the data came from: a new `data:` line in `vakr status`, a new `"source"` field (`"api"` or `"local"`) in `--json` (schema `vakr.status/1` is unchanged, since nothing was removed or renamed), and the TUI header, which also shows how long the last read took. Over the socket a connect may take 2 s, a request 30 s, and an answer 16 MiB, with no retries (E.29). See [where the data comes from](docs/operations/status-and-tui.md#where-the-data-comes-from).
- A TUI screen has at most one read in flight: refreshes asked for while one runs (one per key typed into the search) are dropped in favour of the newest, instead of each holding a worker thread.
- `vakr tui --api-url` and the new `--profile` are refused with the reason: a TUI on another host needs API credentials for a person, which do not exist yet.
- `vakr status` on an unusable telemetry database now says "telemetry database unusable: …", as `vakr-api` does.
- Every API answer under `/api/` still carries `Cache-Control: no-store`; the web UI's files outside `/api/` get their own cache headers (ADR-035).
- `/run/vakr` is now mode 0751 (was 0750), so members of `vakr-admin` who are not in `vakr` can reach the API socket; `vakr-api` decides each connection's role itself. The package's tmpfiles entry applies it at installation and every boot.
- The install and field-data guides find the newest release themselves instead of asking for a version. GitHub's "latest release" links skip pre-releases, so the guides read the same release list that self-update uses.
- Ranking packet sums, behind errors per million packets, are now summed exactly (`math.fsum`), so the result never depends on the order or split in which samples are read (E.28). No measured count changed.
- Until the collector has built the ranking projection after a start (about 25 s at the MVP workload), a 24-hour ranking reads every native sample and takes about 6 s, against 4.7 s in 0.2.x, because the exact packet sum reads each sample.
- Self-update's timer also skips a release when an older release it would jump over carries `manual-update-required`, because installing the newer one applies the marked release's changes too (UPD-005). Run `sudo vakr self-update` by hand once, and the timer takes over again. This protects nodes from 0.3.0 on; 0.2.x checks only the newest release's notes.
- Toolchain and dependencies (TOOLS-001): uv 0.13.4 (package builder image), Node.js 24.22.1 (`web/.node-version`, the builder image, and the release host), `fastapi` 0.159.1, `httpx2` and `httpcore2` 2.16.0 (tests), `ty` 0.0.90, and the `astral-sh/setup-uv` action v10.3.1.
- Developers: the release preflight disregards check runs named in `tools/release/release.toml`'s new `ci_ignore_checks`, set to Dependabot's update jobs, which run on any commit that changes `.github/dependabot.yml` and test nothing being released.

### Deferred updates (TOOLS-001)

- **Python 3.15.1:** uv 0.13.4 offers no python-build-standalone download for it yet, so the package still bundles CPython 3.15.0. It follows at the next release.
- **uv 0.13.5:** listed on GitHub, but no Linux build was published at release time.
- **Node.js 26:** a Current release, not LTS. The web build stays on the 24 LTS line (E.31 decision 9).
- **`@types/node` 26:** it describes Node 26 APIs, and the build runs Node 24. Dependabot now ignores its major versions; its pull request #1 can be closed.
- **TypeScript 7:** SvelteKit 3.1 (peer `^6.0.0`), svelte-check, and typescript-eslint support only 6.x (E.31 decision 9).

### Notes for operators updating from 0.2.x

- **This release is marked `manual-update-required`.** It migrates the telemetry schema (schema 2, `0002_ranking_projection.sql`: the ranking projection), and self-update never copies `telemetry.db`, so an automatic rollback could not restore it. The update timer skips this release; install it with `sudo vakr self-update`. The package's `vakr db migrate` applies schema 2 in milliseconds; the collector then builds the projection within its first minute.
- To go back to 0.2.x after updating, stop `vakr-collector` and `vakr-api` and remove schema 2 before installing the older release, as [the rollups guide](docs/operations/rollups.md#going-back-to-a-release-without-the-projection) shows. The projection holds only derived data, so nothing is lost.
- The package migrates the metadata database from schema 2 to schema 5 (accounts and sessions, operations, dashboards) after taking a backup, and the telemetry database to schema 2. Nothing needs to be re-entered: every new `[auth]` and `[api]` option has a default. `vakr config new-options --since 0.2.1 --describe` lists them.
- The web UI and API need `vakr-api`, which the package installs but does not enable: `sudo systemctl enable --now vakr-api.service vakr.target`. Put the HTTPS reverse proxy of [web access](docs/operations/web-access.md) in front of it, then create the first admin with `sudo vakr setup`.
- `vakr status` and `vakr tui` use `vakr-api` when it runs, and read the databases directly when it does not. Give people and monitoring agents (such as NRPE's `nagios`) that only look the new `vakr-view` group rather than `vakr`, which can also read the SNMP credentials: `sudo usermod -aG vakr-view NAME`.

## 0.2.1 - 2026-10-20

Fixes from the first production walk-through (0.2.0 installed from GitHub, a device polled, and a field bundle collected and decrypted). No configuration options or database schemas change.

### Changed

- `vakr config new-options` lists new options by section, names only, so the summary self-update prints after an update stays short (43 options in about a dozen lines). `--describe` shows each option's type, reload behaviour, and description, as before.

### Fixed

- The field kit's GitHub reachability test got HTTP 404 from the release API, because it asked for `/releases/latest`, which ignores pre-releases. It now lists releases the way self-update does.

### Added

- The package recommends `iputils-ping`, which the field kit's `paths` profile needs. Minimal images lack it.
- `make github-update-test` (developers): after a release is published, installs the previous release from GitHub in a systemd container, self-updates to the new one, rolls back, and updates again through the timer unit, checking every step.

### Notes for operators updating from 0.2.0

- `sudo vakr self-update`, or the update timer, installs it. Nothing needs editing: there are no new options and no migrations.
- The update also installs `iputils-ping` if it is missing, unless apt is configured not to install recommended packages. In that case, run `sudo apt install iputils-ping` before collecting a field bundle.
- Field bundles collected with this release report HTTP 200 for the GitHub release API, where 0.2.0's field kit reported 404.

## 0.2.0 - 2026-10-20

First release that monitors devices (milestones M2 and M3): SNMPv2c and ICMP collection for Cisco IOS XE, a durable spool, Compact SQLite storage, file-managed inventory with conservative interface identity, and current state in `vakr status` and `vakr tui`. Graphs, the web UI, and rollups arrive in M4.

### Added

- Compact SQLite telemetry storage (`telemetry.db`, ADR-021 layout C+H): day-partitioned native tables with a staging table, monthly rollup tables, exact 30/400-day retention by horizon with whole-partition drops, and a `telemetry_db` health check. `vakr db status|migrate|backup` now cover both databases (`vakr db status telemetry` for one).
- The scheduler (`vakr.scheduler`): SHA-256 phase placement, a due-time plan, bounded workers, the poll state machine with ICMP gating, and an asyncio driver with graceful shutdown. A missed or overrun poll is recorded as not attempted or missed, never as a device outage (SCHED-001..013, SCHED-016..018). It is not yet wired to collection.
- New options: `polling.default_interval`, `polling.reachability_strategy`, and the `scheduler.*` group (collector name, phase and order modes, workers, queue capacity, lateness, start delay, poll deadline, shutdown grace). `vakr config validate` checks that `scheduler.late_after` does not exceed `scheduler.max_start_delay`.
- Compact SQLite telemetry layout decided by benchmark (ADR-021, Appendix E.21); measured sizing in blueprint 27.3.
- Durable observation spool and batched ingestion (`vakr.ingest`, STORE-004 to STORE-011): collectors hand observations to an fsynced, append-only spool under `/var/lib/vakr/spool/<collector UUID>/`, and ingestion writes them to the telemetry database in idempotent batches. Losses are recorded as telemetry-loss incidents (STORE-007). See [the spool guide](docs/operations/spool.md).
- `[spool]` options (`directory`, `max_size_mib`, `segment_size_mib`, `fsync_interval`, `fsync_records`, `queue_capacity`, `warning_pct`, `critical_pct`, `exhausted_pct`, `ingest_interval`, `ingest_max_rows`). Their defaults apply without any edit.
- A `spool` check in `vakr check health` and `vakr doctor`: fill level, backlog age, database write failures, recent loss incidents, and quarantined files.
- SNMPv2c collection with PySNMP's asyncio API (ADR-034): discovery of the system group, IF-MIB, and IP-MIB with per-table completeness; Stage 1 status polling by exact OID; Stage 2 counters for up/up interfaces with HC preference, 32-bit fallback, and learned capabilities; one request in flight per device, tooBig size halving, and counted retries (SNMP-001..019, DISC-004..009).
- `vakr snmp discover` and `vakr snmp poll TARGET --credential NAME`, which check one device and report in plain language. A community is never accepted on the command line.
- New `[snmp]` options: `port`, `timeout`, `retries`, `max_varbinds`, `max_repetitions`, `max_walk_rows`, `rediscovery_interval`, and `capability_reprobe_interval` (Appendix E.23). Their defaults apply without any edit.
- The headless collector, `vakr-collector.service` (`vakr collector run`): it polls the inventory with ICMP and SNMP on the scheduler, discovers devices without a poll plan and rediscovers every device daily, derives traffic, packet, and error rates from checkpointed baselines so a restart costs no rate interval, makes every result durable in the spool, writes it to the telemetry database, reports its own health at least once per poll interval, and pauses polling while the spool is full. It runs startup checks before polling, drains gracefully on stop, and reloads its configuration on `systemctl reload`. The package installs the unit disabled. `vakr collector once DEVICE` runs one diagnostic poll and explains it. New options `rates.max_gap_intervals` and `rates.plausibility_factor` (Appendix E.4, E.27); their defaults apply without any edit. See [the collector guide](docs/operations/collector.md).
- A synthetic 100-device IOS XE simulator served by snmpsim, and `tools/snmpsim/walk2rec.py`, which turns field-kit walks into snmpsim data.
- `vakr status [DEVICE] [--json]` and a read-only `vakr tui` (Textual) show current state from the local databases: devices with Attention first, each status as an icon and a label, the age and freshness of every value, and "—" with a reason wherever data is missing, never zero. Collector or storage trouble reads as Unknown, never Down. `vakr status` exits with Nagios codes (0 OK, 1 attention, 3 unknown). New option `tui.refresh_interval` (10 s). See [the status and TUI guide](docs/operations/status-and-tui.md) (TUI-001..008, Appendix E.29).
- File-managed inventory and interface identity: `vakr inventory validate|plan|apply|list` for `/etc/vakr/inventory.toml` (sites, devices, interface annotations; removed devices are disabled, never deleted), the audited `vakr interface claim`, conservative identity reconciliation on rediscovery with `vakr interface review list|map|new` for uncertain cases, and the collector-facing `InventoryService`. New options `inventory.file`, `security.allowed_target_cidrs`, and `security.denied_target_addresses` (cloud metadata services denied by default). Metadata schema 2 adds identity reviews: run `vakr db migrate` (it takes a backup first). See [the inventory guide](docs/operations/inventory.md).

### Behaviour to know about (owner decisions of 2026-10-20)

- A host that cannot send ICMP Echo is a hard stop: `vakr-collector` refuses to start (exit 78, not restarted) when `net.ipv4.ping_group_range` excludes the `vakr` group and no `CAP_NET_RAW` drop-in is installed, and stops the same way if permission is withdrawn while it runs. The `icmp` check in `vakr check health` is now CRITICAL; self-update counts it as a warning, because rolling a release back cannot fix a host setting. `vakr doctor` prints the exact fix.
- Utilization percentages are shown only for physical ports and port-channels. Tunnels, loopbacks, VLAN interfaces, and subinterfaces report nominal speeds (IOS XE: 100 kb/s on many tunnels), so their traffic is shown without a percentage unless `capacity_override_bps` is set.
- A poll cut short by shutdown is recorded as `cancelled`, with the evidence its finished steps produced, instead of partial or failed with a collector-degraded flag.
- Interface rollup values are stored at single precision (ADR-021 amendment 3), keeping the worst case at about 40 GB per node.
- Each device is polled as a whole at one interval: its `interval` in `inventory.toml`, or `polling.default_interval`. Settings inside collection rules in `policies.toml` (such as `polling_interval` on an interface rule) are shown by `vakr policy explain` but not applied yet; `vakr policy validate` warns about each one and names the device-level field to use.

### Notes for operators updating from 0.1.1

- `sudo vakr self-update` installs it. The update migrates the configuration (43 new options, all with packaged defaults; `vakr config new-options --since 0.1.1` lists them) and creates both databases (`metadata.db` at schema 2 and the new `telemetry.db`).
- Nothing is polled until you enable the collector. To start monitoring:
  1. Put the SNMPv2c community in `/etc/vakr/secrets/credentials.toml` (mode 0640, owner root:vakr) under a name such as `[credentials.network-v2c]`; `vakr credentials check` verifies it.
  2. List the devices in `/etc/vakr/inventory.toml` (see the inventory guide), then run `vakr inventory validate`, `vakr inventory plan`, and `sudo vakr inventory apply`.
  3. Run `vakr doctor`. The `icmp` line must be OK: a host whose `net.ipv4.ping_group_range` excludes the `vakr` group is a hard stop, and the line prints the one-line fix.
  4. `sudo systemctl enable --now vakr-collector.service vakr.target`, then watch `vakr status` or `vakr tui`. Interfaces appear after the first discovery, and rates after the second poll.
- `vakr snmp discover ADDRESS --credential NAME` and `vakr icmp probe ADDRESS` check one device before you enable the collector.

## 0.1.1 - 2026-10-20

Second pre-release, cut to prove the self-update path from `0.1.0` on production hosts.

### Added

- `update.health_settle_seconds` (default 30, new in this release): after an update installs, the post-update health check repeats for up to this many seconds while it reports CRITICAL, so services that are still restarting are not mistaken for a failed update and rolled back (UPD-006). Also available as `vakr check health --retry-for SECONDS`.
- `vakr self-update` now ends its summary with the configuration options added since the previously installed release (CFGM-004).
- The package now runs `vakr config upgrade` on every install and upgrade. That applies config migrations even for manual `apt install` upgrades, and records the installed release so later `vakr config new-options` runs have a baseline.

### Notes for operators updating from 0.1.0

- `0.1.0`'s updater does not yet print new options. After `sudo vakr self-update`, run `vakr config new-options --since 0.1.0` to see `update.health_settle_seconds`. Its default applies without any edit.
- The settle window protects updates made *from* `0.1.1` onward.

### Changed

- Building from source now rebuilds the installed package whenever `VERSION` changes (uv cache keys), so `vakr --version` always matches `VERSION`.

## 0.1.0 - 2026-10-20

First pre-release. It delivers the pipeline only: the package, signed self-update, configuration upgrade, and the field data kit. Production hosts can install it, update themselves, and send field data back, but vakr does not monitor any devices yet. Monitoring arrives in milestones M2–M4.

### Added

- Blueprint revision 1.1: MVP definition, delivery and lifecycle tooling, portable tools, and default values.
- Owner decisions of 2026-10-20 recorded in the blueprint: install under `/opt/vakr`, enterprise proxy and TLS-inspection CA support, a strict X.509 policy with an opt-in fallback, `openssl cms` field bundles, and interface classification from description keywords.
- `vakr` CLI with `--version`, `doctor` (and `--network`), and `check health`, a Nagios-format self-check for CheckMK/Nagios (OPS-001).
- Configuration catalog with packaged defaults, operator overrides, versioned config migrations, and the commands `vakr config show-effective`, `validate`, `upgrade`, `new-options`, `defaults`, and `template` (CFGM-001..007).
- `vakr self-update`: verified and signed GitHub-release updates with backup, rollback, an optional daily timer, offline install, and `hold_version` (UPD-001..008).
- Outbound HTTPS through proxies with an extra trusted-CA directory, and `vakr tls trust-ca` / `list` / `remove` for enterprise TLS-inspection CAs (EGRESS-001..006).
- `.deb` package for Ubuntu 26.04 that installs under `/opt/vakr` with a bundled Python 3.15, built reproducibly in a container (`make deb`, `make package-test`; PKG-001..005).
- `tools/release`: signed releases (SHA256SUMS plus an SSH signature), with a dry run.
- `tools/fieldkit`: one-command production data collection into one encrypted bundle (CMS AES-256-GCM), plus the developer-side `field_inbox.py` (FIELD-001..010).
- `tools/check-updates` (`make updates`), a dependency vulnerability audit (`make audit`), and Dependabot (TOOLS-001..003, QG-008).
- `tools/check-docstrings` (QG-003), `tools/check-loc` (QG-004), and `tools/check-version` (VER-003) quality gates; CI with a gitleaks secret scan.
- Documentation site: a GitHub link and a left-side page index on every page (DOCPUB-004).
- `tools/md2html`: portable Markdown-to-HTML converter with a link checker, plus a GitHub Pages workflow.
- Apache-2.0 license, `VERSION`, and `CLAUDE.md` agent instructions.
