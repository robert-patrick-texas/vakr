# The collector service

`vakr-collector.service` is the process that does the monitoring. On a Compact node it is the whole pipeline: it pings every device, polls it over SNMP, discovers its interfaces, works out traffic rates, makes every result durable in the [spool](spool.md), and writes it into the telemetry database. It is the only process that writes telemetry. The API and web UI only read it.

This page covers starting and stopping the collector, what its startup checks mean, where its state lives, and how to read its log.

## Starting, stopping, and reloading

The package installs the unit but never enables or starts it, so a fresh install does not begin polling before you have told vakr what to poll (PKG-003). Once inventory exists, enable the collector and the common target:

```console
$ sudo systemctl enable --now vakr-collector.service vakr.target
```

From then on `vakr.target` starts the collector at boot, and `systemctl restart vakr.target` restarts it. An upgrade restarts it only when it was running. A collector started with an empty inventory doesn't fail. It runs, reports itself healthy, and starts polling as soon as devices appear.

| Task | Command | What happens |
|---|---|---|
| Start | `sudo systemctl start vakr-collector` | The startup checks run. The unit counts as started only once they pass and polling has begun. |
| Stop | `sudo systemctl stop vakr-collector` | A graceful drain, described below. It normally takes a few seconds and never more than about a minute. |
| Restart | `sudo systemctl restart vakr-collector` | Stop, then start. Traffic rates carry on across the restart. |
| Reload | `sudo systemctl reload vakr-collector` | Re-reads `/etc/vakr`. One invalid file, `policies.toml` too, refuses the whole reload, and the running settings stay. |
| Status | `systemctl status vakr-collector` | Shows whether it is running and its last status line. |

**Reload** applies the options marked `live` in the [configuration reference](configuration.md) at once: ICMP probing and thresholds, SNMP timeouts and request sizes, rediscovery intervals, the `[rates]` limits, and the `[polling]` defaults. An option marked `restart`, such as `scheduler.workers`, the spool sizes or the retention, keeps its running value until you restart the collector. So a reload never deletes stored data (CONF-010). Inventory changes need no reload, because the collector notices them within five seconds.

**The log says what a reload did.** It names each changed option, and never its value:

```console
$ journalctl -u vakr-collector -n 20 | grep collector.reload
... [collector.reloaded] vakr.app.collector.reload: configuration reloaded; applied: icmp.probes, rates.max_gap_intervals; needs a restart: scheduler.workers
```

- `applied`: these options count from now on.
- `needs a restart`: these options still have their old value. Each reload names them again until you run `sudo systemctl restart vakr-collector`, or set them back.
- `no option changed`: the files give the collector the same options as before. If you expected a change, run `vakr config show-effective --sources`: it names the file that sets each value.

`vakr-api` takes no reload. Restart it when it uses an option that you changed: `sudo systemctl try-restart vakr-api`.

**Stopping** follows a fixed order, so nothing that was collected is lost:

1. Discovery, database maintenance, and the regular writes to the database stop, and no new poll starts. A maintenance pass or a write already under way finishes.
2. Polls already running get `scheduler.shutdown_grace` (15 seconds) to finish. Any still running after that are cancelled and recorded with whatever they had already measured.
3. Every finished result goes into the spool, followed by one last health report.
4. The spool is fsynced and marked as cleanly stopped.
5. Ingestion writes whatever is left in the spool to the database. If the database can't take it now, it stays in the spool for the next start.
6. The rate baselines are saved (see below), and the databases are closed.

