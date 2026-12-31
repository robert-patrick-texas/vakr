# Configuration reference

*Generated from the option catalog (`src/vakr/defaults/options.toml`) by `vakr config defaults --markdown`. Do not edit this page by hand; a test fails when it is out of date.*

vakr reads the packaged defaults, then `/etc/vakr/config.toml`, then every `/etc/vakr/conf.d/*.toml` drop-in in name order; a later file overrides an earlier one key by key (CONF-006). Operator files hold only the settings you change (CFGM-001), so an option added by a new release takes its default below without any edit. Description keywords are the exception to replacement: entries from every file extend the packaged list.

Each operator file carries `config_version`. After a package upgrade, `vakr config upgrade` (run by `vakr self-update`) applies the release's config migrations, keeps your comments and formatting (a comment at the end of a line that it removes goes with the line), writes a timestamped backup under `/var/lib/vakr/config-backups/`, and prints a diff; `--dry-run` only shows the diff (CFGM-002, CFGM-003). The [inventory file](inventory.md#the-file-and-new-releases) and `policies.toml` carry the same number and are upgraded with the others: if one file cannot be upgraded, none is changed (CFGM-007). A file outside `/etc/vakr` is upgraded only with `--include-outside`. An unknown key is a validation error that names the file, line, and key, and suggests the closest valid key or the migration that removed it (CFGM-006).

