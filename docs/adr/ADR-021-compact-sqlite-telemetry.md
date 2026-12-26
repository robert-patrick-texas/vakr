# ADR-021: Compact profile SQLite telemetry layout

| Field | Value |
|---|---|
| Status | Accepted on benchmark evidence; owner sign-off pending. Amended at merge: rollup p95 is nearest-rank (amendment 1). Amended by the M2 adapter: key, rollup rows and precision, retention, details (amendments 2-5; the owner approved amendment 3's float32 rollups on 2026-10-20). Amended by the M4 rollup job: what the rows cannot hold yet (amendment 6). Amended by the M4 rankings: telemetry schema 2, the ranking projection (amendment 7) |
| Date | 2026-10-20 |
| Decides | Physical layout of Compact-profile telemetry in SQLite: tables, keys, partitions, PRAGMAs, batching, idempotency, rollups, retention |
| Requirements | Blueprint 5.1, 5.3, 10.1-10.6, 27.2-27.5, Appendix E.8 and E.10; STORE-009, STORE-010, STORE-011, RET-001..RET-009, DASH-003, DASH-004, STATE-001..STATE-004, MVP-ACC-05 |
| Evidence | [Benchmark report](../performance/adr021-compact-sqlite-benchmark.md), scripts in [`tests/performance/sqlite_compact/`](../../tests/performance/sqlite_compact/__init__.py) |

## Context

The Compact profile keeps 30 days of native one-minute telemetry and 15-minute rollups through day 400 in SQLite (blueprint 5.1). With two positions, each node stores its own and its peer's observations (27.5), so one node holds 3,200 interface series, 200 ICMP series and 200 SNMP device series at 60-second intervals: 3,600 rows a minute, 5.18 million a day. The planning estimate in 27.3 was 22-42 GB per node at 80-150 bytes per row, to be replaced by measured values. Blueprint 5.1 already expected one table set per UTC day for native data and per month for rollups, pending this benchmark.

The benchmark compared:

* **A**: one rowid table per observation type, with a unique secondary index on `(series_key, collector_key, ts_us)`.
* **B**: one `WITHOUT ROWID` table per type, clustered on that key, with integer surrogate keys from dictionary tables.
* **C**: B split into one table set per UTC day (native) and per UTC month (rollups), with retention by `DROP TABLE`.
* **C+H**: C plus a small, time-ordered staging ("hot") table per type that absorbs the 10-second commits and is drained into the day tables every 15 minutes. This candidate was added because C showed a problem: see Rationale.
* **C′** (one file per day, attached on demand) was not built: C+H removed the problem C showed, and the bundled SQLite allows only 10 attached databases (see Alternatives).

## Decision

Use **layout C+H** in one telemetry database file, separate from the metadata database.

### Tables and keys

* **Dictionaries.** `dict_collector`, `dict_device` and `dict_interface` map 16-byte UUIDs to `INTEGER PRIMARY KEY` surrogates. The keys are node-local and never reused; replication and the API carry UUIDs, never keys. `dict_interface.device_key` records ownership, so device-scoped queries need no metadata join.
* **Vocabularies.** Shared enums from `vakr.domain.enums` are stored as 1-based integer codes. `vocab_code (vocab, value, code)` records the mapping, so the file explains itself. Codes are append-only, like `Quality` bit positions.
* **Native, one set per UTC day:** `obs_iface_dYYYYMMDD`, `obs_icmp_dYYYYMMDD`, `obs_snmp_dYYYYMMDD`. These are `WITHOUT ROWID, STRICT` tables with `PRIMARY KEY (series_key, collector_key, ts_us)`, where `series_key` is `interface_key` or `device_key`. Columns are exactly blueprint 10.1-10.3; the observation UUID is a 16-byte `BLOB`, stored but not indexed.
* **Staging, one per type:** `obs_iface_hot`, `obs_icmp_hot`, `obs_snmp_hot`. These have the same columns but `PRIMARY KEY (ts_us, series_key, collector_key)`, so inserts append at the right edge of the B-tree. `hot_state.boundary_us` holds the boundary.
* **Rollups, one set per UTC month:** `roll_iface_15m_mYYYYMM` and `roll_icmp_15m_mYYYYMM`. These are `WITHOUT ROWID, STRICT` with `PRIMARY KEY (series_key, collector_key, bucket_start_us)`. The bucket end is `bucket_start_us + 900 s`, because each table has one width.
* **Catalog:** `partition_catalog (table_name, kind, start_us, end_us, state)` lists every day and month table. Queries resolve tables from it and never parse `sqlite_schema`.

Recommended DDL (one day and one month shown; the adapter substitutes the date):

```sql
CREATE TABLE dict_collector (collector_key INTEGER PRIMARY KEY, collector_uuid BLOB NOT NULL UNIQUE) STRICT;
CREATE TABLE dict_device (device_key INTEGER PRIMARY KEY, device_uuid BLOB NOT NULL UNIQUE) STRICT;
CREATE TABLE dict_interface (interface_key INTEGER PRIMARY KEY, interface_uuid BLOB NOT NULL UNIQUE,
  device_key INTEGER NOT NULL REFERENCES dict_device (device_key)) STRICT;
CREATE INDEX dict_interface_device ON dict_interface (device_key);
CREATE TABLE vocab_code (vocab TEXT NOT NULL, value TEXT NOT NULL, code INTEGER NOT NULL,
  PRIMARY KEY (vocab, value), UNIQUE (vocab, code)) WITHOUT ROWID, STRICT;
CREATE TABLE partition_catalog (table_name TEXT PRIMARY KEY, kind TEXT NOT NULL,
  start_us INTEGER NOT NULL, end_us INTEGER NOT NULL, state TEXT NOT NULL DEFAULT 'open') WITHOUT ROWID, STRICT;
CREATE TABLE hot_state (name TEXT PRIMARY KEY, value INTEGER NOT NULL) WITHOUT ROWID, STRICT;

CREATE TABLE obs_iface_d20260901 (
  interface_key INTEGER NOT NULL, collector_key INTEGER NOT NULL, ts_us INTEGER NOT NULL,
  observation_uuid BLOB NOT NULL, poll_uuid BLOB NOT NULL, device_key INTEGER NOT NULL,
  ifindex_observed INTEGER, admin_status INTEGER, oper_status INTEGER,
  in_octets INTEGER, out_octets INTEGER, in_packets INTEGER, out_packets INTEGER,
  in_errors INTEGER, out_errors INTEGER,
  in_bps REAL, out_bps REAL, in_pps REAL, out_pps REAL,
  in_error_delta INTEGER, out_error_delta INTEGER, in_error_rate REAL, out_error_rate REAL,
  sample_elapsed_us INTEGER, counter_family INTEGER, counter_discontinuity_ticks INTEGER,
  baseline_state INTEGER NOT NULL, quality_flags INTEGER NOT NULL,
  PRIMARY KEY (interface_key, collector_key, ts_us)
) WITHOUT ROWID, STRICT;

CREATE TABLE obs_icmp_d20260901 (
  device_key INTEGER NOT NULL, collector_key INTEGER NOT NULL, ts_us INTEGER NOT NULL,
  observation_uuid BLOB NOT NULL, poll_uuid BLOB NOT NULL,
  address_family INTEGER NOT NULL, source_address BLOB, target_address BLOB NOT NULL,
  rtt_1_us INTEGER NOT NULL, rtt_2_us INTEGER NOT NULL, rtt_3_us INTEGER NOT NULL,
  rtt_4_us INTEGER NOT NULL, rtt_5_us INTEGER NOT NULL,          -- -1 = no reply
  sent_count INTEGER NOT NULL, received_count INTEGER NOT NULL, lost_count INTEGER NOT NULL,
  loss_percent REAL NOT NULL,
  min_rtt_us INTEGER, avg_rtt_us INTEGER, median_rtt_us INTEGER, max_rtt_us INTEGER, jitter_us INTEGER,
  state INTEGER NOT NULL, quality_flags INTEGER NOT NULL,
  PRIMARY KEY (device_key, collector_key, ts_us)
) WITHOUT ROWID, STRICT;

CREATE TABLE obs_snmp_d20260901 (
  device_key INTEGER NOT NULL, collector_key INTEGER NOT NULL, ts_us INTEGER NOT NULL,
  observation_uuid BLOB NOT NULL, poll_uuid BLOB NOT NULL,
  snmp_version INTEGER NOT NULL, request_count INTEGER NOT NULL, response_count INTEGER NOT NULL,
  timeout_count INTEGER NOT NULL, retry_count INTEGER NOT NULL, elapsed_ms INTEGER,
  sys_uptime_ticks INTEGER, uptime_continuity INTEGER NOT NULL, availability_state INTEGER NOT NULL,
  error_code TEXT, quality_flags INTEGER NOT NULL,
  PRIMARY KEY (device_key, collector_key, ts_us)
) WITHOUT ROWID, STRICT;

-- Staging: same columns as the day table, time-first key. Likewise obs_icmp_hot, obs_snmp_hot.
CREATE TABLE obs_iface_hot (<columns of obs_iface_d…>, PRIMARY KEY (ts_us, interface_key, collector_key))
  WITHOUT ROWID, STRICT;

CREATE TABLE roll_iface_15m_m202609 (
  interface_key INTEGER NOT NULL, collector_key INTEGER NOT NULL, bucket_start_us INTEGER NOT NULL,
  device_key INTEGER NOT NULL,
  sample_count INTEGER NOT NULL, expected_count INTEGER NOT NULL,
  valid_count INTEGER NOT NULL, available_count INTEGER NOT NULL,
  in_bps_max REAL, in_bps_p95 REAL, in_bps_avg REAL, out_bps_max REAL, out_bps_p95 REAL, out_bps_avg REAL,
  in_error_sum INTEGER, out_error_sum INTEGER,
  flagged_count INTEGER NOT NULL, quality_any INTEGER NOT NULL,
  PRIMARY KEY (interface_key, collector_key, bucket_start_us)
) WITHOUT ROWID, STRICT;

CREATE TABLE roll_icmp_15m_m202609 (
  device_key INTEGER NOT NULL, collector_key INTEGER NOT NULL, bucket_start_us INTEGER NOT NULL,
  sample_count INTEGER NOT NULL, expected_count INTEGER NOT NULL,
  sent_sum INTEGER NOT NULL, received_sum INTEGER NOT NULL, lost_sum INTEGER NOT NULL,
  rtt_min_us INTEGER, rtt_median_us INTEGER, rtt_p95_us INTEGER, rtt_max_us INTEGER,
  jitter_max_us INTEGER, jitter_p95_us INTEGER,
  snmp_ok_count INTEGER NOT NULL, snmp_fail_count INTEGER NOT NULL, restart_count INTEGER NOT NULL,
  quality_any INTEGER NOT NULL,
  PRIMARY KEY (device_key, collector_key, bucket_start_us)
) WITHOUT ROWID, STRICT;
```

Column notes for the adapter:

* `ts_us` is Unix microseconds UTC.
* SQLite `INTEGER` is signed 64-bit, so HC counters at or above 2^63 must be stored as `value - 2**64` and converted back on read. Python's `sqlite3` raises `OverflowError` otherwise.
* Missing values are `NULL`, never 0. `NULL` costs one header byte.
* Rollup bit rates are rounded to whole bits per second. SQLite then stores an integral `REAL` as a 3-6 byte integer, which cut rollup rows from 102 to 73 bytes. Rounding native rates is an open question (see Risks).
* ICMP loss in rollups is derived from `sent_sum` and `lost_sum`, never stored as a percentage (RET-008).

### PRAGMAs

| Setting | Value | Why |
|---|---|---|
| `page_size` | 4096 (the default) | 8 KiB saved 5-6% of space but cut C+H ingest throughput by 13% and wrote more bytes per hour. |
| `journal_mode` | `WAL` | Readers never block the writer (5.3). |
| `synchronous` | `FULL` | A commit is durable before the spool is acknowledged (STORE-010). It costs about 5 ms per commit, which is 0.05% of writer time at six commits a minute. With `NORMAL`, a power cut could undo commits the spool had already released. |
| `wal_autocheckpoint` | 1000 (the default) | With staging, a 10-second commit writes tens of pages, so checkpoints are small. 10,000 pages measured 21% faster with 8% fewer bytes written in a sweep: an optional tuning, not needed for any criterion. |
| `journal_size_limit` | 67108864 (64 MiB) | Caps the WAL left after any checkpoint reset. The post-move `TRUNCATE` empties it anyway. |
| `cache_size` | -65536 (64 MiB) per connection | Holds the staging table and the day table's leaf pages; every run used it. |
| `auto_vacuum` | `NONE` | Dropped day tables go to the freelist and the next day reuses them, so the file stops growing at steady state. |
| `foreign_keys` | `ON` | Blueprint 5.3. |
| `busy_timeout` | 5000 | Blueprint 5.3. The single writer rarely waits. |
| `temp_store` | `MEMORY` | Sorting for rollups and rankings stays off disk. |

### Writing, batching and durability

* One writer thread owns the connection (5.3). It flushes one transaction (`BEGIN IMMEDIATE` … `COMMIT`) every **10 seconds** (STORE-011's 5-10 s; TEST-005's under-10-second observation-to-query latency). At this workload a flush is about 600 rows.
* A row goes to staging when `ts_us >= boundary`; otherwise it goes straight to its day table, which is the path for late rows such as a peer's backfill.
* Every **15 minutes** the writer moves rows with `ts_us < now - 2 min` from staging into their day tables. It inserts them in key order, deletes them from staging, and advances `boundary_us`, all in one transaction. Only the mover moves the boundary, so a row is in staging exactly when `ts_us >= boundary_us`. Readers never see a row twice or not at all, and a replayed row always meets its earlier copy in the same table. Since Appendix E.69 a move goes in steps of at most 5 minutes of results, and each step is one such transaction.
* Straight after each move, the writer runs `PRAGMA wal_checkpoint(TRUNCATE)`. Without it, two readers querying back to back kept every automatic (passive) checkpoint from resetting the WAL, which grew to 1.19 GB in 60 seconds of full-speed ingest. `journal_size_limit` applies only when the WAL resets, so it could not help. With the truncating checkpoint the WAL peaked at 14 MB. The checkpoint took 309 ms (p50) and 402 ms (max) once every 15 minutes and never reported busy, so readers were never starved.
* The spool is acknowledged only after `COMMIT` returns (STORE-010).

### Idempotency (STORE-009)

Use the natural primary key `(series_key, collector_key, ts_us)` with `INSERT OR IGNORE`, and keep the observation UUID unindexed:

* The key is needed anyway for clustering, so deduplication costs nothing.
* A unique UUID index added 39 bytes per row (+26% size) and cost 3-21% of ingest throughput.
* Replaying committed batches inserted 0 rows in every layout, at 130,000-260,000 rows/s.
* The key cannot collide for distinct observations: one collector produces at most one observation per series per poll, at microsecond resolution.

### Queries

* **One series** (graphs): resolve tables from the catalog for `[t0, t1)`, then build one arm per table plus the staging arm, joined with `UNION ALL`. Each arm is a primary-key range: `WHERE series_key = :s AND collector_key = :c AND ts_us >= :t0 AND ts_us < :t1`.
* **Downsampling** to at most 1,200 points uses `GROUP BY (ts_us - :t0) / :width` with `COUNT`, `MIN`, `MAX` and `AVG` in SQL. Widths come from a fixed ladder (60 s … 1 day), so 7 d uses 10 minutes, 30 d one hour, and 400 d eight hours.
* **Whole fleet** (top utilization DASH-003, top errors DASH-004, rollups, current state): drive from the dictionaries with `FROM dict_interface d CROSS JOIN dict_collector c CROSS JOIN <day table> t ON …`. `CROSS JOIN` fixes the join order, so SQLite seeks once per series instead of scanning a day. The staging arm is a time-range scan.
* **Current state:** read the newest staged row per series (`SELECT *, MAX(ts_us) … GROUP BY series`, which uses SQLite's bare-column rule). Fall back to the day tables newest first, one seek per series, for series with no staged row. This keeps a stale interface's true age (STATE-003). A separately upserted projection table was measured and rejected: it halved ingest throughput, and it is not needed for speed.

### Rollups

* Every 15 minutes, once a bucket's end is more than 10 minutes in the past (E.10), one statement computes all 3,200 interface rows from day plus staging rows and writes them with `INSERT OR REPLACE`. Re-running a bucket is therefore safe (RET-009).
* The p95 is nearest-rank, computed in Python with `vakr.logic.stats.p95` (see amendment 1 below). The benchmark measured Hyndman-Fan type 7 (linear interpolation) through SQLite's `percentile_cont`, a window-function query and Python; all three took 110-336 ms per bucket, so the choice of rule does not change the decision.
* Count columns use `COUNT(…)`, never `SUM(condition)`, so a bucket whose polls all failed stores 0 available and 0 valid samples rather than `NULL`. The first full-day run hit this.
* `quality_any` is the bitwise OR of the bucket's flags, written as one `MAX(flags & bit)` per defined `Quality` bit, because SQLite has no `bit_or` aggregate.
* ICMP rollups (200 series) are computed in Python from every individual reply, so the RTT median and p95 come from up to 75 values, never from per-poll averages.

### Retention

* **Native:** once a UTC day is entirely older than 30 days and its rollups are complete (ROLL-T04), one transaction drops its three tables and deletes their catalog rows. No `DELETE` or `VACUUM` runs.
* **Rollups:** drop a month's tables once the month's last bucket is older than 400 days. Up to about 430 days are kept, which satisfies "at least day 400" (RET-002).
* The file stays at its high-water size, because freed pages are reused by the next day's tables. `VACUUM INTO` remains available for an operator who wants the space back.

### SQLite features relied on

* `STRICT` tables (3.37) and `WITHOUT ROWID`.
* Window functions and the percentile extension are not required (see amendment 1 below).

JSON functions are not used and play no part in the decision. The bundled 3.53.1 has every feature listed.

### ClickHouse

ClickHouse is not needed at MVP scale. SQLite alone meets every pass criterion: the 400-day graph runs with more than 20× margin, ingest with more than 400×, and the disk projection fills a third of the volume. It becomes worth revisiting only past the criteria under "Rollback and revisit criteria".

## Alternatives

* **A (rowid plus a secondary key index).** Its index needs the same one-page-per-series write per commit as B once each series fills an index page. Every point of a series graph is a separate table-page read, so cold graphs cost one random read per sample. A also needs `DELETE` and `VACUUM` for retention. Rejected.
* **B (one clustered table per type).** Queries scale with points returned, but retention must `DELETE` 5.18 million rows a day spread over 3,200 key ranges. Ingest also pays one leaf-page write per series per commit. Rejected.
* **C without staging.** Each commit dirties one leaf page per series present, about 3,400 pages (13 MiB) of WAL per minute of data. At 10-second flushes plain C sustained only 10,000-12,000 rows/s, with commit p95 of 127-168 ms, and wrote 2.5 GiB per hour of data. Kept as the fallback if staging proves troublesome.
* **C′ (one file per day).** Retention would be an `unlink`, but the bundled SQLite is compiled with `SQLITE_MAX_ATTACHED=10`, and `setlimit` cannot raise it. A 30-day graph would need three or four attach/query/detach rounds, merged in Python, which loses SQL-side aggregation across rounds. Not needed, because dropping a day table is already cheap.
* **A UUID unique index for idempotency.** Rejected; see Idempotency.
* **An upserted current-state projection.** Rejected; see Queries.
* **A larger page size or rounding native rates.** Measured; see Risks.

## Rationale

The workload's defining property is that 3,200 series each gain one row a minute. A series-clustered B-tree is ideal for reading but receives each minute's rows at 3,200 different leaf pages, so every commit rewrites thousands of pages to the WAL and then to the database. The staging table turns that into right-edge appends for the 10-second commits. It pays the one-page-per-series cost once per 15-minute move, with 15 rows per series instead of one. This kept the clustered read path while cutting commit latency about 5× and write volume 4-6.6× (6.6× in the two-hour sweep; about 4× over full days).

## Benefits

* Graph queries read only the day or month tables they need, and cost scales with points returned.
* Retention is a metadata operation, not a rewrite.
* Writes are a few milliseconds per flush, leaving the writer idle more than 99.8% of the time at 2× the MVP workload.
* Deduplication is free.

## Risks

* **Write amplification.** Over each full day the writer process wrote 15.6-15.8 GB to storage for 0.77 GB of stored data: WAL frames, checkpoint copies, and the tail page of every series rewritten at each move. That averages 0.18 MB/s, or about 5.7 TB a year, which is well inside enterprise SSD or virtual-disk endurance but worth checking on consumer flash. Plain C's sweep rate extrapolates to about 64 GB a day. Moving every 30 minutes, or a larger `wal_autocheckpoint`, lowers this further, at the cost of a larger staging table to scan.
* **Checkpoint starvation.** Under continuous reads, only the explicit `TRUNCATE` checkpoint after each move keeps the WAL bounded. The adapter should report WAL size in health and alert above about 256 MB.
* **The mover is new adapter logic.** It must move rows and advance the boundary in one transaction; a unit test pins the invariant. If it stops, staging grows by about 36 MiB an hour and queries still return correct results, only slower, so the adapter must report mover lag in health.
* **The schema has about 130 tables at steady state** (31 days × 3 types, 15 months × 2 types, staging and fixed tables). Every new connection parses the whole schema: opening a connection and running its first query measured 2.7 ms at 133 tables, so readers should keep connections open.
* **Integer codes.** Code assignments must never be renumbered, the same discipline as `Quality` bits.
* **HC counters at or above 2^63** need the signed mapping described above.
* **Rounding native rates** would save about 10 bytes per row (7%). It changes stored precision, which is a RATE decision for the logic owner; the default is not to round.
* **Host differences.** The benchmark host's virtual disk is fast (fsync p50 1.5 ms). On slower storage, `synchronous=FULL` costs more per commit, but six commits a minute leave ample margin.

## Security impact

None beyond the existing rules. Telemetry rows hold no credentials or community strings (10.2). Table names in dynamic SQL come only from fixed prefixes and dates through the catalog, never from requests. The telemetry file keeps the same ownership and permissions as the metadata database.

## Performance impact

Measured on 4 vCPU, 9.7 GiB RAM and an ext4 virtual disk, with the full 2× MVP workload. The full context is in the [report](../performance/adr021-compact-sqlite-benchmark.md).

| Measure | Measured | Criterion |
|---|---|---|
| Ingest, 10 s flushes, `synchronous=FULL`, 16 full days | 26,514-37,698 rows/s per day; commit p50 5-6 ms, p95 17-49 ms; move p50 0.7-0.9 s every 15 min | at least 10× of 60 rows/s: **442×** on the slowest day |
| Ingest with two readers running | 31,200 rows/s; WAL at most 14 MB with the post-move `TRUNCATE` | |
| Native size | 147.8 B/row (iface 154.5, ICMP 111.9, SNMP 77.5), including keys and free space; 766 MB/day | |
| Rollup size, rates rounded | 66.9 B/row interface, 56.2 B/row ICMP; 21.6 MB/day | |
| Disk per node, 32 days native + 431 days rollups | **33.9 GB** (110 B/row over 307 M rows) | fits 100 GB; 27.3 estimated 22-42 GB |
| 400-day interface graph | 36 ms warm p50 (45 p95); 84 ms cold (89 p95) | **under 2 s** (MVP-ACC-05) |
| One interface, 1 h / 24 h raw | 0.4 / 3.1 ms warm; 10 / 15 ms cold | page under 1 s p95 (12.9) |
| One interface, 7 d / 30 d downsampled (16 days loaded) | 10.9 / 19.3 ms warm p50; 30 d projects to 60 ms warm p95, about 180 ms cold | page under 1 s p95 |
| Top utilization (DASH-003) / top errors (DASH-004), 15 min | 44 / 45 ms warm p50; p95 cold 361 / 378 ms | page under 1 s p95 |
| Current state: one switch / all 3,200 series | 0.9 / 24 ms warm; 9 / 32 ms cold | |
| Rollup: one 15-min bucket for all series / one whole day | 110 ms / 10.4 s (`percentile_cont`) | every 15 min |
| Retention of one day | `DROP` 0.99 s, 0.77 MB written | B: `DELETE` + vacuum 21 s, 2.7 GB; A: 29 s, 4.3 GB |
| Replay of committed batches | 0 rows inserted, 130,000-260,000 rows/s | STORE-009 |
| Readers during full-speed ingest | 24 h raw p95 3.9 ms; top utilization p95 81 ms | |

The alternatives measured on the same host:

| Layout | Result |
|---|---|
| A | Cold 24 h graph 111-117 ms, and a cold 30-day graph projects to about 3.2 s. Retention 29 s and 4.3 GB written. Writes 35-43 GB a day. |
| B | Same graph latencies as C+H. Retention 21 s and 2.7 GB written. Writes 66-72 GB a day. |
| Plain C | Ingest 10,000-12,000 rows/s at 10 s flushes, commit p95 127-168 ms. |

## Compatibility and migration impact

This is the first telemetry schema, so nothing needs migrating. The schema version goes in the telemetry file's `user_version`. Later changes follow 5.6. Because each day and month is its own table, a column change can apply to new partitions only, with queries selecting `NULL` for the column from older ones until those age out; no 40 GB rewrite is needed. Lite uses the same adapters and layout, with 24-hour retention.

## Test changes

* The benchmark harness lives in `tests/performance/sqlite_compact/`. Its unit tests (`test_sqlc_*.py`) cover generator determinism, missing-data shape, partition routing, the staging invariant, idempotent replay for every layout, agreement of the three p95 methods (ROLL-T01), DASH-003/DASH-004 ranking semantics, current-state equivalence and retention.
* The telemetry adapter's contract tests (19.3) should reuse these cases against the real adapter.

## Documentation changes

This ADR and the benchmark report in `docs/performance/`. Blueprint 27.3's estimate should be replaced by the measured figure (owner action; this change does not edit the blueprint).

## Rollback and revisit criteria

Revisit when any of these holds:

* A node exceeds 3× this workload (about 10,000 series).
* p95 graph latency approaches 500 ms in production telemetry.
* Mover lag or WAL growth appears in health data.
* Disk projections pass 50% of the provisioned volume.
* The interpreter's SQLite build drops `ENABLE_PERCENTILE` or raises `MAX_ATTACHED` (which would reopen C′).

Rolling back to plain C means disabling the staging path: the day tables, keys and queries are unchanged.

## Amendment 1: the rollup p95 rule (2026-10-20, at merge)

The benchmark computed p95 with linear interpolation (`percentile_cont`), but Appendix E.17 #13 already fixes p95 as nearest-rank: `vakr.logic.stats.p95`, which top-utilization rankings (DASH-003) use, and which rollups (RET-004) must share. This amendment records the contradiction and resolves it in favour of E.17:

* Nearest-rank always returns a real sample, so a rollup's p95 equals the p95 a ranking computes from the same native rows, in every language.
* SQLite's `percentile_disc` is not nearest-rank: it disagreed with `vakr.logic.stats.nearest_rank` on 360 of 399 random sample sets of 1-399 values.
* The adapter therefore fetches each bucket's available rates in key order and computes p95 in Python. The benchmark's Python method took 130 ms for one bucket of all 3,200 series, against 110 ms for `percentile_cont`, every 15 minutes.
* The SQL aggregates (counts, max, average, the `quality_any` OR) stay in SQL.

The benchmark harness keeps its type-7 comparison as evidence; ROLL-T01 for the adapter tests nearest-rank.

## Amendment 2: the native key includes the observation UUID (2026-10-20, M2 adapter)

The telemetry contract that every backend passes (`tests/contract/contract_telemetry_*.py`, and the `ObservationWriter` docstring) stores two observations that share a series, a collector, and an instant but have different UUIDs as two observations: raw reads return both, and series and current state choose the larger UUID (DB-004, DB-005, STATE-004). The natural key above would keep only the first one written, so three contract tests failed against it. This amendment records the contradiction and resolves it in favour of the contract:

* Native tables are keyed `(series_key, collector_key, ts_us, observation_uuid)`, staging tables `(ts_us, series_key, collector_key, observation_uuid)`, both still `WITHOUT ROWID` with `INSERT OR IGNORE`.
* A replay carries the same UUID and the same key, so it still meets its first copy and inserts nothing (STORE-009); the staging invariant is unchanged.
* The UUID was already stored in every row. In a `WITHOUT ROWID` table it moves into the key, so leaf records do not grow; only interior cells do. The adapter measured 156.6 bytes per interface row, against 154.5 in the benchmark.
* **Limitation, flagged for the owner.** The port also says a *different* observation reusing an existing UUID is a duplicate. Inside one batch the adapter enforces that. Across batches it would need the UUID index this ADR rejected (+39 B/row), so a reused UUID at another instant or series is stored. Only a collector bug can produce one; the envelope checksum and the spool make replays byte-identical.

## Amendment 3: packed rollup rows at float32 precision (2026-10-20, M2 adapter); approved by the owner 2026-10-20

The owner accepted single-precision interface rollup values, keeping the per-node worst case at 40.1 GB (lossless rollups would need about 52 GB).

The rollup sketch above kept six aggregates per interface bucket. The `RollupRepository` port stores a `RollupBucket` per **metric**: expected, sample, and valid counts, minimum, mean, nearest-rank p95, maximum, and quality. MVP-ACC-02 requires traffic, packet, *and* error graphs at 400 days, so all six interface metrics (in/out bit, packet, and error rates) and all three ICMP metrics are kept through day 400. RET-005 would allow dropping packets and errors after native retention; that is not used, because it would break MVP-ACC-02.

Measured with a prototype loading one day (307,200 interface buckets, six metrics each, one bucket for all series per transaction, as the M4 job will write):

| Representation | Bytes per interface bucket (6 metrics) | Rollups, 431 days | Node worst case |
|---|---|---|---|
| One `REAL` column per field, lossless | 248.8 | 32.9 GB | about 58 GB |
| Packed row, lossless | 198.6 | 26.3 GB | about 52 GB |
| **Packed row, float32 where needed** | **114.5** | **15.2 GB** | **about 40 GB** |

Lossless storage cannot meet the 40 GB envelope of blueprint 27.3: bit and packet rates alone are 16 noisy doubles per bucket, 128 bytes before any key, count, or page overhead. This amendment chooses:

* **One row per subject, collector, and bucket** in each month table: `(series_key, collector_key, bucket_offset_s, width_adj_s, payload)`, where the offset is seconds from the month start and `width_adj_s = bucket_seconds - 900`, so the reference width costs no bytes. The payload packs every metric of the row: a presence bitmap, counts that are shared with the previous metric when equal, and per value the shortest exact encoding (zero, varint, float32, or float64). The format is documented in `adapters/sqlite/telemetry/rollup_codec.py`.
* **Interface values that need more than four bytes exactly are stored as float32**, a relative error of at most 2^-24 (6 × 10^-8): under 600 bit/s at 10 Gbit/s and under 0.06 bit/s at 1 Mbit/s. Rounding is monotonic, so minimum ≤ mean, p95 ≤ maximum survives. Integral values and zeros stay exact. ICMP values are always exact. Rankings (DASH-003/004) use native data and are unaffected.
* **Writing a bucket replaces that metric only** (RET-009); the row's other metrics stay.

Measured with the real adapter over two full days at the MVP workload ([report, appendix B](../performance/adr021-compact-sqlite-benchmark.md#appendix-b-the-real-adapter-m2-exit)): 110.9 bytes per interface row holding six metrics (18.5 per metric bucket, page fill 0.84 under one-bucket-per-transaction writes) and 61.9 bytes per ICMP row holding three, 35.2 MB of rollups a day. With 24.8 GB of native data at the worst point, a node peaks at **40.1 GB**, the 27.3 envelope.

Consequences:

* SQL can no longer aggregate rollups directly; long-range graphs decode one metric per row in Python (3-7 µs a row). The 400-day graph takes 208 ms warm and 231 ms cold (p50), inside MVP-ACC-05's 2 s, against 36 ms for the SQL-aggregated sketch.
* **Owner decision.** Keep float32 (40.1 GB per node), or set `tuning.QUANTIZED_ROLLUPS` to empty for full precision: no format or migration change is needed, because every value records its own encoding, but a node then needs about 52 GB and a volume of at least 120 GB.

## Amendment 4: exact retention by horizon, disk freed by whole partitions (2026-10-20, M2 adapter)

The `RetentionManager` contract expires native data at `now - native`, aligned to a bucket and never past rollup coverage, and rollups whose bucket ends by `now - rollup`, exactly (`test_db006_native_rollup_boundary`, `test_retention_follows_policy`). Dropping whole days and months cannot do that by itself. The adapter therefore keeps two horizons in `telemetry_state`:

* `native_horizon_us` and `rollup_horizon_us` move forward only. Every read starts at the native horizon and ignores rollup buckets ending by the rollup horizon, so expired data disappears from queries at once, exactly as the port says.
* In the same transaction, day partitions wholly before the native horizon and month partitions whose last bucket ends by the rollup horizon are dropped, with their catalog rows. No `DELETE` or `VACUUM` touches telemetry.
* The report's counts are read with one primary-key seek per series, driven from the dictionaries.
* E.10's "up to about 430 days are kept" now describes disk, not queries: queries see exactly 400 days of rollups (and 30 of native data), the disk holds up to 431 and 31.

## Amendment 5: other decisions taken with the adapter (2026-10-20, M2 adapter)

* **Families.** `DevicePoll` and `CollectorHealthObservation` get their own day-partitioned families, `obs_poll` and `obs_health`, with staging, so current state, freshness, and retention treat every type alike. A poll's start and completion are stored as offsets from its scheduled time.
* **ICMP probes.** `IcmpObservation` carries 1 to 5 probes (`icmp.probes` is 2-5, and probes never sent are left out). `rtt_1_us` .. `rtt_5_us` are nullable: `-1` is a probe sent without a reply (ICMP-004), `NULL` a probe never sent, and `sent_count` holds the exact length. A probe is never padded with `-1`, because `-1` means loss. Probes beyond five are packed in `rtt_more`. `rtt_1_us` is `NOT NULL`, because a cycle has at least one probe.
* **Addresses** are stored as canonical text, which keeps IPv6 scope IDs; it costs about 5 bytes per ICMP row.
* **Dictionaries.** `dict_interface.device_key` is nullable: an interface first seen in a rollup gets its device from its first sample. Triggers refuse dictionary deletes, so keys are never reused.
* **Schema evolution of partitions.** Migration `0001` records each family's `CREATE TABLE` in `partition_template` with a version, and the catalog records the version that built each partition. A future column change updates the template in a migration; new partitions get the column and queries select `NULL` for it from older ones, which age out. No migration rewrites partition data. A change that must reach existing partitions (an index, say) would need a Python migration step, which the framework does not have yet.
* **Current state** reads the newest row *not flagged* `NOT_ATTEMPTED` (the port's "latest valid evidence"), staging first, then day tables newest first. An interface's freshness uses its poll, searched from 24 hours before to 5 minutes after the sample (E.21).
* **Downsampling** on the width ladder is `SqliteObservationQuery.downsampled_series`, an adapter extension. The port's `interface_series` and `icmp_series` must return one point per observation and truncate at the cap (contract test `test_api006_point_cap_and_metric_family`), so they cannot downsample. **Port gap:** M4 should add a downsampling read to `ObservationQuery`, with a reference version.
* **Rollup computation (M4).** Computing a bucket needs every native value of the bucket for every series. No port returns that, and building 48,000 domain objects per bucket only to read six numbers from each would cost about a second per bucket. The computation therefore belongs inside the adapter, as an adapter-level operation beside `maintain`, using SQL for counts and `vakr.logic.stats.p95` on the fetched floats (amendment 1).
* **Health** checks the fixed tables every run and leaves partitions to `vakr db status --full`, because a full `quick_check` of 40 GB takes minutes.

## Amendment 6: what the rollup rows cannot hold yet (2026-10-20, M4 rollup job)

The M4 rollup job (`vakr.app.collector.rollup_job`) fills amendment 3's packed rows **without changing the schema**. Self-update rollback never restores `telemetry.db` (E.14), so an older release must still open it, and `test_a_second_telemetry_migration_needs_a_rollback_story` refuses a migration `0002`. Each metric slot holds the expected, sample, and valid counts, the minimum, a central value, the nearest-rank p95, the maximum, and the quality union. Within that, the job keeps:

* **RET-004 (interfaces):** maximum and p95 of in and out bit rates, and the same for packets and errors (RET-005's permission to drop them is not used, as amendment 3 says); coverage counts; the quality union, which carries restart and counter-reset flags (`BASELINE_UPTIME_RESET`, `BASELINE_GAP`, and so on).
* **RET-006 and RET-008 (ICMP):** loss from summed probe counts as the central value, with per-cycle minimum, p95, and maximum, all to one decimal place (E.7). A cycle that lost everything keeps the maximum at 100. RTT minimum, median, p95, and maximum are taken over every reply; the median is the RTT bucket's central (`mean`) field, because `RollupBucket` has no median field. Jitter keeps minimum, mean, p95, and maximum. Cycles flagged `NOT_ATTEMPTED` or `COLLECTOR_DEGRADED` count as samples but give no loss value (invariant 2). An agent restart that SNMP saw in the bucket sets `BASELINE_UPTIME_RESET` on the device's ICMP buckets.

**Missing, and needing a schema change.** These are recorded here for the owner; the job ships what fits:

1. **Probe totals.** 10.5 asks for sent, received, and lost totals. Only the loss they give and the cycle counts are kept.
2. **SNMP success and failure counts** per bucket (10.5). No rollup slot exists for SNMP device observations.
3. **Restart evidence counts and references, and outage or state-transition references** (10.5, RET-006). Only a flag survives, and only on a bucket that has an ICMP cycle (or, for interfaces, a sample). How many restarts, and when inside the 15 minutes, is lost once native data expires.
4. **Interface state summaries.** Interfaces that are not up/up have no samples (E.27 #7), so they show as gaps, not as counted down time.

Each would need new rollup slots, so new `vocab_code` rows (`RollupSlot.roll_icmp` codes 4 and up) and new `Metric` members. That is a telemetry migration, and the tripwire asks for read-compatibility with older releases first. The payload codec already decodes any of the 8 slots generically, so an older release could read rows with extra slots. Only the pinned vocabulary and the metric enum need the migration.

**Where the computation runs.** Amendment 5 expected the computation inside the adapter. It is split instead. A read port, `RollupSource`, returns slim rows: six floats and the flags per interface sample, not domain objects. `vakr.app.collector.rollup_build` then computes with `vakr.logic.rollup`. Both backends therefore share one computation, and the `contract_rollup_source` suite compares their reads. At the MVP workload (100 devices, 1,600 interfaces) a bucket takes about 0.6 s: reads, computation, and one write transaction. Amendment 5 estimated about 1 s with full domain objects. E.10 bounds a pass at 672 buckets and 120 s.

## Amendment 7: telemetry schema 2, the ranking projection (2026-10-21, M4 rankings)

**Problem.** A ranking takes the nearest-rank p95 of every native sample in its window (E.17 #13). At MVP scale a 24-hour window reads about 2.3 million samples per collector, and its first computation took 4.6 s cold and 4.7 s at p95 (6 hours: 1.2 s), over the 2 s that 12.9 gives dashboard answers. E.28 decision 1 recorded the follow-up: a projection maintained beside the rollup job. Rollup p95 values cannot be combined into a window's p95, so the projection must keep every value.

**Decision.** Migration `0002_ranking_projection` adds two tables and changes nothing else:

* `rank_unit (width_s, start_us, built_us)`, `WITHOUT ROWID`: the projected units, a 15-minute bucket (`width_s` 900) or an hour (3600).
* `rank_iface (collector_key, width_s, start_us, series_key, payload)`, keyed in that order: one exact **ranking partial** per collector, unit, and interface. The payload holds the sample, rate, and error counts, the integer error sums, every available `in_bps` and `out_bps` value in ascending order as float64, and the packet sum as exact float parts (`vakr.logic.stats.exact_parts`). It is a rowid table with the key as its index: an hour's payload (about 1 KB at 60 s polling) overflowed a `WITHOUT ROWID` cell on 4 KiB pages, which measured 431 MiB instead of 204 MiB and read 27-42% slower.

The collector's projector (`vakr.app.collector.ranking_projector`) runs every 15 minutes with the staging move. It projects the complete buckets (E.10's rule) of the last 25 hours, newest first, at most 100 buckets and 60 s per pass, each in one `BEGIN IMMEDIATE` transaction that scans the bucket's native rows with the ranking's own statements and writes their partials. When an hour's four buckets are listed, the same transaction merges them into an hour unit. A ranking read lists the units inside its window, covers the window with hours first, then buckets, reads their partials (one key range per run), and scans the rest natively, all in one read transaction.

**Exactness.** A listed unit always equals its native rows in any snapshot:

* the projector reads and writes a bucket under the write lock;
* the batch writer deletes the `rank_unit` rows of the bucket and the hour of every interface sample it stores, in the batch's transaction (a replay that stores nothing deletes nothing);
* the retention pass deletes units before the native horizon or older than 25 hours, in its own transaction;
* the staging move does not change which rows exist.

Rates are kept as float64 and the p95 is still `vakr.logic.stats.p95` over all of them. The packet sum is the one value whose float addition depends on order, so the port now defines it as the correctly rounded sum (`math.fsum`), on every backend and every path. Plain addition and SQLite's `total()` could differ from it in the last bit; no rounded packet count changed in any test or benchmark (9,600 counts compared on the benchmark day). The contract suite `contract_ranking_projection` and `test_ranking_projection.py` check projected, partly projected, late-written, pruned, and forgotten projections against an independent computation. On the benchmark day, projected and native summaries were equal for all 16,000 interface rows of five windows (aligned and unaligned, 1 to 24 hours, both collectors).

**Rollback story (E.14).** Self-update never copies `telemetry.db`, and a 0.2.x release refuses a journal row it does not know (MIG-004). This is the first telemetry migration after 0001, so its release carries the `manual-update-required` marker in its notes, and the tripwire test now requires that marker in the changelog section naming each later migration. Because the projection is derived data, stepping back needs no backup: with the services stopped, drop `rank_iface` and `rank_unit` and delete version 2 from `schema_migrations` (the CHANGELOG notes and [rollups](../operations/rollups.md#ranking-projection) give the commands). The collector also forgets and rebuilds the whole projection at every start, so its rows are always written by the release that reads them.

**Measured** on the development host with `bench_history` (one MVP day, two collectors, 20 runs, nearest-rank p95; the newest 45 minutes left to native scans, the worst case between two projector passes):

| Window | Before: cold / p95 (ms) | After: cold / p95 (ms) |
|---|---:|---:|
| 15 min | 151 / 151 | 135 / 148 |
| 1 h | 244 / 308 | 227 / 242 |
| 6 h | 1,066 / 1,186 | 310 / 327 |
| 24 h | 4,598 / 4,727 | 737 / 836 |

* **Projector cost:** 262 ms per bucket on average (p95 439 ms, both collectors, 3,200 partials, the hour merge included), so about 0.26 s per 15-minute pass and 1.05 s an hour. A rebuild after a start projects 97 buckets in 25 s. The batch writer's extra delete costs about 4 µs per batch.
* **Disk:** 193 MiB of table and 10 MiB of index for 93 buckets and 23 hours of both collectors; about 220 MiB at the steady 25 hours, whatever `telemetry.native_retention_days` is, because the projection keeps 25 hours only. The 27.3 worst case grows from 40.1 GB to about 40.3 GB per node.
* **Without a projection** (the first half-minute after a start, or a failing projector, which the `rankings` health check reports), every bucket is scanned natively, and exact packet sums read each sample's packet product: 6 hours take 1.65 s and 24 hours 6.2 s at p95, 30-40% slower than before.

**Alternatives rejected.** Ranking from rollup p95 values is not the window's p95. Per-bucket histograms with exact counts at value boundaries locate the p95's bin but still need a native scan inside it. Speeding up the native scan alone cannot fit 2.3 million samples in 2 s on this host: the scan costs about 1.9 µs per sample in SQLite row decoding, text, and float parsing, and 2 s allows 0.87. A cache in the API process would lose exactness on late writes without a writer-side signal, and would be cold after every API restart. Bucket units alone (no hours) measured 1.3 s p95 for 24 hours; the hours bring it to 0.84 s. A separate `rankings.db` would leave an older release untouched, but a write across two WAL files is not atomic, so a late sample and its invalidation could disagree.
