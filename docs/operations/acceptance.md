# Acceptance reports

The MVP is accepted on evidence from the production node itself (blueprint 27.6). Three read-only commands compute that evidence from vakr's own telemetry and inventory:

| Command | Criterion | Default window | Passes when |
|---|---|---|---|
| `vakr acceptance schedule` | MVP-ACC-01 | 7 days | At least 99% of the counted slots start within ±5 s of schedule, no device is polled twice at once, the daily medians show no drift, and every counted poll runs at 60 s |
| `vakr acceptance gaps` | MVP-ACC-10 | 14 days | Every period without data, per device, ICMP target, and interface, is explained by recorded evidence |
| `vakr acceptance coverage` | MVP-ACC-02 | 14 days (events) | Every monitored interface has traffic, packet, and error data at 1 h, 24 h, 7 d, 30 d, and 400 d, and no reload or counter discontinuity produced a spike |

Each report is computed per collector, so with [two positions](two-positions.md) each position is judged on its own evidence. Every definition, threshold, and bound below is in blueprint Appendix E.35; none is an option, because a criterion the judged system can tune is not a criterion.

```sh
sudo vakr acceptance schedule
sudo vakr acceptance gaps --window 14d
sudo vakr acceptance coverage --collector east --json
```

Run as root, the commands first become the `vakr` service user, like `vakr db` and `vakr status --local`. They open `/var/lib/vakr/metadata.db` and `telemetry.db` without creating either and only read; the collector is never blocked.

## Options and output

| Option | Meaning |
|---|---|
| `--window DURATION` | How far back to judge, ending five minutes ago so records still in the spool are not counted as gaps: `7d`, `36h`, from 1 hour to 30 days (native data is kept 30 days). For `coverage` it is the window searched for reloads and discontinuities; the graph ranges are fixed. |
| `--collector NAME` | Judge one position only. Without it, every collector in the inventory is judged. |
| `--limit N` | Rows listed per collector, 1 to 10,000 (default 1,000). Summaries always count every row. |
| `--json` | A JSON document (`"format": "vakr-acceptance-1"`) with the same figures as the text. |

The text output ends with one line to grep for: `RESULT MVP-ACC-01: PASS`, `FAIL`, or `INCOMPLETE`. Each check is printed with its measured value and threshold.

| Exit status | Meaning |
|---|---|
| 0 | Pass |
| 1 | Fail: at least one check failed |
| 2 | Usage error, such as a window or limit out of range, or an unknown collector |
| 3 | Incomplete (too little evidence to judge, a read cut short by a bound, or polls that may still wait in the spool), or the databases could not be read |

`vakr field collect --profile vakr` runs all three with `--json`, so the field bundle brings the evidence to the development host ([field data](field-data.md)).

## Schedule (MVP-ACC-01)

The scheduler records every slot it owns as a poll record (SCHED-012, SCHED-017), with its scheduled time, start, and completion. The report reads those records.