**Edit a file with `sudo vakr config edit FILE`.** It opens a copy in your editor and saves only what the services would start with. `FILE` is `config.toml`, a drop-in (`conf.d/NAME.toml`), `inventory.toml`, `policies.toml`, or `credentials.toml` ([how it works](updates.md#editing-a-configuration-file)) (CONF-011).

Useful commands: `vakr config show-effective --sources` prints every effective value and the file and line that set it; `vakr config validate` makes the check that the services make at their start, without starting them; `vakr config new-options [--describe] [--annotate]` lists options added since the previous deployed release, by section (with `--describe`, each one's description), and can append them as comments to your files (CFGM-004); `vakr config template` prints the starter `config.toml`.

*Reload* `live` options apply on a configuration reload; `restart` options need a service restart. *Added in* names the release tag that introduced the option.

## Options

### `[profile]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`profile.name`** · **Type:** enum: compact · **Default:** `"compact"` · **Reload:** restart · **Added in:** v0.1.0<br>Deployment profile, which selects the storage backends and the sizing. Only compact exists: SQLite metadata and telemetry for about 100 devices. vakr config validate and the services refuse any other value (Appendix E.52). |

### `[node]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`node.role`** · **Type:** enum: primary \| peer · **Default:** `"primary"` · **Reload:** restart · **Added in:** v0.1.0<br>Role of this node. A primary owns inventory and policy metadata; a peer pulls metadata from node.primary_url and keeps collecting while isolated (MPOS-003). |
| **`node.position`** · **Type:** str · **Default:** `""` · **Reload:** restart · **Added in:** v0.1.0<br>Label for this node's network vantage point, shown in the UI, for example east. vakr setup sets it on first install. |
| **`node.primary_url`** · **Type:** str (url) · **Default:** `""` · **Reload:** restart · **Added in:** v0.1.0<br>HTTPS URL of the primary node, for example https://vakr-east.example.net. Required when node.role is peer; ignored on a primary. |
| **`node.peer_url`** · **Type:** str (url) · **Default:** `""` · **Reload:** restart · **Added in:** v0.4.0<br>HTTPS URL of the peer node, for example https://vakr-west.example.net. On a primary it is where the collector pulls the peer's observations from (MPOS-004); empty replicates nothing. Not used on a peer, which pulls from node.primary_url. |

### `[time]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`time.timezone`** · **Type:** str (timezone) · **Default:** `"America/New_York"` · **Reload:** restart · **Added in:** v0.1.0<br>The master time zone: the IANA zone in which vakr shows every time, the same for every user, for example Europe/Berlin. It holds for the web UI, the TUI, the command line, and the names of backup and export files. Storage, the API, JSON and CSV content, and logs stay in UTC (ADR-039). |

### `[update]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`update.repository`** · **Type:** str · **Default:** `"robert-patrick-texas/vakr"` · **Reload:** live · **Added in:** v0.1.0<br>GitHub repository (owner/name) that vakr self-update checks for releases (UPD-001). |
| **`update.channel`** · **Type:** enum: stable \| prerelease · **Default:** `"prerelease"` · **Reload:** live · **Added in:** v0.1.0<br>Release channel for self-update. prerelease also accepts release candidates and releases marked pre-release on GitHub; it is the default until MVP acceptance. |
| **`update.hold_version`** · **Type:** str · **Default:** `""` · **Reload:** live · **Added in:** v0.1.0<br>Pin the deployment to this release; timer-driven updates will not go past it (UPD-008). Empty means no hold. |
| **`update.health_settle_seconds`** · **Type:** int, >= 0, <= 600 · **Default:** `30` · **Reload:** live · **Added in:** v0.1.1<br>After installing an update, keep re-running the health check for up to this many seconds while it reports CRITICAL, so services that are still starting are not mistaken for a failed update and rolled back (UPD-006). The services that ran before may take as long again to run. 0 checks once. |

### `[network]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`network.https_proxy`** · **Type:** str (url) · **Default:** `""` · **Reload:** restart · **Added in:** v0.1.0<br>Proxy for all outbound HTTPS, such as release checks and peer replication (EGRESS-001). Empty falls back to the HTTPS_PROXY environment variable. Never put credentials here; proxy credentials come from the credential provider. |
| **`network.no_proxy`** · **Type:** list[str] · **Default:** `[]` · **Reload:** restart · **Added in:** v0.1.0<br>Hosts and domains that bypass network.https_proxy. Empty falls back to the NO_PROXY environment variable. |
| **`network.tls_strict_x509`** · **Type:** bool · **Default:** `true` · **Reload:** live · **Added in:** v0.1.0<br>Enforce the strict X.509 profile (OpenSSL VERIFY_X509_STRICT, the Python 3.13+ default) for outbound HTTPS (EGRESS-007). Set to false only when an enterprise TLS-inspection CA, or the certificates its proxy issues, cannot be reissued to meet it. False relaxes only the strict-profile rules, such as a CA's required keyUsage, critical basicConstraints, and key identifiers, lets vakr tls trust-ca install such a CA with a warning, and makes vakr check health report WARNING. It never relaxes certificate verification itself: chain signatures, validity periods, certificate purpose, and host name checks always apply. |

### `[telemetry]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`telemetry.native_retention_days`** · **Type:** int, >= 1, <= 3653 · **Default:** `30` · **Reload:** restart · **Added in:** v0.1.0<br>Days to keep full-resolution observations; older data survives only as rollups. The most is ten years. |
| **`telemetry.rollup_retention_days`** · **Type:** int, >= 1, <= 3653 · **Default:** `400` · **Reload:** restart · **Added in:** v0.1.0<br>Days to keep rollups, which back long-range graphs. The most is ten years. |
| **`telemetry.rollup_interval`** · **Type:** duration, >= 60s · **Default:** `"15m"` · **Reload:** restart · **Added in:** v0.1.0<br>Bucket width of historical rollups. |

### `[spool]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`spool.directory`** · **Type:** str · **Default:** `""` · **Reload:** restart · **Added in:** v0.2.0<br>Directory of the durable observation spool (STORE-004). Empty means spool/ under the state directory, normally /var/lib/vakr/spool. Each collector writes its own subdirectory named by its UUID. Use a disk-backed filesystem: paths under /dev/shm and /run are refused because tmpfs can never be the only durability layer (STORE-005). |
| **`spool.max_size_mib`** · **Type:** int, >= 64, <= 524288 · **Default:** `4096` · **Reload:** restart · **Added in:** v0.2.0<br>Upper bound on the spool's disk use in MiB, quarantined files included (6.4, E.24). The default holds about 36 hours of the MVP workload while the telemetry database is unavailable. Must be at least four segments. |
| **`spool.segment_size_mib`** · **Type:** int, >= 1, <= 1024 · **Default:** `64` · **Reload:** restart · **Added in:** v0.2.0<br>Size in MiB at which the spool starts a new segment file (E.8). A segment is deleted only once every record in it is stored in the telemetry database. |
| **`spool.fsync_interval`** · **Type:** duration, >= 0.1s, <= 10s · **Default:** `"1s"` · **Reload:** restart · **Added in:** v0.2.0<br>Longest time a completed observation waits for the fsync that makes it durable (group commit, E.8). An abrupt power loss can lose at most about this much telemetry, and recovery records the loss (STORE-007). |
| **`spool.fsync_records`** · **Type:** int, >= 1, <= 100000 · **Default:** `1000` · **Reload:** restart · **Added in:** v0.2.0<br>Records written before the spool fsyncs early, even if spool.fsync_interval has not elapsed (E.8). |
| **`spool.queue_capacity`** · **Type:** int, >= 100, <= 500000 · **Default:** `10000` · **Reload:** restart · **Added in:** v0.2.0<br>Observations that may wait in memory for the spool's fsync (6.4). When full, collectors wait instead of growing memory, and the wait is reported as queue saturation (QUEUE-T01). |
| **`spool.warning_pct`** · **Type:** int, >= 1, <= 99 · **Default:** `70` · **Reload:** restart · **Added in:** v0.2.0<br>Spool fill level, in percent of spool.max_size_mib, at which vakr check health reports WARNING (6.4). Must be below spool.critical_pct. |
| **`spool.critical_pct`** · **Type:** int, >= 1, <= 99 · **Default:** `85` · **Reload:** restart · **Added in:** v0.2.0<br>Spool fill level at which vakr check health reports CRITICAL capacity degradation (6.4). Must be below spool.exhausted_pct. |
| **`spool.exhausted_pct`** · **Type:** int, >= 1, <= 99 · **Default:** `95` · **Reload:** restart · **Added in:** v0.2.0<br>Spool fill level at which the collector stops scheduling new normal polling instead of losing observations (6.4). Targets not polled are unknown, never down. The space above it absorbs observations already in flight. |
| **`spool.ingest_interval`** · **Type:** duration, >= 1s, <= 300s · **Default:** `"10s"` · **Reload:** restart · **Added in:** v0.2.0<br>How often ingestion writes spooled observations to the telemetry database in one batch (STORE-011, E.21). While at least spool.ingest_max_rows observations wait, batches are written back to back. |
| **`spool.ingest_max_rows`** · **Type:** int, >= 1, <= 50000 · **Default:** `50000` · **Reload:** restart · **Added in:** v0.2.0<br>Most observations in one telemetry write (STORE-011, E.19). The telemetry backend's own limit applies when it is lower. |

### `[interface_classification]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`interface_classification.use_default_keywords`** · **Type:** bool · **Default:** `true` · **Reload:** live · **Added in:** v0.1.0<br>Include the packaged description keywords (ISP, WAN, UPLINK). Set to false to make the operator's keywords replace them instead of extending them (Appendix E.15). |
| **`interface_classification.keywords`** · **Type:** list[table] · **Default:** 3 entries, listed below · **Reload:** live · **Added in:** v0.1.0<br>Interface description (ifAlias) keywords that classify interfaces (META-012). Matching is case-insensitive on whole tokens. Entries from every operator file extend the packaged list. |

#### `[[interface_classification.keywords]]`

| Field | Type | Presence | Description |
|---|---|---|---|
| `keyword` | str (pattern) | required | One word of letters and digits, matched case-insensitively against whole description tokens; prefix exact: to match case, or re: for a bounded regular expression that must match one whole token (POLICY-005). |
| `tag` | str | required | Tag applied to interfaces whose description contains the keyword. |
| `interest` | enum: primary \| secondary | optional | Tier to give: primary or secondary (META-011). Only a mark on the interface gives high. Omit it to give none. |
| `wan_circuit` | bool | default false | List matching Primary interfaces with the WAN circuits, above other Primary ones. The WAN page shows only interfaces marked there. |
| `sticky` | bool | default false | List matching interfaces first in their rank (Appendix E.42). |

Packaged entries:

| keyword | tag | interest | wan_circuit | sticky |
|---|---|---|---|---|
| `"ISP"` | `"isp"` | `"primary"` | `true` | `false` |
| `"WAN"` | `"wan"` | `"primary"` | `true` | `false` |
| `"UPLINK"` | `"uplink"` | `"primary"` | `false` | `false` |

### `[polling]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`polling.default_interval`** · **Type:** duration, >= 30s, <= 3600s · **Default:** `"60s"` · **Reload:** live · **Added in:** v0.2.0<br>Poll interval for devices without their own interval (SCHED-010). Each poll is anchored to its intended slot, not to when the previous poll finished. The range matches the policy limits of Appendix E.18. |
| **`polling.reachability_strategy`** · **Type:** enum: icmp_gated \| snmp_fallback \| icmp_only \| snmp_only · **Default:** `"icmp_gated"` · **Reload:** live · **Added in:** v0.2.0<br>How ICMP gates SNMP for devices without their own strategy (ICMP-006 to ICMP-014). icmp_gated skips SNMP after 0 or 1 of 5 replies; snmp_fallback then makes one low-cost Stage 1 attempt; icmp_only never uses SNMP; snmp_only never pings. |

### `[freshness]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`freshness.stale_multiplier`** · **Type:** float, >= 1, <= 10 · **Default:** `2.5` · **Reload:** restart · **Added in:** v0.17.0<br>Data is stale when its age exceeds the larger of this multiple of the poll interval and the interval plus freshness.min_margin (TIME-006, Appendix E.3). The default 2.5 lets one late or missed poll pass; two make the data stale. Every view, the status, and the collector's health use this one rule. vakr-api reads it when it starts; each command reads it when it runs. |
| **`freshness.min_margin`** · **Type:** duration, >= 0s, <= 600s · **Default:** `"30s"` · **Reload:** restart · **Added in:** v0.17.0<br>Smallest margin over one poll interval before data is stale (TIME-006, Appendix E.3). At the 60 s interval the multiplier decides: 150 s. |

### `[lifecycle]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`lifecycle.stale_after`** · **Type:** duration, >= 86400s, <= 31536000s · **Default:** `"10d"` · **Reload:** restart · **Added in:** v0.17.0<br>How long an interface stays inactive before it becomes stale; a stale interface gets status checks only at the discovery cadence (LIFE-003, LIFE-004, Appendix E.6). |

### `[scheduler]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`scheduler.collector_name`** · **Type:** str · **Default:** `""` · **Reload:** restart · **Added in:** v0.2.0<br>Name of this collector; the hostname phase is hashed from it (SCHED-001, Appendix E.11). Empty means the host's short name, lower-cased, without its DNS suffix. Changing it moves every device's poll time. |
| **`scheduler.phase`** · **Type:** enum: hostname \| fixed · **Default:** `"hostname"` · **Reload:** restart · **Added in:** v0.2.0<br>Where this collector's polling cycle starts within each interval (SCHED-002 to SCHED-004). hostname derives it from scheduler.collector_name, so two collectors watching the same devices do not probe them at the same instant; fixed uses scheduler.fixed_phase. |
| **`scheduler.fixed_phase`** · **Type:** duration, >= 0s, <= 3600s · **Default:** `"0s"` · **Reload:** restart · **Added in:** v0.2.0<br>Cycle start offset when scheduler.phase is fixed (SCHED-004), taken modulo each device's interval. |
| **`scheduler.device_order`** · **Type:** enum: common \| hashed · **Default:** `"common"` · **Reload:** restart · **Added in:** v0.2.0<br>How devices are placed after the phase (SCHED-005, SCHED-006). common hashes the device UUID, so every collector visits devices in the same relative order; hashed also hashes the collector name, giving each collector its own order. Hashing spreads polls across the interval; it does not guarantee that two devices never start together (SCHED-007). |
| **`scheduler.workers`** · **Type:** int, >= 1, <= 1000 · **Default:** `32` · **Reload:** restart · **Added in:** v0.2.0<br>Polls that may run at once (SCHED-016). The MVP workload needs about 5 on average. When every worker is busy, a due poll waits up to scheduler.max_start_delay and is then recorded as not attempted, which shows as unknown, never as a device outage (SCHED-017). |
| **`scheduler.queue_capacity`** · **Type:** int, >= 16, <= 100000 · **Default:** `1000` · **Reload:** restart · **Added in:** v0.2.0<br>Finished poll records held between the scheduler and the spool (section 6.4), about 10 minutes of polls at the MVP workload. When it is full, polling slows and the collector reports itself overloaded; records are never dropped. |
| **`scheduler.late_after`** · **Type:** duration, >= 1s, <= 300s · **Default:** `"5s"` · **Reload:** restart · **Added in:** v0.2.0<br>A poll that starts more than this after its slot counts as late in health metrics (section 4.2 asks for 99% within about 5s). Must not exceed scheduler.max_start_delay. |
| **`scheduler.max_start_delay`** · **Type:** duration, >= 1s, <= 600s · **Default:** `"30s"` · **Reload:** restart · **Added in:** v0.2.0<br>A due poll that cannot start within this time, because every worker is busy or the collector stalled, is recorded as not attempted instead of running late (SCHED-017). A device still being polled at its next slot gets that slot recorded as missed (overrun) at once (SCHED-012). |
| **`scheduler.poll_deadline`** · **Type:** duration, >= 5s, <= 3600s · **Default:** `"90s"` · **Reload:** restart · **Added in:** v0.2.0<br>A poll still running after this long is stopped. Steps that already finished keep their results, and the poll is recorded as partial or failed. At the 60s default interval a hung poll costs at most one missed slot. |
| **`scheduler.shutdown_grace`** · **Type:** duration, >= 0s, <= 60s · **Default:** `"15s"` · **Reload:** restart · **Added in:** v0.2.0<br>On shutdown, how long running polls get to finish before they are cancelled; every cancelled poll is still recorded, with the results of its finished steps (section 16.4). The rest of the stop is planned for 45s more, and systemd kills the collector when its stop takes longer than 120s, so the grace is at most 60s (Appendix E.27). |

### `[icmp]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`icmp.probes`** · **Type:** int, >= 2, <= 5 · **Default:** `5` · **Reload:** live · **Added in:** v0.2.0<br>ICMP Echo probes sent to each device per reachability cycle (ICMP-001). At least 2: under the default icmp_gated strategy SNMP runs only after two replies, and a single probe can never show a device as reachable (Appendix E.17). At most 5, the per-probe RTT columns of Compact storage (ADR-021). |
| **`icmp.spacing`** · **Type:** duration, >= 0.02s, <= 5s · **Default:** `"200ms"` · **Reload:** live · **Added in:** v0.2.0<br>Time between the starts of consecutive probes to one device (ICMP-002). Probes go out on a fixed schedule from the start of the cycle, so a late probe does not delay the next one. |
| **`icmp.timeout`** · **Type:** duration, >= 0.1s, <= 5s · **Default:** `"1s"` · **Reload:** live · **Added in:** v0.2.0<br>How long to wait for each probe's reply before counting that probe as lost (Appendix E.9). With the defaults a cycle finishes within about 2 seconds. |
| **`icmp.impaired_loss_percent`** · **Type:** float, >= 1, <= 100 · **Default:** `40.0` · **Reload:** live · **Added in:** v0.2.0<br>Packet loss, in percent of the probes sent, at or above which a device that still answers is shown as impaired instead of reachable (Appendix E.1). The default 40 tolerates one lost probe in five, which Control Plane Policing causes routinely. |
| **`icmp.impaired_rtt_ms`** · **Type:** float, >= 0, <= 5000 · **Default:** `0.0` · **Reload:** live · **Added in:** v0.2.0<br>Median round-trip time, in milliseconds, above which a device is shown as impaired (Appendix E.1). 0, the default, turns the latency check off. |
| **`icmp.max_in_flight`** · **Type:** int, >= 16, <= 16384 · **Default:** `1024` · **Reload:** restart · **Added in:** v0.2.0<br>Most ICMP probes the collector waits on at once, across all devices (Appendix E.22). A probe that cannot be sent in time is recorded as collector overload, never as packet loss. 1,024 is about twice what 100 unreachable devices need. |

### `[snmp]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`snmp.port`** · **Type:** int, >= 1, <= 65535 · **Default:** `161` · **Reload:** live · **Added in:** v0.2.0<br>UDP port of SNMP agents (SNMP-016). A credential's own port wins for the devices that name it (Appendix E.51). |
| **`snmp.source_ipv4`** · **Type:** str (ipv4) · **Default:** `""` · **Reload:** live · **Added in:** v0.17.0<br>IPv4 address this collector sends SNMP requests from, for an IPv4 target (SNMP-016, Appendix E.51). Each position sets its own. Empty: the kernel chooses. A DNS name with no address family then resolves in IPv4. vakr snmp --source wins for one command. |
| **`snmp.source_ipv6`** · **Type:** str (ipv6) · **Default:** `""` · **Reload:** live · **Added in:** v0.17.0<br>IPv6 address this collector sends SNMP requests from, for an IPv6 target (SNMP-016, Appendix E.51). Each position sets its own. Empty: the kernel chooses. A DNS name with no address family resolves in IPv6 when only this one is set. |
| **`snmp.timeout`** · **Type:** duration, >= 1s, <= 30s · **Default:** `"2s"` · **Reload:** live · **Added in:** v0.2.0<br>How long to wait for each SNMP answer before the attempt counts as unanswered (SNMP-011, Appendix E.9). |
| **`snmp.retries`** · **Type:** int, >= 0, <= 5 · **Default:** `1` · **Reload:** live · **Added in:** v0.2.0<br>Complete new attempts after an unanswered SNMP request. Each retry is counted and flagged in the poll's quality (SNMP-018). |
| **`snmp.max_varbinds`** · **Type:** int, >= 5, <= 100 · **Default:** `30` · **Reload:** live · **Added in:** v0.2.0<br>Varbinds per SNMP request at the start of each session. After a tooBig answer vakr halves it, down to 5, for the rest of the session (SNMP-017, Appendix E.4). |
| **`snmp.max_repetitions`** · **Type:** int, >= 1, <= 100 · **Default:** `25` · **Reload:** live · **Added in:** v0.2.0<br>Most rows one GETBULK of a discovery walk asks for (Appendix E.9). It never exceeds snmp.max_varbinds, nor what fits in snmp.mtu. |
| **`snmp.max_walk_rows`** · **Type:** int, >= 100, <= 100000 · **Default:** `10000` · **Reload:** live · **Added in:** v0.2.0<br>Most rows one discovery walk of a table column may return. A walk that reaches it stops, keeps the rows it has, and marks the table partial (Appendix E.23). |
| **`snmp.mtu`** · **Type:** int, >= 1280, <= 9000 · **Default:** `1400` · **Reload:** live · **Added in:** v0.24.0<br>Largest IP packet, in bytes, that SNMP may need on the way to a device (SNMP-017, Appendix E.74). vakr asks for no more values than should fit in one packet of this size, because a firewall or an IPsec tunnel may drop the parts of a larger answer. Set it to the smallest MTU between this collector and its devices. |
| **`snmp.rediscovery_interval`** · **Type:** duration, >= 30s, <= 2592000s · **Default:** `"24h"` · **Reload:** live · **Added in:** v0.2.0<br>How often each device is rediscovered (DISC-002). Policy rules and devices can override it within 30s to 30d (Appendix E.18). |
| **`snmp.capability_reprobe_interval`** · **Type:** duration, >= 3600s, <= 7776000s · **Default:** `"7d"` · **Reload:** live · **Added in:** v0.2.0<br>How long vakr trusts a learned counter limitation, such as an interface without 64-bit counters, before asking for the missing counters again (DISC-009, Appendix E.9). |

### `[tui]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`tui.refresh_interval`** · **Type:** duration, >= 2s, <= 600s · **Default:** `"10s"` · **Reload:** restart · **Added in:** v0.2.0<br>How often vakr tui reads current state again (13.1, Appendix E.29). vakr tui --refresh overrides it. At the 60s default poll interval, 10s shows a new poll within a few seconds and keeps database reads trivial. |

### `[inventory]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`inventory.file`** · **Type:** str · **Default:** `""` · **Reload:** live · **Added in:** v0.2.0<br>File holding file-managed devices, sites, and interface annotations (META-008, META-010). Empty means inventory.toml in the configuration directory, normally /etc/vakr/inventory.toml. Apply changes with vakr inventory plan and vakr inventory apply. |

### `[inventory.source]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`inventory.source.kind`** · **Type:** enum:  \| hirdir · **Default:** `""` · **Reload:** restart · **Added in:** v0.9.0<br>Where vakr takes its inventory from (META-017, Appendix E.43). Empty: vakr works alone, and admins keep the inventory. hirdir: regions, sites, devices and circuits come from the bundle that hirdir writes for vakr, and nothing else adds one. Pull it with vakr inventory pull, look at vakr inventory plan, and apply it with vakr inventory apply. The commands read this option each time they run; vakr-api reads it when it starts. |
| **`inventory.source.bundle`** · **Type:** str · **Default:** `""` · **Reload:** live · **Added in:** v0.9.0<br>Where the bundle is: an absolute path that the vakr user can read and that is not under /tmp or /var/tmp, which the timer does not see; or an https:// address, for example https://hirdir.example.net/api/v1/exports/netops?audience=vakr. A redirect is not followed. |
| **`inventory.source.audience`** · **Type:** str · **Default:** `"vakr"` · **Reload:** live · **Added in:** v0.9.0<br>The short name that vakr has among hirdir's external systems. A bundle written for another name is refused. |
| **`inventory.source.token`** · **Type:** str · **Default:** `""` · **Reload:** live · **Added in:** v0.9.0<br>For an https:// bundle: the name of hirdir's token in [secrets] of credentials.toml, never the token itself. Its account in hirdir needs View-only. |
| **`inventory.source.address`** · **Type:** str · **Default:** `""` · **Reload:** restart · **Added in:** v0.9.0<br>hirdir's own https:// address, for example https://hirdir.example.net. The web UI and each refused edit then link to the record in hirdir, and the report goes there. Empty: neither. vakr-api reads this option when it starts. |
| **`inventory.source.report_token`** · **Type:** str · **Default:** `""` · **Reload:** live · **Added in:** v0.9.0<br>For the report to hirdir of what vakr sees of each device (META-023): the name of hirdir's token in [secrets] of credentials.toml, never the token itself. Its account in hirdir needs the Inventory role. vakr inventory sync, which vakr-inventory.timer runs every hour, sends the report, and so does vakr inventory report. It needs inventory.source.address. Empty: no report. |
| **`inventory.source.default_credential`** · **Type:** str · **Default:** `""` · **Reload:** live · **Added in:** v0.9.0<br>Name of the SNMP credential that a new device from hirdir gets. hirdir never sends one. Empty: vakr only pings a new device until an admin names a credential, and the plan says so. |
| **`inventory.source.apply`** · **Type:** enum: review \| auto · **Default:** `"review"` · **Reload:** live · **Added in:** v0.9.0<br>Who applies a plan of hirdir's changes (META-022, Appendix E.43). review: a person runs vakr inventory apply. auto: vakr inventory sync, which vakr-inventory.timer runs every hour, applies it too, once a person has applied a plan on this node. auto needs a list in security.allowed_target_cidrs. |
| **`inventory.source.auto_stop_percent`** · **Type:** int, >= 1, <= 100 · **Default:** `10` · **Reload:** live · **Added in:** v0.9.0<br>A plan that would stop more than one device, and more than this share of hirdir's devices that vakr polls, waits for a person. With auto, vakr check health then warns. By hand, vakr inventory apply asks first. 100 never waits. |

### `[security]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`security.allowed_target_cidrs`** · **Type:** list[str] · **Default:** `[]` · **Reload:** live · **Added in:** v0.2.0<br>Networks, in CIDR form, that every poll target must fall in (15.5, SEC-015). Empty allows any unicast address but loopback, which security.allow_loopback_targets allows. Multicast, unspecified, and broadcast addresses are always refused. |
| **`security.denied_target_addresses`** · **Type:** list[str] · **Default:** `["169.254.169.254/32", "fd00:ec2::254/128", "100.100.100.200/32"]` · **Reload:** live · **Added in:** v0.2.0<br>Addresses or CIDR networks that are never polled (15.5, SEC-015). The defaults are the cloud metadata services, which answer anyone on the host. Setting this list replaces the defaults. |
| **`security.allow_loopback_targets`** · **Type:** bool · **Default:** `false` · **Reload:** live · **Added in:** v0.17.0<br>Allow loopback addresses (127.0.0.0/8, ::1) as poll targets, for a lab or a test (SEC-015, Appendix E.51). Off, a loopback address is refused in the inventory, and each poll checks the address it sends to, a resolved name's too. The allow and deny lists still apply. |

### `[auth]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`auth.session_idle_timeout`** · **Type:** duration, >= 300s, <= 86400s · **Default:** `"30m"` · **Reload:** restart · **Added in:** v0.3.0<br>A signed-in session ends after this long without a request (SEC-010, Appendix E.12). Must not exceed auth.session_lifetime. Use is recorded at most once a minute, so a session can end up to a minute earlier, never later. |
| **`auth.session_lifetime`** · **Type:** duration, >= 600s, <= 604800s · **Default:** `"12h"` · **Reload:** restart · **Added in:** v0.3.0<br>A signed-in session ends this long after login however active it is, and the user signs in again (absolute expiry, SEC-010, Appendix E.12). |
| **`auth.kiosk_token_lifetime`** · **Type:** duration, >= 86400s, <= 31536000s · **Default:** `"30d"` · **Reload:** restart · **Added in:** v0.3.0<br>How long a kiosk token for an unattended display stays valid after an admin creates it (Appendix E.12). Kiosk tokens have the viewer role and no idle expiry. |
| **`auth.login_throttle_after`** · **Type:** int, >= 1, <= 100 · **Default:** `5` · **Reload:** restart · **Added in:** v0.3.0<br>From this many consecutive failed logins for one account from one address, each failure is answered after a delay and the next attempt must wait as long: 1 s, doubling with each further failure, up to auth.login_throttle_max_delay (SEC-012, Appendix E.12). A successful login clears the count. |
| **`auth.login_throttle_max_delay`** · **Type:** duration, >= 1s, <= 300s · **Default:** `"30s"` · **Reload:** restart · **Added in:** v0.3.0<br>Longest delay before the next login attempt for one account from one address (SEC-012, Appendix E.12). |
| **`auth.login_failure_reset`** · **Type:** duration, >= 60s, <= 86400s · **Default:** `"15m"` · **Reload:** restart · **Added in:** v0.3.0<br>A run of failed logins with no new failure for this long is forgotten, and the next failure counts from one again (SEC-012, Appendix E.12). |
| **`auth.password_min_length`** · **Type:** int, >= 8, <= 128 · **Default:** `15` · **Reload:** restart · **Added in:** v0.3.0<br>Fewest characters a new password may have (NIST SP 800-63B for a single-factor password, Appendix E.12). Existing passwords keep working; the rule applies when one is set. |

### `[api]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`api.listen_address`** · **Type:** str · **Default:** `"127.0.0.1"` · **Reload:** restart · **Added in:** v0.3.0<br>IP address the HTTP listener binds. The default, loopback, serves only a reverse proxy on the same host, which terminates TLS (SEC-013, docs/operations/web-access.md). vakr itself serves plain HTTP. Empty turns the TCP listener off and leaves only the local socket. |
| **`api.port`** · **Type:** int, >= 1, <= 65535 · **Default:** `8080` · **Reload:** restart · **Added in:** v0.3.0<br>TCP port of the HTTP listener on api.listen_address. |
| **`api.socket_path`** · **Type:** str · **Default:** `""` · **Reload:** restart · **Added in:** v0.3.0<br>Unix socket for vakr tui and the CLI on this node. Empty means /run/vakr/api.sock. Each connection gets the role of the connecting account (SO_PEERCRED): root and members of vakr-admin are admins, members of vakr are operators (they view and set a device's state), members of vakr-view are viewers (read-only), and everyone else is refused (Appendix E.12, E.45). |
| **`api.trusted_proxies`** · **Type:** list[str] · **Default:** `[]` · **Reload:** restart · **Added in:** v0.3.0<br>Addresses or CIDR networks of reverse proxies whose Forwarded, X-Forwarded-For, and X-Forwarded-Proto headers vakr believes (SEC-013). Empty believes nobody: the client is the connecting address and the scheme is plain HTTP. With nginx on the same host, set ["127.0.0.1/32", "::1/128"]. |
| **`api.max_body_bytes`** · **Type:** int, >= 1024, <= 524288 · **Default:** `65536` · **Reload:** restart · **Added in:** v0.3.0<br>Largest request body vakr-api accepts, in bytes. A larger request is answered 413 without reading the rest (SEC-019). Every API v1 request body is a small JSON object. |

### `[rates]`

| Option · Type · Default · Reload · Added in · Description |
|---|
| **`rates.max_gap_intervals`** · **Type:** float, >= 2, <= 20 · **Default:** `5.0` · **Reload:** live · **Added in:** v0.2.0<br>Longest gap between two counter samples, in effective polling intervals, across which a rate is still derived (Appendix E.4). A longer gap leaves the rate unavailable with BASELINE_GAP instead of averaging over the outage (RATE-003). 32-bit counters are further limited to half their wrap time at line rate. |
| **`rates.plausibility_factor`** · **Type:** float, >= 1, <= 10 · **Default:** `1.1` · **Reload:** live · **Added in:** v0.2.0<br>A derived rate above this multiple of what the port can carry (its capacity override, else its reported speed) is kept and flagged RATE_EXCEEDS_CAPACITY, never clipped (RATE-009, Appendix E.4). |