A stop soon after a start can find the [build of the newest samples](#what-the-collector-does-while-it-runs) still running. Step 5 then tries for 10 seconds, and else leaves the results in the spool, and step 6 waits for the build before it closes the databases. Everything is on disk by then, so nothing is lost if systemd ends the process first.

The unit allows 120 seconds for this. A stop is planned to take `scheduler.shutdown_grace` plus 45 seconds, and the grace is at most 60 seconds. That budget is not a hard limit. The log line `collector stopped in N s` reports how long the stop took, and it is a warning when the stop went over the budget.

## Startup checks

Before it discovers or polls anything, the collector checks that it can run safely (blueprint 16.3). If a check fails, it logs one sentence that names the check and the fix, then exits with status 78, and systemd does not restart it, because retrying cannot fix any of these.

| Check | Fails when | What to do |
|---|---|---|
| `config` | A file in `/etc/vakr` has a syntax error, an unknown key, or a bad value, two options contradict each other, or the `vakr` user can't read a file or open `conf.d`. | Run `sudo vakr config validate`, which lists every problem with its file and line. It makes this check, and those of the credentials and the collection rules. Correct the file with `sudo vakr config edit FILE`, which [saves no such mistake](updates.md#editing-a-configuration-file). |
| `state_dir` | `/var/lib/vakr` is missing or not writable by the `vakr` user. | Reinstall the package, or run `sudo systemd-tmpfiles --create vakr.conf`. |
| `metadata_db`, `telemetry_db` | A database is missing, at an older schema, or at a newer schema than this release. | Older or missing: run `sudo vakr db migrate`. Newer: this release refuses to run on it (MIG-004). Upgrade vakr, or restore the backup taken before the downgrade. `vakr db status` shows the details. |
| `credentials` | `/etc/vakr/secrets/credentials.toml` has unsafe permissions or is invalid. | Run `vakr credentials check`. See [credentials](credentials.md). |
| `identity` | This node's collector identity conflicts with the metadata database (see below). | Follow the message. |
| `spool` | Another collector process holds this collector's spool, or the spool settings are invalid. | Stop the other process. Two collectors on one host each need their own `scheduler.collector_name`. |
| `icmp` | This host does not let the collector send ICMP Echo: `net.ipv4.ping_group_range` excludes the `vakr` group, and no `CAP_NET_RAW` drop-in is installed. It runs first, before any database is opened. | Apply the fix that `vakr doctor` prints, then `sudo systemctl restart vakr-collector`. See [ICMP](icmp.md). |

If the host stops allowing ping while the collector runs, the collector logs `collector.icmp_refused` and stops with status 78 too.

One condition only produces a warning, because collection still works:

- **No credentials file yet.** ICMP runs, and every SNMP poll is recorded as a collector-side credential problem, never as the device being down.

## What the collector does while it runs

- **Polls** each device on its own anchored slot, every `polling.default_interval` (60 seconds) or the device's own interval: ICMP first, then SNMP Stage 1 (uptime and interface status), then Stage 2 (counters) for interfaces that are up/up now. A person can set this collector to Ping only or Off for a device ([a device that one collector reads](two-positions.md#a-device-that-one-collector-reads)).
- **Discovers** a device that has no poll plan yet within about a minute of it appearing, and one that gets a new address, or new hardware from hirdir, within about a minute of the change. That holds for a change made while the device was in the Ping state, and for one made while the collector was stopped: at its start, the collector compares each device that it discovers for the primary's records with the address and hirdir key of its last discovery. On a peer, those are only the devices that the primary does not read. It rediscovers every device every `snmp.rediscovery_interval` (24 hours), spread evenly across the day and at the same time of day across restarts. At most two discoveries run at once, beside polling. A successful discovery is repeated only after the rediscovery interval, even for a device that reports no interfaces. A discovery that fails is retried after 1 minute, then 2, 4, 8, 16, and 32 minutes, and then hourly until it succeeds. Meanwhile the device is still pinged and its SNMP uptime read, so its reachability shows from the start.
- **Derives rates** from consecutive samples of each interface, using the actual time between them. The first sample of an interface has counters but no rates (`BASELINE_FIRST_SAMPLE`), and so does the sample after a counter reset or an agent restart. Missing data stays missing, never 0.
- **Polls nothing once an admin has retired it** ([retiring a collector](two-positions.md#retiring-a-collector)). It says so once in its log, and in the `collector` part of `vakr check health`.
- **Reports its own health** once at start, and then at least once per poll interval. A collector that stops reporting shows as unavailable in the views, and its devices as unknown, never as down.
- **Pauses polling when the spool is full.** At EXHAUSTED, due polls are recorded as not attempted (unknown) until ingestion catches up. See [the spool guide](spool.md).
- **Builds the row of each interface's newest sample** at its start, which the lists read ([how telemetry is stored](database.md#how-telemetry-is-stored)). Polling begins at once and does not wait for it. The results stand in the spool until the build has ended, and then go into the database. Maintenance and the pull from the other position wait too. The build takes a moment at 1,600 interfaces, and about 6 s at 78,000. Add about 5 ms for each interface and collector that is up and carried no traffic in the stored days. While it runs, the `spool` line of `vakr check health` names it and says since when. After 15 minutes the line is a warning (Appendix E.73).
- **Maintains the telemetry database**: every 15 minutes it moves staged rows into their day tables and projects the newly complete quarter-hours for long rankings ([ranking projection](rollups.md#ranking-projection)), and every hour it rolls up each complete quarter-hour and then runs the retention pass. Native data expires only once a rollup covers it; see [Rollups and native-data retention](rollups.md).

To see what the collector would do with one device right now, run a single diagnostic cycle. It uses the same configuration and plan, writes nothing, and is safe to run beside the service:

```console
$ sudo -u vakr vakr collector once core1
core1 (192.0.2.1) polled once as collector vakr-east: icmp_gated, every 60 s
ICMP: 5/5 replies, median 1.204 ms (min 1.100 ms, max 1.380 ms, jitter 0.090 ms): reachable
SNMP: responding; agent uptime 41 d 03:12:09 (management uptime); 4 requests, 0 timeouts
Interfaces: 52 in the poll plan, 10 sampled (up/up and collected)
...
Verdict: OK (green, Appendix E.2 row 10)
```

For a device that is Off for this collector it sends nothing, and says so. The same holds for every device once this collector is [retired](two-positions.md#retiring-a-collector).

Its exit status follows the Nagios convention: 0 OK, 1 warning, 2 down, 3 unknown (a collector-side problem), and 78 when the configuration, database, or device name can't be used. A step that failed on the collector's side gets a line of its own, such as `Failed: snmp_stage2 step (ValidationError); collector-side, not a device fault`.

## Where state lives

| Path | What it is |
|---|---|
| `/var/lib/vakr/collector/identity.json` | This node's collector UUID. Every observation, the spool directory, and the collector's record in the metadata database use it. Don't delete it: a new UUID would start a new history. |
| `/var/lib/vakr/collector/<UUID>/rate-baselines.json` | The latest counter sample of every interface, and each device's last uptime reading. It is rewritten atomically every minute and at stop, so a restart costs no rate interval. If it is missing or damaged, rates restart after two polls, and nothing is wrong. |
| `/var/lib/vakr/spool/<UUID>/` | The spool. See [the spool guide](spool.md). |
| `/var/lib/vakr/spool/<UUID>/trouble.json` | The collector's state, why it is not healthy, and its recent problems, rewritten at each health report. `vakr check health` and the web UI read it. |
| `/var/lib/vakr/metadata.db`, `telemetry.db` | The databases. See [databases](database.md). |

**Identity.** On first start the collector registers itself in the metadata database under `scheduler.collector_name` (the host's short name by default) and writes `identity.json`. If the state directory is lost but the metadata database survives, the collector adopts the registered UUID of its name again. If `identity.json` names one UUID but the metadata database has the same collector name under another UUID, the collector refuses to start (`identity`), because merging them would mix two histories. The cure depends on the cause:

- **You restored this node's metadata,** and the collector had run on this host before. Move `identity.json` away, and start vakr. The collector takes the registered UUID, and its history goes on ([restore to a clean installation](database.md#restore-to-a-clean-installation)). Another name would start a new history.
- **Two nodes use one name.** Give this node another `scheduler.collector_name` ([two collectors of one name](two-positions.md#two-collectors-of-one-name)). Don't move `identity.json` here: two collectors would then write with one UUID.

## Reading the log

The collector logs to the journal. Each line starts with a stable event ID, so you can search for one kind of event:

```console
$ journalctl -u vakr-collector -n 50
$ journalctl -u vakr-collector | grep 'collector.preflight_failed'
```

| Event ID | Meaning |
|---|---|
| `collector.started` | The startup checks passed and polling began. |
| `collector.preflight_failed` | A startup check failed. The line names the check and the fix. |
| `collector.preflight_warning` | A startup condition that does not stop collection, such as no credentials file. |
| `collector.icmp_refused` | The host refused ICMP Echo while the collector ran; it stopped with status 78 until the sysctl is fixed. |
| `collector.replanned` | Inventory changed: how many devices are planned, added, removed, and kept. |
| `collector.reloaded`, `collector.reload_refused` | `systemctl reload` took the new configuration, or refused it whole. The first names each changed option: applied, or waiting for a restart. The second names the file and the problem, for the options and for `policies.toml`. Correct the file, and reload again. |
| `collector.policy_audit_unsaved` | The collector took up a changed `policies.toml`, but could not write its [audit record](users.md#audit-records). It tries again at the next start or reload. |
| `collector.inventory_unavailable` | The metadata database could not be read. Polling continues with the last plan. |
| `discovery.no_result`, `discovery.recovered` | A device's discovery got no answer (logged once until it works again), and when it does. |
| `discovery.incomplete`, `discovery.complete_again` | A device answered its discovery, but some tables were not read to their end. The line names the device, the tables and their columns, and why. vakr keeps the values it had, so it may miss new ports and new descriptions. Logged once, and again only when other tables or columns are cut; the second event says when all were read again. The Health page lists the device under the recent problems after each such discovery. The collector stays healthy. If answers were lost, see [links with a small MTU](snmp.md#links-with-a-small-mtu). |
| `collector.spool_refused` | The spool refused observations. A telemetry-loss incident records exactly what (see [the spool guide](spool.md)). |
| `ingest.write_failed` | The telemetry database refused a write. Observations stay in the spool and are retried. |
| `telemetry.move_failed`, `telemetry.projection_failed`, `telemetry.retention_failed` | A maintenance pass failed. It runs again later, and no data is lost. |
| `telemetry.newest_built`, `telemetry.newest_failed` | After its start the collector built the row of each interface's newest sample, or could not. After a failure collection goes on and every list stays right, but lists may answer slower until the next start (see [how telemetry is stored](database.md#how-telemetry-is-stored)). |
| `telemetry.usual_behind` | The hourly pass over the usual latency of each device stopped at its time budget; the next one goes on (see [the usual latency](rollups.md#the-usual-latency)). |
| `telemetry.rollups`, `telemetry.rollups_behind`, `telemetry.rollups_late` | What the hourly rollup pass did, whether it stopped at its bounds with backlog left, and how many quarter-hours it did again for results that came late (see [rollups](rollups.md)). |
| `collector.checkpoint_failed` | The rate baselines could not be saved. A restart now would cost one rate interval. |
| `collector.component_failed` | An internal part stopped unexpectedly, or failed during a stop. The collector shuts down cleanly, exits 1, and systemd restarts it (at most five times in ten minutes). Polls already running still get `scheduler.shutdown_grace`, and every poll that will not run is still recorded. |
| `collector.stopped` | The graceful stop finished, and how long it took. |
| `collector.state` | The collector's state changed, with the reasons. Logged once for each change. |
| `collector.faults` | Collector-side failures in the last health period: the count by kind and at most five devices, "and N more". One line for each health report, whatever the number of devices. A health report comes every 60 s, or every poll interval when that is shorter. A second line, which says "device-side", counts what devices sent that vakr could not use, such as `snmp_stage2 sample_dropped`; it never makes the collector degraded. |
| `collector.step_failed` | A step raised an exception: the step, the device, and the traceback. Logged for the first failure of each kind, then at most once an hour for that kind. |
| `collector.bad_observation` | A step gave a result that is no observation: a fault in vakr. The rest of the poll is stored. Send the line with a bug report. |
| `collector.sample_dropped` | A device sent a value that can't be stored, so the collector dropped that interface's sample: the device, the ifIndex, the field and the value. Logged at most once an hour. The collector stays healthy. |

Every log line of vakr starts with such an event ID: a test reads each log call of the code and fails on one without an ID (LOG-T01). The lines of the SNMP adapter start with `snmp.`, those of sign-ins and sessions with `auth.`. No log line ever contains a community or any other secret.

### Following one poll

Each poll has an ID. A line about one poll names it before the message:

```console
$ journalctl -u vakr-collector | grep collector.step_failed
... [collector.step_failed] vakr.collector: poll 0190a3c4-0000-7000-8000-00000000f001: snmp_stage2 ValidationError on core1; traceback, once an hour for this kind: ...
```

To see every line about that poll, copy the ID and search for it:

```console
$ journalctl -u vakr-collector | grep 'poll 0190a3c4-0000-7000-8000-00000000f001'
```

The poll's stored record and its results carry the same ID, as `poll_id` ([observations](../architecture/domain.md)). Send the ID with a bug report.

- `collector.step_failed`, `collector.sample_dropped` and `collector.bad_observation` name their poll. The first two are logged at most once an hour for each kind, so most failed polls have no line of their own.
- `collector.faults` counts the failures of many polls, so it names no poll. It names the devices.

## When the collector is degraded

The collector is **degraded** or **overloaded** when it can't do its job well, never because a device is down. Its devices then read **Unknown** where the evidence is in doubt. To find out why:

1. Run `sudo vakr check health`. Its `collector` part gives the reasons, such as `collector: degraded: 12 collector-side failures in the last 60 s (snmp_transport 12)`.
2. Open the **Health** page. It shows the reasons beside the state, the recent problems newest first (device, what failed, when), and for admins every check of `vakr check health`. Its Performance part graphs the collector's CPU and memory against the host's, from each health report (E.45).
3. Read the journal: `journalctl -u vakr-collector | grep -E 'collector\.(state|faults|step_failed)'`. A `collector.step_failed` line holds the traceback to send with a bug report.
4. Run `sudo -u vakr vakr collector once DEVICE` for one of the named devices. It names each step that failed.

| Reason | What to do |
|---|---|
| `N collector-side failures in the last 60 s (KIND N, ...)` | The kind says what failed. `snmp_transport` and `snmp_session`: the collector could not open or use its SNMP session. A step and an exception type, such as `snmp_stage2 ValidationError`: a fault in vakr; send the `collector.step_failed` line. |
| `capacity missed N polls`, `output queue full` | The collector has more work than workers. See the scheduler options in [configuration](configuration.md). |
| `event loop N s behind` | The host is too busy. Check `uptime` and the memory. |
| `spool critical`, `spool exhausted`, `telemetry database refuses writes` | See [the spool guide](spool.md). |
| `stopping` | The collector is stopping. |

## Resource limits

The unit runs as the `vakr` user with no capabilities, a read-only view of the system except `/var/lib/vakr`, at most 2 GiB of memory, 512 tasks, and 16,384 open files. That is several times what 100 devices need. The only supported way to grant the collector a raw-socket capability is the ICMP drop-in described in [ICMP](icmp.md). No other vakr unit may have it.

The defaults on this page are listed in blueprint Appendix E.27.
