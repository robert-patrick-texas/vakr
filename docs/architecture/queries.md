# History, ranking, and search query services (M4)

The API and the web UI read telemetry and inventory through four framework-free services in `vakr.query`. They use only the metadata and telemetry ports, so they work on every backend that passes the contract suites, and they return immutable view models that convert to JSON with `vakr.query.to_jsonable`. The API can return those views as they are. The services are synchronous; an async caller wraps each call in `asyncio.to_thread`. Create each service once per process and share it, because the inventory index and the ranking scans are cached inside the service.

Defaults and bounds are listed in blueprint [Appendix E.28](../../tool-blueprint.md#e28-history-rankings-and-search-queries-m4). The current-state service `StatusQueries` is described in [status and TUI](../operations/status-and-tui.md). `vakr status` and `vakr tui` get its views from `vakr-api` over the local socket, decoded with `from_jsonable` (the inverse of `to_jsonable`), or in-process when the API is not running; both satisfy `vakr.query.StatusSource` (Appendix E.29 #10).

| Service | Methods | Returns |
|---|---|---|
| `HistoryQueries(metadata, telemetry, settings=None, clock=None)` | `interface_graph(interface_id, kind=GraphKind.TRAFFIC, request=None)` | `GraphView`, or `None` for an unknown interface |
| | `device_latency(device_id, request=None)` | `LatencyView`, or `None` for an unknown device |
| | `interface_timeline(interface_id, request=None)` | `TimelineView`, or `None` |
| `RankingQueries(metadata, telemetry, settings=None, clock=None, index=None)` | `top_utilization(request=None)`, `top_errors(request=None)` | `RankingView[UtilizationRow]`, `RankingView[ErrorRow]` |
| `CatalogQueries(metadata, telemetry, settings=None, clock=None, index=None)` | `interface_list(request=None)`, `high_priority(limit=25, collector_id=None)`, `wan_circuits(scope=None, limit=500, collector_id=None)`, `search(text, per_kind=50)` | `InterfaceListView`, `SearchView` |
| `OverviewQueries(metadata, telemetry, settings=None, clock=None, *, index=None, incidents=None)` | `overview(window=RankingWindow.M15)`, `browse(scope, request=None)`, and everything `StatusQueries` has | `OverviewView`, `DeviceListView` |
| `vakr.query.export` | `export_view(view, ExportFormat.CSV or JSON)` | `ExportFile(filename, media_type, body, rows)` |

`metadata` is a `MetadataUnitOfWorkFactory`; `telemetry` opens a telemetry backend, or is `None` when no telemetry database exists yet. `settings` comes from `vakr.query.settings_from_config(config, hostname=socket.gethostname())`. Passing the hostname resolves an empty `scheduler.collector_name` to the local collector's name, as the collector does. `OverviewQueries.incidents` is a callable that returns recorded telemetry-loss incidents, for example `lambda: vakr.ingest.incidents.read_incidents(spool_dir)`. Without it, the telemetry-loss feed reports that it is not available.

Errors follow one pattern. A request that is out of bounds raises `ValidationError` with a `field`; the API maps it to its error envelope. When the metadata store is unreadable, the call raises `StorageError`. When the telemetry store is unreadable, the call does not raise. It returns a view with `available=False` and `reason="telemetry unavailable: ..."`, so storage trouble never reads as an idle link or a down device (invariant 2).

## Requests and bounds

`GraphRequest(range=TimeRange(...), source=SourceChoice.AUTO, collector_id=None, max_points=1200)`:

- `TimeRange(preset)` takes one of `1h`, `6h`, `24h` (the default), `7d`, `30d`, `90d`, or `400d`. The window ends at the request time, truncated to the second.
- `TimeRange(start=..., end=...)` is a custom range of 1 minute to 400 days. Both ends must carry a timezone and are converted to UTC. The range may end at most 5 minutes in the future. Anything else raises `ValidationError`; nothing is silently widened (API-006, SEC-019).
- `max_points` is 1 to 1,200 per series (E.19).
- `collector_id` asks for one position's series. Without it, traffic, packet, error, and utilization graphs use the local collector when it is known (27.5 #6), else every position. Where a person turned the local collector off for a device, they use the first one that reads it. Over the time of a change each of the two has its own part of the window (`query/graph_parts.py`, [Appendix E.87](../../tool-blueprint.md#e87-graphs-lists-and-sums-of-devices-that-one-collector-reads) #4). Latency graphs show every position, but for one that was Off for the device during the whole window.

`RankingRequest(window=RankingWindow.M15, limit=10, collector_id=None, scope=InterfaceScope())` accepts the windows `15m` (the DASH-003 default), `1h`, `6h`, and `24h`, and a limit of 1 to 100. The window ends on a UTC alignment step: 1 minute for the 15-minute and 1-hour windows, 5 minutes for the longer ones. Requests in the same step reuse one scan, and `computed_at` says when that scan ran.

`InterfaceListRequest(search="", scope=InterfaceScope(), sort=InterfaceSort.PRIORITY, offset=0, limit=100, collector_id=None)` pages through results by offset with `total` and `next_offset`. A page holds 1 to 500 rows, and search text is at most 256 characters (API-005).

`InterfaceScope` filters by `device_id`, `site_id` (the interface's site override, else its device's site), `region_id` (the region of that site, and every region around it), `tag_id` (the interface's operator or description tags, or its device's tags), `group_id` (the device's groups), `carrier` (case-insensitive exact name), `wan_only`, `interest` (the tier that counts; `PRIMARY` finds `HIGH` too), and `lifecycle`. Retired interfaces and interfaces of retired devices are hidden unless `include_retired` is set. `DeviceScope` filters `browse` by site, region, tag, group, carrier (devices with any interface of that carrier), or admin state (UI-009).

## Source choice (10.6)

| Range | `auto` reads | Bucket width at 1,200 points |
|---|---|---|
| 1h, 6h | One point per observation (native) with E.19 gap points | none |
| 24h | Native, downsampled with a min/max envelope | 120 s |
| 7d | Native, downsampled | 600 s |
| 30d | Native, downsampled; anything before the native horizon comes from rollups | 3,600 s |
| 90d | 15-minute rollups as far as they reach, re-bucketed, then native in the same steps | 7,200 s |
| 400d | The same | 43,200 s |

The rule behind the table: `auto` uses rollups for windows longer than 30 days. Otherwise it reads one point per observation when the window holds at most `max_points` polls at the effective interval, and native data downsampled on the ladder (60 s to 1 day, `vakr.domain.downsampling`) when it holds more, also when an older, shorter interval left more polls than the newest one says. `source=native` reads native data only, and anything before the native horizon shows as a gap because it has expired. `source=rollup` reads rollups for any window, at a width of at least 15 minutes, and refuses a store that keeps no rollups.

**The end of the rollups** (E.72). The newest rollups are up to about 90 minutes behind. From there on the window has native samples, in the same steps. `vakr.domain.bucketed` joins the two: a step that holds both weighs the samples of both, and has the lowest and the highest value of both. A quarter-hour whose rollup is late has its samples too. A rollup counts only when it lies whole in the window. Every series discloses its spans: `resolutions` holds the source and `bucket_seconds` for each part of the window, and `bucket_seconds` is `null` for one point per observation (STATE-005, UI-010).

The bucketing rules are shared by every backend through the new port method `HistoryQuery.downsampled_series(..., source=None)`. Each bucket point is the mean of its values, with `low`/`high` as the bucket minimum and maximum. When rollups are re-bucketed, a point is the valid-weighted mean, the minimum of the bucket minimums, and the maximum of the bucket maximums. The contract suite `tests/contract/contract_telemetry_history.py` holds the memory and SQLite adapters to identical answers.

## Gaps, quality, and markers

A missing value is `null`, never `0` (invariant 1).

- **Native gaps (E.19).** A native series has one point per stored observation. Where two consecutive points are more than 1.5 times the poll interval in force at that time apart ([Appendix E.82](../../tool-blueprint.md#e82-the-speed-of-combined-graphs-and-their-examples) decision 6), the service inserts a `null` point one interval after the earlier one, so a graph breaks its line instead of drawing across the outage (STORE-012). The newest interval is the one on the position's latest poll record, else the device's override, else `polling.default_interval`. Where that one sees a gap, the poll records of the window say which interval was in force then. The graphs of one answer read them once for each device (`shared_intervals`).
- **Bucket gaps.** Every bucket in a bucketed span is present, and a bucket with no valid value is `null` (ROLL-T05).
- **Flags.** Each point lists its quality flags by name, such as `baseline_uptime_reset`.
- **Markers.** Each series has `markers`: stretches with a `kind`, `start`, `end`, and operator `text`. The kinds are `restart` (agent restart reset the counters), `discontinuity` (counter discontinuity, width change, decrease, or unresolved identity), `baseline` (first sample, missing prior, baseline gap, or non-advancing time), `partial` (partial SNMP reply or missing fields), `collector` (collector degraded or poll not attempted), `over_capacity` (a rate above 110% of what the port can carry, kept), and `gap` (no data, including empty stretches at the start or end of the window). Consecutive markers of one kind are merged.

## Several subjects on one grid

`SetHistory` (`history.sets`) reads the traffic of up to 12 interfaces, the pings of up to 24 devices, and the volume of up to 12 interfaces (E.52, E.60). Each subject is read as its own graph is. On a shared grid, `history_grid.grid_request` first fixes the window and the step for all of them:

- The step is the narrowest one of the ladder that keeps the window within the point cap (300 at most), but never finer than 2 minutes. It is at least 15 minutes when a part of the window comes from rollups.
- The window starts on a multiple of the step. `grid` in the answer gives `start`, `end` and `step_seconds`. Two requests with the same window and cap have the same grid.
- A step without a value is a gap only when a poll is missing. A device that is polled every 5 minutes has no poll in most steps of 2 minutes, and `without_false_gaps` leaves those steps out.

**Volume.** `VolumeSide` gives `octets`, `measured_minutes` and `unmeasured_minutes` of one direction. The octets are the differences of the stored counters (`logic/volume.py`). A reset, a restart or a gap that is too long for a rate (E.4) adds neither octets nor time. Where nothing was measured, `octets` is `null`. Before the native horizon the octets come from the rollups, over the share of each quarter-hour that had samples, and `exact_from` says where that part ends.

## Latency against usual

`DelayQueries` (`overview.delays`) answers for every device that the filters of the device list take, or for up to 100 by ID (E.60). It judges each device once, as the device list does, and adds the stored usual figures and the last three polls with one read of each for each collector. Far and shaky rest on those three polls, not on the newest one alone. `logic/usual.py` has the rules of far and shaky, and `delay_order.py` the orders, the devices that stand for a site, and which marks get a shadow. Only the rows of the page are asked for the lowest and highest delay of 24 hours, and only those with a shadow for their path.

A reading counts as "now" while it is fresh (E.3) and its collector is well. An old reading gives `null` with `measured_at`. `reason` says why nothing is known, such as "collector degraded", and that is never "no answer" (invariant 2). A device in maintenance, disabled or retired never stands out.

## Units, positions, and reference lines

Values are always in the unit named by `unit.base`: `bit/s`, `pkt/s`, `err/s`, `%`, or `us` (microseconds, for RTT and jitter). `unit.display` and `unit.divisor` suggest the axis unit. Rates use SI network prefixes (`kbit/s`, `Mbit/s`, `Gbit/s`) chosen from the largest magnitude in the graph, and RTT is shown in `ms`.

Each series is one collector's evidence for one metric, and series are never merged or summed across collectors (MPOS-008). Labels read like `Inbound (east)`.

Traffic graphs carry `references`: what each direction is measured against (RATE-008), with its source. There is one line, `capacity`, when both directions have the same capacity, for example `Capacity 1 Gbit/s (ifHighSpeed)`. When they differ there are two, `capacity_in` and `capacity_out`, for example `Inbound capacity 100 Mbit/s (circuit rate)` (E.41 decision 16). A utilization graph has no such line: its `notes` name the capacity. Both graphs can have lines of the kinds `p95_in` and `p95_out` too (below), so read only the kinds that you know. Utilization graphs exist only when the interface has a capacity: a physical port, a port-channel, or an interface of unknown type with a reported speed (E.17 #15), or any interface with a capacity override, a circuit rate or a circuit port speed. A tunnel or other logical interface still has a traffic graph, but its utilization graph has `available=False` and the reason. Utilization uses the current capacity for the whole window, because capacity history is not kept.

**Peaks** (E.72). A point of a bucketed series has the average as `value`, and the lowest and the highest value of its step as `low` and `high`, from native samples and from rollups alike. A point that is one sample has `null` for both, and is its own peak.

**The 95th percentile** (E.72). `SeriesView.p95` is one figure for the whole window, on traffic and utilization graphs. It is the nearest-rank p95 of the averages of the quarter-hours. `downsampled_series(..., quarters=True)` gives those averages with the series, by the rules of `vakr.domain.quarters`: each whole quarter-hour once, from its rollup, else from its valid samples. `query/history_percentile.py` makes the figure and its line in `references`. `text` is the figure with a unit of its own, and `measured` of `quarter_hours` counted; the latter leaves out quarter-hours in which no poll was due, and `reason` says why `value` is `null`: under 20 it is only the largest average. `GraphRequest.percentiles` is off in a request for several interfaces.

## Timezone

All times in views are UTC, and `to_jsonable` writes them as ISO 8601 with `Z` (TIME-001, TIME-004). `window.timezone` names the zone to draw in, the master time zone (TIME-002, TIME-003, ADR-039). That is `time.timezone`, `America/New_York` by default. A name that is not an IANA zone in the host's tz database, such as `localtime`, gives the default zone. The host's own zone plays no part. `window.site_time_zone` is the subject's site zone when that site has one.

## Latency "smoke" and state timelines

`LatencyView.positions` holds one `PositionLatency` per collector, in position order: `median`, `loss`, and `jitter` series plus the smoke. What the smoke contains depends on the data that is stored:

- **`smoke_mode="probes"`.** Every probe's RTT of every poll, in send order, with `null` for a lost probe, plus the poll's median and loss. Native observations keep every probe (ICMP-003). This mode applies when the window holds at most 1,200 polls (about 20 hours at 60 s), which covers the 1h and 6h presets.
- **`smoke_mode="median_envelope"`.** For longer windows each bucket carries the mean of the per-poll median RTTs, with the lowest and highest per-poll median as `low` and `high`. Beyond the native horizon, 15-minute rollups keep the minimum, mean, 95th percentile, and maximum of the per-poll median RTT, and the summed probe counts (RET-006). Individual probes are not kept there. The 95th percentile is not shown, because the p95 values of different buckets cannot be combined.
- **Counted polls.** `polls` says how many polls of the window were measured, lost a probe, or got no answer (RET-008, E.56). It counts polls and never graph steps, in both modes. Beyond the native horizon there is nothing to count one by one, so `counted_from` gives the start of what was counted.
- **Loss in buckets.** Rollups compute loss from summed probe counts (RET-008). Native buckets average the per-poll loss percentages, which equals the counted loss when every poll sent the same number of probes (5 by default).

`TimelineView.segments` shows an interface's `admin`/`oper` status as segments from one position's native samples and status records. A step longer than 1.5 times the poll interval in force at that time opens a segment without samples (`query/poll_intervals.py`). vakr samples only ports that are up, so a port that went down has no samples: its segment has the state of its newest status record while the device answered SNMP ([Appendix E.82](../../tool-blueprint.md#e82-the-speed-of-combined-graphs-and-their-examples) decision 5, `query/timeline_status.py`). `admin` and `oper` are `null` where the device was silent, where samples of a port that was up are missing, and for a port that vakr does not read now (Ignored, retired, or not found at the last discovery). Rollups keep no status, so a timeline covers at most the last 7 days of the request and at most 10,080 samples.

## Rankings (E.17 #13, #15)

`RankingQueries` makes one `HistoryQuery.window_summaries` scan of one collector per window. Where another collector reads some devices, a second scan reads that one for their interfaces alone (`only`), and replaces them before the ranking (`query/read_by.py`, `ranking_reads.py`). A scan gives, for every interface, its sample counts, the nearest-rank p95 of inbound and outbound rates (`vakr.logic.stats.p95`), its valid error-delta sums, and its packet sums.

- **Utilization.** Each direction's p95 is divided by the capacity in that direction, and the higher percentage is the score; a tie reports `in`. Each row gives `in_capacity_bps` and `out_capacity_bps`, each with its source. Interfaces without a capacity (E.17 #15), without samples from that position, or without a valid baseline are listed in `excluded` with the reason.
- **Errors.** Interfaces rank by input plus output error deltas. `per_million` is present only when every counted sample had packet deltas (`(in_pps + out_pps) × elapsed`) and packets moved. Interfaces with zero errors still rank, at the bottom. Logical interfaces rank here too, because errors need no denominator. `in_discards` and `out_discards` are the packets that the interface dropped in the window, read after the ranking for the rows shown (`HistoryQuery.discard_totals`); they never change the rank. `null` means that there is no count, and `discards_reason` says why: `not supported` or `not measured` (E.57).
- **Coverage.** Every row's `coverage` says how many samples it rests on against the number the window should hold (DASH-005).

Ties break in natural device-then-interface order and then by UUID.

On SQLite a ranking first reads the **ranking projection** (E.28 decision 1, [ADR-021 amendment 7](../adr/ADR-021-compact-sqlite-telemetry.md#amendment-7-telemetry-schema-2-the-ranking-projection-2026-10-21-m4-rankings)). The collector keeps, for each complete quarter-hour of the last 25 hours and for each hour of four such quarter-hours, every interface's exact partial per collector: counts, error sums, every available rate value in ascending order, and the packet sum as exact float parts. The ranking covers its window with listed hours first, then quarter-hours, and reads their partials as one key range per run. It scans only the rest natively: the head before the first whole quarter-hour, the tail newer than the projection, and any quarter-hour that is not projected. A native scan reads each day partition as primary-key ranges, one per interface, and the values come back as exact 17-digit text. Python merges both and takes the p95 with `vakr.logic.stats.p95` over every value. Everything is read in one snapshot. Storing a sample into a projected quarter-hour unlists it and its hour in the same transaction, so the answer is exactly a native scan's. Packet sums use `math.fsum`, so they do not depend on how the window splits. A window function sorted the same rows about four times slower than the native scan, and SQLite's `percentile_disc` is not nearest-rank.

## Lists and search

`CatalogQueries` works over a bounded in-memory index of the inventory: at most 5,000 devices, 100,000 interfaces, 10,000 sites, and 10,000 regions (E.29). Collectors are reread every time, because no stamp covers them.

**One copy of the inventory** (E.61 #22). `IndexCache` holds that index, and one process shares one. `IndexCache.inventory()` gives the device list, the overview, the sites, the latency and the custom pages their devices, sites and tags from the same copy, with the interface counts and the last lifecycle changes. With each answer it asks the store for a stamp (`InventoryCopyReader.stamp`). When the stamp moved, it reads the devices and the places again, and decodes only the interfaces whose version moved. The store adds up the counts itself (`interface_counts`). `tests/unit/query/test_inventory_copy.py` compares each answer with one that reads everything anew, after a long line of changes.

**What is recognized of a device** (E.61 #23). `HardwareMemory` keeps each device's hardware columns, and the type and the key of its model. The stamp is the time and the outcome of the device's last reads, asked for with every answer. So a new read counts at once, and only that device's values are read again.

- **Regions.** A region stands for the sites in it and in every region inside it (META-014). `CatalogIndex.sites_at(site_id, region_id)` works out those sites once for each request, and each row is then tested against that set. With both filters, both must match. An unknown region leaves nothing, and a loop in damaged data ends. Measured at 1,000 regions, 10,000 sites, and 1,600 interfaces, with 1,998 sites in the region: 1.9 ms for the sites, and 2.9 ms against 0.6 ms to choose the interfaces.
- **Two sites of one name** (META-015). `DeviceRow.region` and `InterfaceRef.region` give the path of the site's region, such as `Americas > Central`, beside the site's name. Group by both. `CatalogIndex.site_label` writes one text, `Dallas (Americas > Central)`, for the quick filters, a widget's heading, and the context of a device in search.
- **Interface list.** The `priority` order goes by rank (E.42 decision 4): High priority, Primary that is sticky or a WAN circuit, other Primary, Other; inside a rank sticky, then WAN circuits, then `display_rank`, then the natural device name, then the natural interface name (UI-017, DASH-001, E.49 #9). One function, `query/interface_order.order_key`, gives this order to every list and to the device screen (E.49 #9). `attention` puts the watched ports that are down above that order, the newest traffic first: it reads the ports that a person watches, with what else the page can show, in one read (`query/interface_reads.py`, `port_samples.py`, E.59 #7, E.61 #25). Only the rows of the page are built. `name`, `traffic`, and `utilization` sort the other ways. `state` keeps the ports of one state, and reads every interface in scope to find them; `unknown` counts those that nobody knows, and `telemetry` keeps what the first read said. **Measured** on SQLite with 17 minutes of results in staging, one page of 100 rows, half of the ports down, on a busy host: 0.03 s by `priority`, 0.05 s by `attention` and 0.08 s with `state=Down` at 1,600 ports, and 0.2 s, 0.6 s and 1.0 s at 19,200 (E.61 #25). A measured sort compares the higher direction, or one direction with `_in` or `_out`, and puts interfaces without a value last (`query/interface_sorts.py`, E.59 #9). A sort by traffic or by use reads only the two rates of each newest sample, from one small row for each port, and then the whole samples of its page (`interface_rates_of`, E.66, E.69). So a damaged sample gives its reason only on the page that shows its port, and the order stays as it is (E.69 #6). `attention_utilization` and `state` read every whole sample in scope. Each row's `current` is the same `InterfaceRow` the device screen shows, from one position.
- **WAN circuits.** `wan_circuits` lists WAN interfaces with carrier, carrier circuit ID, capacity, site, region, and current values. Group the rows by `ref.carrier`, or by `ref.region` and `ref.site`, for the carrier and site views (DASH-002, UI-008). The API gives them in name order, or in any order of the interface list: `sort=utilization` is fullest first, and `sort=attention_utilization` puts above that the circuits that are down, the newest traffic first, and then those whose device gives no answer (E.59 #8).
- **Search.** `search` matches a case-insensitive plain substring, never a pattern (SEC-019). It matches devices by name, poll address, or whole UUID; interfaces by `ifName`, `ifAlias`, `ifDescr`, or whole UUID; regions and sites by name or code, and by path when the text holds `>`, as in `Americas > Cen`; and carriers, carrier and enterprise circuit IDs, tags, and groups. It returns up to 50 hits per kind, plus totals. Interface and circuit hits carry `interface_id` and `device_id`, so a client opens the full history straight from the result (UI-017). The API filters results by permission (12.1).

## Overview (12.2)

`OverviewView` holds:

- `devices`: counts per bucket, per E.2 status label, and fresh/stale/never-observed counts;
- `health`: the same collector, spool, and database health `vakr status` shows;
- `high_priority` and `wan`: up to 25 rows each;
- `top_utilization` and `top_errors`: the 15-minute window by default;
- `events`: six feeds;
- `filters`: carriers, sites (with their region in the text), regions (by path), tags, groups, and the WAN circuit count. Retired sites, regions and interfaces are left out.

**Sites at a glance.** `SiteBoards` (`overview.boards`) gives every site in use from one read (E.60): its devices by bucket, by status label and by kind, and at most 12 names of those in the Attention bucket, in the order of the device list. The kind is the type of the recognized model (E.47), else the type that hirdir gives the device, else "Kind not known".

The event feeds are `device_state` and `link_state` (below), `restart` (management-agent restarts detected within `status.recent_restart_window`, per position), `rediscovery`, `identity_review` (open reviews, newest first), and `telemetry_loss` (spool incidents of the last 24 hours, from the injected reader). The `rediscovery` feed is always `available=False`, because no store records discovery runs yet. A feed without a source says so in `reason` and is never just empty (UI-014).

**Down and back** (E.56, MPOS-007). `device_state` and `link_state` are derived from what is stored; nothing records such an event. `query/state_events.py` first asks which devices lost a poll at all in the last 24 hours, one filtered scan for each collector, and reads the full results of those few. `query/outages.py` then merges the collectors: a device is down while at least one of them knows something and none of them gets an answer. A result counts until it is stale (E.3), and one flagged `NOT_ATTEMPTED` or `COLLECTOR_DEGRADED` says nothing. So a collector that lost its own uplink takes no device down while the other collector reaches it. After a time without readings, losses count only when every source has spoken or one threshold has passed, because the first to speak may be the one with the trouble. A turn after such a time is `FOUND` and not seen, so its text gives no time. A turn in a maintenance is left out; a device that is still down after it is told then. The ports come from the status records of Stage 1 (`query/link_events.py`): the first collector that saw a change gives its time, and a collector's first record after its start only finds one.

**The state of a port** (E.56). `query/interface_page.py` builds the rows of the device page, the lists and the dashboards. It reads what a page needs in two calls: `ChangeQuery.link_marks` gives each port's newest status record and when their devices last answered SNMP, and `ChangeQuery.last_traffic` the last traffic, by any collector, of the ports that are not up (one row for each port, E.69). A collector in trouble is named as the reason in place of the device (`header_health.collector_trouble`). `query/interface_links.py` words the state from them, with the levels of `logic/link_state.py`. `query/status_since.py` adds since when a device is Down.

**A custom page** (ADR-041, E.61). `DashboardQueries.resolve` works a page out in one answer. One `PageBasis` serves the whole answer: it judges every device once (`OverviewQueries.standing`) and reads the inventory index once, whatever the number of sections. `query/page_devices.py` turns the terms of a section into one test for a device at a site, so a term by site also finds a circuit whose site is not its device's (META-007). `query/page_sections.py` then fills one `SectionView` for each section: rows with current values for a table, and the devices, interfaces, sites and collectors to ask for in a section of graphs. No history is read there. `query/page_ports.py` (`PagePorts`) picks and sorts the ports of each scope once for the whole answer, and every section takes its own out of them (E.67). All interface lists of the answer hold the inventory that it began with. The judged devices and the rankings come from services of their own, and can be newer after a change in between. The kinds of devices come from the model catalog (`types_seen`, `device_kinds.kind_of`), and are read only for a term by kind or for the search. `query/standing.py` holds the one judgement of the answer. It rests on the one read of every device's newest results (`all_device_states`, E.60 #18). When the first plot asks, it compares latency with usual for all devices once (`DelayQueries.compare`), so a page and `/latency` name the same devices.

## Export (API-012)

`export_view(view, ExportFormat.CSV)` writes one row per point of every series. The columns are `time_utc, metric, position, collector_id, value, low, high, unit, source, bucket_seconds, timezone, flags`; a missing value is an empty cell, and flags are joined with `|`. `unit` is the series' own where it has one: `drop/s` for dropped packets in the errors graph. `ExportFormat.JSON` encodes the view with `to_jsonable`. An export over 20,000 rows or 4 MiB raises `ValidationError`. Asynchronous bulk export is deferred past the MVP (27.4).

## Performance (12.9, MVP-ACC-05)

Measured with `uv run python -m tests.performance.sqlite_telemetry.bench_history` on the development host. The store held one full MVP day (100 devices, 1,600 interfaces, two collectors: 5.47 million rows), plus 400 days of 15-minute rollups for one interface. "Cold" is the first call in the process and "warm" is the median of five repeats. The ranking rows are from the run with the ranking projection built (`--project`, below).

| Call | Cold (ms) | Warm median (ms) |
|---|---:|---:|
| Traffic graph, 1h (one point per observation) | 4 | 2 |
| Traffic graph, 24h (120 s buckets) | 17 | 17 |
| Traffic graph, 7d (one day of data, 600 s buckets) | 21 | 21 |
| Traffic graph, 400d (rollups, 12 h buckets) | 628 | 582 |
| Latency, 1h, every probe | 10 | 9 |
| Latency, 24h, median envelope | 52 | 50 |
| Top utilization, 15m (new scan each call) | 135 | 125 |
| Top utilization, 1h | 227 | 227 |
| Top utilization, 6h | 310 | 301 |
| Top utilization, 24h | 737 | 709 |
| Top errors, 24h, after top utilization (scan reused) | 802 first pair | 56 |
| Interface list, priority order, first page | 69 | 48 |
| Interface list, by traffic (reads every device's current state) | 494 | 456 |
| Search | 9 | 9 |

The default suite runs a smaller check: `tests/performance/sqlite_telemetry/test_history_budget.py` asserts that the 400-day graph and the default 15-minute rankings over 1,600 interfaces each answer in under 2 s. It does the same for a day of a sum of 12 interfaces (traffic, packets, errors) and of the pings of 8 devices, and counts their reads (E.82).

### Rankings and the 2 s budget

For a window of 15 minutes, SQLite works out most summaries itself: below 20 samples the p95 is the largest one. The scan reads the samples only of the interfaces for which that is not exact (E.65). A finished ranking is kept until its window or the inventory changes, and those who ask at one time share one scan. The overview ranks in two threads of its own while it reads its other parts, and waits for both (E.68).

Every ranking is exact under E.17 #13: the nearest-rank p95 of every one-minute sample in the window, about 2.3 million samples per collector for 24 hours. The ranking projection keeps the 6-hour and 24-hour windows within 12.9's 2 s. The table gives the nearest-rank p95 of 20 calls, each with a new service so no scan is reused (`bench_history --reuse --runs 19 --only top_`). "Before" scanned every sample natively. "After" is `--project`, which leaves the newest 45 minutes to native scans: the worst case between two 15-minute projector passes (10 minutes of settling, the quarter-hour in progress, and the wait for the next pass). "Native only" is `--native`, with the projection forgotten, as during the half-minute rebuild after a collector start.

| Window | Before: cold / p95 (ms) | After: cold / p95 (ms) | Native only, after: p95 (ms) |
|---|---:|---:|---:|
| 15 min | 151 / 151 | 135 / 148 | 154 |
| 1 h | 244 / 308 | 227 / 242 | 350 |
| 6 h | 1,066 / 1,186 | 310 / 327 | 1,651 |
| 24 h | 4,598 / 4,727 | 737 / 836 | 6,203 |

Native-only scans are 30-40% slower than before because the exact packet sum reads each sample's packet product. Building the projection for the measured day took 25 s (97 quarter-hours, 262 ms each on average, p95 439 ms, both collectors), and the store then held 193 MiB of partials and a 10 MiB key index; about 220 MiB at the steady 25 hours. Repeated requests within the 5-minute alignment step still reuse the scan.