- **Start offset** is the start minus the scheduled time. A poll is **on time** when the offset is within ±5 s.
- **Counted slots.** The report judges the scheduler, not the devices. Every slot of every device that vakr polls counts: full polling, Ping only, SNMP only, and Maintenance, whatever the device answered. It leaves out only a slot that vakr skipped because the same device's previous poll was still running (`missed_overrun`, SCHED-012). The text names that count as `excluded`. A slot not attempted for lack of capacity counts against the share: collector capacity is what the criterion tests. Disabled and retired devices have no polls. A poll starts when its first packet leaves. Device health is in the views that show it: the status, ping loss and latency, the gaps report and the Health page (blueprint E.51).
- **Overlap** is a poll that started before the same device's previous poll finished; a slot recorded twice also counts. Both must be zero.
- **Drift.** For each UTC day the report takes the median start offset and the median slot phase (how far each slot sits from the device's first slot in the window, modulo the interval) and fits a least-squares line through the daily medians. Each slope must stay within ±100 ms a day, over at least 7 UTC days that hold at least 60 counted polls each. With fewer days, drift is `incomplete`, and so is the report. A wall-clock step of more than 1 s moves slot labels once (E.25 #3); the per-day rows show whether a slope is a step or a trend.
- **Workload.** Every counted poll must run at the 60 s reference interval. The device and interface counts are shown beside the reference workload (100 devices, about 1,600 interfaces, blueprint 27.2) for comparison only.

Slots with no record at all are not in the share. The text shows them as slots without a record, and `vakr acceptance gaps` explains them.

## Gaps (MVP-ACC-10)

The report rebuilds each device's slot timeline from its poll records, with the slots between records that have none, and lists every stretch of slots without data:

- **device** rows: slots whose poll produced no evidence at all. They imply that the device's ICMP target and interfaces had no data too, so those are not listed again.
- **icmp** rows: polls that ran but stored no ICMP result.
- **interface** rows: polls that ran but did not sample the interface. Interfaces of one device with the same stretch and cause share one row.

Each row carries one cause. Only `unexplained` fails the report; unexplained rows are listed first and marked `!`.

| Cause | Evidence |
|---|---|
| `collector_stopped` | No collector health report for more than 150 s (one is written every 60 s while the collector runs), unless the same worker reports before and after it: then the collector ran all the while, and this is no stop; two reports in a row from different workers, which means the collector restarted between them, however quickly (each start makes a new worker); a poll cancelled by shutdown; or a poll not attempted, or with no record, just before the reports stopped. A clean stop ends new polls at once and writes its last report as it ends, so a poll due in between has no record. A stop across which the kernel boot ID changed is `host_restarted` instead |
| `host_restarted` | As `collector_stopped`, but the two health reports around the stop come from different kernel boots: the host restarted (E.45 #40). Reports stored before telemetry schema 5 have no boot ID and read as `collector_stopped` |
| `collector_busy` | The poll record says not attempted, with no sign of a full spool or a stop |
| `collector_fault` | A failed poll, or a missing ICMP result, flagged `COLLECTOR_DEGRADED`; or an SNMP result unknown for a collector-side reason |
| `storage` | Not attempted while a health report showed the spool at least 95% full; or, for this node's collector, no record or no sample while the spool holds records of that time that the database has not taken; or, for the partner's collector, a silence that lasts to the end of the window (not replicated yet) |
| `telemetry_loss` | A telemetry-loss incident in the collector's spool log covers the slot ([spool](spool.md)) |
| `poll_overrun` | The previous poll was still running (`MISSED_OVERRUN`) |
| `device_unreachable` | The ICMP gate skipped SNMP, or the poll failed with no evidence and no collector fault |
| `snmp_timeout`, `snmp_error` | The poll's SNMP device result timed out, erred, answered in part, or Stage 2 did not finish; or the interface was left out of a poll marked `MISSING_FIELDS`: the device left out a field, such as the interface's status, or sent a value that can't be stored, so the collector dropped that interface's sample |
| `admin_state` | The device is disabled or retired since before the slot, or the poll ran in maintenance; or the collector was not to poll the device then, by what a person chose for it (see below); or, for an interface, the poll ran in the Ping state, or was one of Ping only, which polls no SNMP |
| `not_yet_discovered` | The interface's identity was created after the slot, or the poll reported an unresolved identity |
| `interface_down` | The interface's newest status record at or before the poll says it was not up/up (see below) |
| `interface_not_up` | The interface's lifecycle is not active, and has not been since before the slot |
| `inventory_change` | The device was created after the slot, or an audited change to it (or an `inventory.apply`) falls within two intervals of the stretch |
| `unexplained` | None of the above |

Collector or storage trouble is never reported as the device being down, and a slot without data is never a zero.

**While the database takes no results,** the collector polls on and its results wait in the [spool](spool.md). The report then says `storage`, and its result is `INCOMPLETE`: until the database has the results, nobody can say whether a poll is missing. The `evidence` check counts the polls that may still wait. Run the report again once the database has taken them.

**A poll that was lost while the collector ran is `unexplained`,** and the report fails. vakr knows that the collector ran when the same worker reports before and after the gap. When the collector restarted in that time, vakr can't tell, and says `collector_stopped`. A damaged segment of the spool is such a loss too: look at the [incidents of the spool](spool.md) when a gap is `unexplained`.

A collector that stalls, or a container that is frozen, is another case: it records each poll that it missed as not attempted, so that reads `collector_busy`.

### Who polls a device

A person may set each collector to On, Ping only or Off for a device ([ADR-042](../adr/ADR-042-which-collector-polls.md)). The reports expect polls by that choice:

- **Off:** no poll from the moment of the choice on. The polls before it still count.
- **On or Ping only:** polls from the moment of the choice on. vakr gives the collector two minutes and one poll interval to begin. Where the collector was Off until then, the time without a poll just before the choice is `admin_state`.

The reports use the last choice for each collector. If you change it several times inside one window, only the last change counts. The audit log explains the earlier ones on the node where you made them, and only near the time of the change. So `gaps` can list an earlier pause as `unexplained`.

### Interface status records

Interfaces that are not up/up get no traffic samples (E.27 #7). So that their gaps are still explained, Stage 1 records an interface's admin and oper status whenever it changes, and every interface's status at its device's first Stage 1 after the collector starts. A link that went down and came back while its device answered SNMP is therefore `interface_down`, not `unexplained`. The records are small and few (about 73 MB per node at a pessimistic rate, blueprint E.35), replicate to the partner with their poll, and expire with native data.

The same changes drive interface lifecycle on the primary (E.6): an interface that goes down is `inactive` in `vakr status`, the TUI, and the web UI within seconds, with the status Stage 1 read, and `active` again when it comes back, without waiting for rediscovery. A peer records its own status records but takes lifecycle from the primary.

### What vakr does not record

Three things the report cannot see, which an operator may need to explain by hand:

- **A host that was suspended, and a clock that was set forward.** The collector's own clock stands still in a suspended host or a paused virtual machine, so it doesn't know that it missed a poll, and records none. The same worker reports before and after, so the gap is `unexplained`. The log of the host or the hypervisor has the reason.
- **Admin-state history.** The inventory keeps a device's current admin state and when it last changed. A device disabled and re-enabled inside the window explains its gap only through the audit entries at either end (`inventory_change`).
- **Why a poll was not attempted.** The record says not attempted, and `COLLECTOR_DEGRADED` for a capacity or storage refusal, but not which. The spool fill level in the health reports separates a full spool from a busy collector.

## Coverage (MVP-ACC-02)

A **monitored interface** is one whose lifecycle is active, on a device that is enabled or in maintenance and that this collector polls by SNMP. For each one and each family (traffic, packets, errors), each range is one of:

| State | Meaning | Fails? |
|---|---|---|
| `data` | The graph at that range holds at least one value | No |
| `gap` | The interface has the family, just not in this range (for example a 1 h graph after a 90-minute outage); the graph shows the gap, and `gaps` explains it | No |
| `pending` | 400 d only: the interface's data is newer than the rollup frontier, the interface is less than an hour old, or the collector was set to On for the device less than an hour ago | No |
| `missing` | No value of the family anywhere: the graph is empty | Yes |

The 1 h to 30 d graphs draw native samples and the 400 d graph draws 15-minute rollups, as the web UI does (E.28). The report finds the newest value of each family from the last hour of samples and from the newest rollup buckets, which summarise native samples still held for 30 days.

**Reloads and discontinuities.** Within the event window, a device reload is an SNMP result that detected the agent restarting (found through the `BASELINE_UPTIME_RESET` flag its quarter-hour's ICMP rollup carries, RET-006). Every monitored interface of the device must then reset: its first sample after the reload carries a baseline-invalidating flag and no rate, so the graph shows a gap. A counter discontinuity is a sample flagged for an agent restart, a changed `ifCounterDiscontinuityTime`, a counter decrease, or a change of counter width; it must have no rate, and neither of the next two samples may exceed 1.10 times capacity (`RATE_EXCEEDS_CAPACITY`). Anything else is a **spike** and fails the report. Over-capacity samples that follow no event are counted separately: they usually point at a wrong capacity, not at a spike across a reload.

## Cost

The reports read lean marks through a dedicated port (`vakr.ports.telemetry.acceptance`), never whole observations, and read native samples only around stretches the rollups show as incomplete or flagged. Measured on the Compact SQLite adapter with a warm cache (100 devices, 800 interfaces, one collector, 3 days): `schedule` 4.8 s, `gaps` 4.1 s, `coverage` 1.8 s. Scaled to the MVP workload with two positions (1,600 interfaces, both collectors), that is about 25 s for a 7-day `schedule`, 60 s for a 14-day `gaps`, and 35 s for `coverage`, inside the field kit's 120 s per command. On a slower host, judge one position at a time with `--collector`.
