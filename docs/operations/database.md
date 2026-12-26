# Databases

On the Compact profile (the MVP), vakr keeps everything in two SQLite files in `/var/lib/vakr`:

- **`metadata.db`** holds the inventory: sites, tags, groups, devices, interfaces and their annotations, collection policies, collectors, interface identity history, and the audit log. Since schema 3 it also holds local accounts, login sessions, kiosk tokens, and failed-login counts ([users](users.md)). Since schema 7 (`0007_interface_inactive_since.sql`) each interface also records when its current inactive period began, which the ten-day stale countdown starts from; the upgrade fills it in for interfaces that are already inactive or stale (Appendix E.6). Since schema 8 (`0008_site_retired.sql`) a site an admin removes is kept and marked retired, never deleted (Appendix E.37); the upgrade leaves every existing site in use. Schema 9 (`0009_shared_names.sql`) renames three columns and changes no value: a site's `timezone` to `time_zone`, and an interface's `provider` and `circuit_id` to `carrier` and `carrier_circuit_id` (Appendix E.41). Schema 10 (`0010_regions.sql`) makes a region record of each region text and lets two regions hold sites of one name; it clears a site code that two or more sites share, without regard to case. Each site's old code and region text stay in the table `site_before_0010`, which nothing reads (Appendix E.41). Schema 11 (`0011_circuit_fields.sql`) adds an interface's circuit fields and fills both rates from `contracted_bps`, rounded to 0.01 Mb/s. The old column stays with its exact value, and nothing reads it (Appendix E.41).
- **`telemetry.db`** holds what the collectors measured: 30 days of one-minute observations and 400 days of 15-minute rollups, laid out as [ADR-021](../adr/ADR-021-compact-sqlite-telemetry.md) describes.

This page covers where the files are, how to check, migrate, back up, and restore them, how telemetry is stored and expired, and what to do when vakr refuses to use a database.

Neither database holds device credentials. Devices name their SNMP credential, and the credential itself stays in `/etc/vakr/secrets/credentials.toml` ([credentials](credentials.md)). As a result, a backup without the credentials file cannot poll devices, and the credentials file needs stronger handling than the database backups ([blueprint 16.5](../../tool-blueprint.md#165-backup-scope)). `metadata.db` does hold the Argon2id hashes of local account passwords and SHA-256 digests of session tokens. Neither can be turned back into a password or a token, but treat `metadata.db` and its backups as confidential ([users](users.md#where-the-secrets-live)).

## Files

| Path | What it is |
|---|---|
| `/var/lib/vakr/metadata.db` | The metadata database. |
| `/var/lib/vakr/telemetry.db` | The telemetry database. At the MVP workload it grows to about 42 GB per node and then stays there, because space freed by retention is reused. |
| `*.db-wal`, `*.db-shm` beside each | The write-ahead log and its index. While vakr runs they are part of the database: never delete them, and never copy a `.db` file on its own. |
| `/var/lib/vakr/backups/metadata-<time>.db`, `telemetry-<time>.db` | Verified online backups written by `vakr db migrate` and `vakr db backup`. Each is a single self-contained file at mode 0600 in a 0700 directory. The time is in the master time zone with its offset, such as `20261019T231500-0400` (ADR-039). |
| `/var/lib/vakr-update/backups/pre-update-<time>.tar.gz` | Self-update's archive of the configuration and the metadata database, taken before each update, in a directory only root may write ([updates](updates.md#files)). Earlier releases kept it in `/var/lib/vakr/backups/`. |

The package creates `/var/lib/vakr` (owner `vakr:vakr`, mode 0750). `VAKR_ROOT` relocates every path for tests and containers. Provision at least 100 GB of SSD-class storage for it ([blueprint 27.3](../../tool-blueprint.md#273-storage-sizing-measured-by-adr-021)): the telemetry file, one backup copy of it, the spool, and the logs must all fit.

## Commands

Every `vakr db` subcommand acts on both databases, metadata first, unless you name one: `vakr db status telemetry`.

| Command | What it does |
|---|---|
| `vakr db status [metadata\|telemetry]` | Shows each database's path, schema version, the range this release supports, pending migrations, the applied history with durations, and `PRAGMA quick_check`. For telemetry it also shows the WAL size and the age of the oldest staged row. Changes nothing. |
| `vakr db status telemetry --full` | Checks every telemetry partition too. On a full 40 GB file this takes several minutes; without `--full`, only the dictionaries, catalog, and staging tables are checked. |
| `vakr db migrate [metadata\|telemetry]` | Writes a verified online backup of each database that has pending migrations, then applies them. It creates missing databases on a fresh install. First it makes the services' start check: if a service would [refuse a configuration file](updates.md#when-a-configuration-file-is-refused), it migrates nothing and exits with 78, because the previous release may still run and need the old schema. |
| `vakr db migrate --no-start-check` | Migrates even then. Use it for a recovery, when no service of the previous release runs. |
| `vakr db migrate --allow-destructive --backup-confirmed` | Also applies migrations that remove or rewrite data (MIG-005). |
| `vakr db backup [metadata\|telemetry] [--output DIR]` | Writes verified online backups while services keep running. The default directory is `backups/` beside the databases. |

The package runs `vakr db migrate` on every install and upgrade, once the services would accept the configuration files. When it runs as root, `vakr db` switches to the `vakr` service user before it opens anything, so the files it creates stay vakr-owned.

All subcommands accept `--database FILE` to work on another file, such as a backup you want to check before restoring it. vakr reads the file's kind from its header, so `vakr db status --database /var/lib/vakr/backups/telemetry-20261019T231500-0400.db` checks it as a telemetry database.

| Exit status | Meaning |
|---|---|
| 0 | Every database is current and passed its integrity check (or every migration or backup succeeded). |
| 1 | A problem with any database: one is missing, has pending or failed migrations, fails its integrity check, or is unreadable or not a vakr database. |
| 2 | No problem as above, but a schema is newer than this release supports (MIG-004); see [newer schema](#newer-schema-refused). Usage errors also exit 2. |

```console
$ vakr db status telemetry
database:  /var/lib/vakr/telemetry.db
schema:    1 (this release runs 1; upgrades from 0)
state:     current: schema 1 is current
pending:   none
integrity: ok (PRAGMA quick_check of the 12 fixed tables; --full checks all)
history:
  0001 initial applied 2026-10-19 23:15:00 EDT in 0.004 s by vakr 1.4.0
wal:       3.9 MiB
staging:   oldest staged row 412 s old
```

## How vakr uses SQLite

These settings follow [blueprint 5.3](../../tool-blueprint.md#53-sqlite-requirements):

- **WAL mode.** Readers work from a snapshot and never wait for the writer, and the writer never waits for readers.
- **Durability.** `metadata.db` uses `synchronous=NORMAL`: a power cut can lose the last few commits but cannot corrupt the file. `telemetry.db` uses `synchronous=FULL`: a batch of observations counts as stored only once it is on disk, and only then does the spool release it (STORE-010).
- **Foreign keys on.** A device cannot point at a site that does not exist.
- **One writer at a time, with bounds.** Inside one vakr process, writers queue for the single write lock. A writer that would be the 33rd in the queue, or that waits more than 10 s, gets a "retry shortly" error instead of hanging. A write lock held by *another* process (for example `vakr db migrate`) is waited for at most 5 s (`busy_timeout`). Each process keeps at most 8 open connections to each file.
- **No deletes of records.** Retiring a device or interface is a state change, so its history and telemetry stay (META-009, LIFE-002). Identity history and the audit log are append-only. Triggers in the schema refuse any delete or rewrite, even from a hand-run `sqlite3` session. Telemetry expires only by retention.
- **No row numbers in results.** Every record is identified by its UUID (DB-007). Telemetry rows use small node-local keys internally, but they never leave vakr.

| Bound | Default |
|---|---|
| `busy_timeout` (another process's write lock) | 5,000 ms |
| Wait for the writer path or a connection, in-process | 10,000 ms |
| Writers queued for the writer path | 32 |
| Open connections per process and database | 8 |
| Telemetry page cache per connection | 64 MiB |

These defaults are Appendix E.20 and E.21.

The adapters are synchronous: every call blocks on disk I/O and locks. vakr's asynchronous services call them from a bounded worker thread, never from the event loop, and send telemetry writes through one dedicated writer thread (5.3).

## How telemetry is stored

The telemetry file follows ADR-021's layout C+H; [Appendix E.21](../../tool-blueprint.md#e21-compact-telemetry-storage-adr-021-store-010-store-011) lists every default.

- **Day partitions.** Each UTC day has one table per observation type: `obs_iface_d20261001` for interface samples, and likewise `obs_icmp`, `obs_snmp`, `obs_poll`, and `obs_health`. A table is created when the first row of its day arrives. Rows are clustered by interface or device, collector, and time, so a graph of one interface reads one contiguous range per day.
- **Staging.** New rows first go to a small, time-ordered staging table per type (`obs_iface_hot`, ...). Every 15 minutes the service moves rows older than 2 minutes into their day tables, and then resets the WAL with a truncating checkpoint. Each transaction moves at most 5 minutes of results, so new results can be written in between. Late rows, such as a peer's backfill after a partition, go straight to their day table.
- **Rollups.** 15-minute buckets for every interface metric (traffic, packets, errors) and every ICMP metric (latency, loss, jitter) live in one table per UTC month, `roll_iface_m202610` and `roll_icmp_m202610`. Each row holds all metrics of one interface or device, collector, and bucket in a packed form. Interface values are kept to 7 significant digits (float32 precision); ICMP values exactly (ADR-021 amendment 3). The collector builds them every hour; see [Rollups and native-data retention](rollups.md).
- **Catalog.** `partition_catalog` lists every day and month table, and `partition_template` holds the table definitions that migrations maintain.
- **Ranking projection.** `rank_unit` lists the projected quarter-hours and hours of the last 25 hours, and `rank_iface` holds each interface's exact ranking partial for them, so long rankings answer within 2 seconds (telemetry schema 2, about 220 MiB at the MVP workload). The collector rebuilds it at every start; see [the ranking projection](rollups.md#ranking-projection).
- **Newest samples.** `port_newest` holds one row for each interface and collector: where its newest sample is, its two rates, and when it last carried traffic (telemetry schema 8, about 70 bytes a row: 0.2 MB at 1,600 interfaces and two collectors, 11 MB at 78,000). Lists and pages read it in place of up to 30 day tables. The collector writes it with every batch and builds it again at every start. `port_newest_mark` says whether the rows know every sample. When they do not, vakr reads the samples themselves: the answers are the same, only slower.
- **Usual latency.** `latency_usual` holds one row for each device and collector: the median delay and jitter of the last 14 days (telemetry schema 7, about 50 bytes a row). The collector works it out after each hourly rollup pass; see [the usual latency](rollups.md#the-usual-latency).
- **Retention.** An hourly pass expires native data older than `telemetry.native_retention_days` (30), but never data the rollups do not yet cover ([why and how to watch it](rollups.md)), and rollups older than `telemetry.rollup_retention_days` (400). Either number can be 3653 at most, which is ten years: the services refuse to start with a larger one. Expired data disappears from every query at once. The tables that hold only expired data are dropped whole, never deleted row by row, so the disk keeps up to 31 days of native data and 431 days of rollups at its high-water mark. Their space is reused by the next tables, so the file stops growing; `VACUUM INTO` gives space back if you ever need to shrink it.

You should never need to look inside the file, but every table is plain SQLite. The pinned integer codes for states and families are listed in its `vocab_code` table.

### Telemetry health

The `telemetry_db` check in `vakr check health` reads local files only and runs in well under a second:

| Result | When |
|---|---|
| OK | The schema is current, the WAL is at most 256 MiB, the oldest staged row is at most 30 minutes old, and the fixed tables pass `PRAGMA quick_check`; or the host has no `/var/lib/vakr`. |
| WARNING | No database yet, pending migrations, an interrupted transactional migration, a WAL above 256 MiB, or staged rows older than 30 minutes. |
| CRITICAL | A schema newer than this release, an unreadable or foreign file, an interrupted migration that needs a restore, or a failed `quick_check`. |
| UNKNOWN | This account may not read the file. Run the command as root ([monitoring vakr](install.md#monitoring-vakr-with-checkmk-or-nagios)). The `metadata_db` check does the same. |

Two warnings are telemetry-specific:

- **WAL above 256 MiB.** The truncating checkpoint after each move could not reset the WAL, usually because a long-running reader held an old snapshot. It resolves itself at the next move once readers finish. If it persists, look for a stuck API or TUI process.
- **Staged rows older than 30 minutes.** The service is not running its 15-minute maintenance, so staging keeps growing. Queries stay correct, only slower. Check that the vakr services are running and look in their journal for maintenance errors.

Neither is ever reported as a device or interface problem: storage trouble is vakr's own health.

A separate `rollups` check reports whether the hourly rollup job keeps up, because native data expires only behind it. Its thresholds and what to do are in [Rollups and native-data retention](rollups.md#the-rollups-health-check).

## Migrations

Every schema change is a numbered SQL file shipped inside the vakr package, such as `0001_initial.sql`. Each database has its own sequence. Each migration states what it changes, whether it is destructive, whether it runs in a single transaction, how to recover if it fails part-way, how its run time grows with the data, and which tests cover it ([blueprint 5.6](../../tool-blueprint.md#56-migration-rules)). `vakr db status` lists pending migrations with their descriptions and marks destructive ones.

Each database records its migrations in its own `schema_migrations` table. `vakr db migrate` also writes a `db.migrate` [audit record](users.md#audit-records) for each database that it migrated, with the person who ran it, in `metadata.db`. When it can't, for example for a `telemetry.db` with no `metadata.db` beside it, it says so on stderr: the migration stands, and the exit status stays 0 (SEC-018). A migration runs in three steps:

1. vakr commits an `in_progress` row for the migration on its own.
2. It runs the migration's statements and marks the row `applied`, in one transaction where SQLite allows it.
3. If anything fails, a transactional migration rolls back completely and the row is removed: the database is exactly as before.

**Telemetry partitions.** A telemetry migration never rewrites day or month tables. A column change updates the partition template; tables created afterwards get the new column, and older tables report it as missing until retention drops them. This keeps upgrades fast on a 40 GB file. Such a template change is breaking under the rules below. Telemetry schema 6 therefore keeps the template: the collector itself adds its columns to each day table that it writes ([schema 6](#going-back-before-telemetry-schema-3)).

**Read-compatible telemetry (Appendix E.14, 2026-10-22).** Self-update's rollback never restores `telemetry.db`, so a release may find a schema that a newer release left behind. Every telemetry migration from 0003 on says whether it is `additive` or `breaking`. Additive changes only add tables, views, indexes, or nullable or defaulted columns, and leave every existing table's rows, triggers, and constraints alone. Each database keeps a reader floor: the newest breaking migration applied to it. A release runs on a newer telemetry schema whose floor it supports:

```text
state:     current: schema 4 (readable by schema 2 and later) was written by a newer vakr release; its later changes are additive, so this release, which runs schema 2, uses it as it is (E.14)
```

In that state the collector starts and ingests, `vakr db status` exits 0, and `vakr db migrate` does nothing. A newer schema with a breaking migration above this release's is still refused, as below. The metadata database has no such versioning: rollback restores it from the pre-update backup. Releases older than this feature refuse every newer telemetry schema, so releases that add telemetry migrations keep the `manual-update-required` marker for now ([updates](updates.md)). How to write a migration is in [writing migrations](../development/migrations.md).

**Startup check.** Services start only on the schema versions the installed release runs on ([16.3](../../tool-blueprint.md#163-startup-preflight)). The package migrates the databases when you install a release with `apt install`. If it says `NOT FINISHED`, follow [its message](updates.md#when-a-configuration-file-is-refused) before you start or restart anything.

**Destructive migrations.** A migration that removes or rewrites data needs two flags: `--allow-destructive` (you mean it) and `--backup-confirmed` (you have kept the backup that `vakr db migrate` just wrote, preferably off the host). vakr re-verifies that backup before it continues. A fresh install has nothing to destroy, so it needs neither flag.

**Interrupted migrations (MIG-003).** If the host loses power or the process is killed mid-migration, the `in_progress` row survives and `vakr db status` reports `interrupted`:

- If the migration was transactional, SQLite has already undone its work. Run `vakr db migrate` again.
- If it was not transactional (rare: only statements SQLite refuses inside a transaction, such as `VACUUM`), it may be partly applied, and vakr refuses to continue. Restore the backup that `vakr db migrate` wrote just before it started (see [restore](#restore)), then run `vakr db migrate` again. The status output repeats the migration's own recovery notes.

Never edit `schema_migrations` by hand. vakr compares it with the migrations it ships and refuses a history it did not write.

## Backup

Run `sudo vakr db backup` whenever you want a copy. It uses SQLite's online backup API, so services keep running and the copy is consistent. Before the copy is given its final name, vakr checks that it opens, passes `PRAGMA quick_check`, and is at the expected schema version. `vakr db migrate` takes the same backup of each database it is about to migrate. Self-update puts the metadata database and `/etc/vakr` in [its own archive](updates.md#files) before every update.

A telemetry backup is as large as the telemetry file, about 40 GB at the MVP workload, and takes several minutes. The 100 GB volume has room for one copy beside the live file; move older copies off the host. If space is short, back up the metadata only (`sudo vakr db backup metadata`): it is small, and it is what you cannot rebuild, whereas telemetry is history.

Copy backups off the host on your normal schedule. A backup of `metadata.db` alone is not enough for [a clean installation](#restore-to-a-clean-installation). It does not hold these:

| Not in the backup | Where it comes from |
|---|---|
| `/etc/vakr/`: `config.toml`, `conf.d/`, `inventory.toml`, `policies.toml` and the trusted CAs | Your copy of the directory (below). |
| `/etc/vakr/secrets/`: `credentials.toml` and, on two positions, `replication.token` | The same copy. vakr never prints a secret, so a lost one must be set again on the devices or issued again. |
| What the collectors measured | A backup of `telemetry.db`. Without one, the graphs begin at the restore. |
| Observations that still wait in the [spool](spool.md) | Nowhere: they are lost with the host. |
| The collector's UUID, in `/var/lib/vakr/collector/identity.json` | The metadata has it too. A collector without this file takes the UUID that its name has in the metadata, so [keep the name](#restore-to-a-clean-installation). |
| `/var/lib/vakr/auth.key` | vakr makes a new one ([users](users.md#where-the-secrets-live)). Accounts and passwords stay. |
| `/var/lib/vakr/inventory/`: the last bundle, if [hirdir gives the inventory](inventory.md#taking-the-inventory-from-hirdir) | hirdir: pull it again. |
| Members of `vakr-admin` and `vakr-view`, `net.ipv4.ping_group_range`, the units' drop-ins in `/etc/systemd/system/`, the reverse proxy and its certificate | The setup of the host ([installing](install.md#first-run)). |

Copy the configuration too, and a list of the devices with their UUIDs, to compare after a restore:

```sh
sudo sh -c 'umask 077; tar -C / -czf /root/vakr-etc.tar.gz etc/vakr'
sudo sh -c 'vakr inventory list --all --json >/root/vakr-devices.json'
```

The first file holds the SNMP credentials. Give it stronger protection than the database backups.

## Restore

To put a backup back on the host it came from, follow these steps. They are for `metadata.db`; for `telemetry.db`, write `telemetry` for `metadata` in steps 2 to 4. After the loss of a host, see [the clean installation](#restore-to-a-clean-installation).

1. Stop vakr: `sudo systemctl stop vakr.target`. If you use the timers, stop them as well, and start them again at the end: `sudo systemctl stop vakr-update.timer vakr-inventory.timer`.
2. Find the backup with `sudo ls /var/lib/vakr/backups`, and check it: `sudo vakr db status --database /var/lib/vakr/backups/metadata-<time>.db`. It should report `current`, or `pending` if the backup came from an older release.
3. Move the current files aside, including the WAL. A WAL left beside the restored file would be applied to the wrong database.

   ```sh
   sudo mkdir /var/lib/vakr/broken
   sudo sh -c 'mv /var/lib/vakr/metadata.db* /var/lib/vakr/broken/'
   ```

   If `broken` exists from an earlier restore, use another name. For the second database of one restore, leave out `mkdir`.

4. Put the backup in place: `sudo install -o vakr -g vakr -m 0640 /var/lib/vakr/backups/metadata-<time>.db /var/lib/vakr/metadata.db`.
5. Run `sudo vakr db status`, and `sudo vakr db migrate` if it reports pending migrations.
6. Start vakr: `sudo systemctl start vakr.target`.
7. [Check the data and the identity](#check-after-a-restore). When all is well, delete the old files: `sudo rm -r /var/lib/vakr/broken`.

The restore keeps every UUID, so dashboards, history, and telemetry still match their devices and interfaces. A device or an interface that is newer than the metadata backup is not in it. It gets a new UUID when it is added or discovered again, and its older history no longer shows. (A device that hirdir knows by its UUID keeps it; its interfaces do not.) Restoring an older telemetry backup leaves a gap from the backup time to the restore; the collectors and the peer's replication fill only what they still hold.

**On two positions,** restore the metadata on the primary only: the peer copies the older records within a minute. The peer's own copy is newer than any backup, so [promote the peer](two-positions.md#losing-the-primary) instead if you can.

## Restore to a clean installation

Use these steps when the old host is lost. You need a backup of `metadata.db` and your copy of `/etc/vakr` ([what a backup does not hold](#backup)). A backup of `telemetry.db` is optional.

**On two positions, don't restore first.** The other node has the metadata already. If the primary is lost, [promote the peer](two-positions.md#losing-the-primary). Then set up the new host [as a peer](two-positions.md#setting-up-the-peer), under a `scheduler.collector_name` that [no collector has yet](two-positions.md#two-collectors-of-one-name).

1. Make sure that vakr does not run on the old host, and can't start there again. Two collectors with one UUID would each write a part of the same history.
   - If the host still runs: `sudo systemctl disable --now vakr.target vakr-collector.service vakr-api.service vakr-inventory.timer vakr-update.timer`.
   - If it is down but may come back, keep it switched off or off the network. vakr starts when it boots.
2. [Install vakr](install.md) on the new host: the release that wrote the backup, or a newer one. Don't start a service yet, and leave out `vakr setup`: the accounts are in the backup.
3. Copy the backups, `vakr-etc.tar.gz` and `vakr-devices.json` to `/root` on the new host. Then put each backup where vakr may read it:

   ```sh
   sudo install -o vakr -g vakr -m 0600 /root/metadata-<time>.db /var/lib/vakr/backups/
   ```

4. Put the configuration back and check it. The second command changes only files of an older format.

   ```sh
   sudo tar -C / -xzpf /root/vakr-etc.tar.gz
   sudo vakr config upgrade
   sudo vakr config validate
   sudo vakr credentials check
   ```

   If the new host has another address, the configuration may still name the old one. Correct `snmp.source_ipv4`, `snmp.source_ipv6` and `api.listen_address` where they are set. Permit the new address in [each device's SNMP access list](snmp.md#preparing-cisco-ios-xe-devices).

5. Restore the metadata with steps 2 to 5 of [Restore](#restore), on the empty database that the installation made. If you have a telemetry backup, do the same with it.
6. Read the collector's name: `sudo vakr acceptance gaps --window 1h | grep '^collector '` prints `collector NAME:` for each collector in the metadata. The name of this host's collector is `scheduler.collector_name`, or by default the host's short name (`hostname -s`).
7. **If the two names differ, set the old one** before the first start. Run `sudo vakr config edit config.toml` and add this. The command then suggests a restart: leave that for step 9.

   ```toml
   [scheduler]
   collector_name = "vakr-old"
   ```

   Under another name the collector registers as a new one with a new UUID. The old data then belongs to another collector: the traffic graphs begin again, and the views show a second position that no longer reports.
8. Look for an identity from an earlier start on this host: `sudo ls /var/lib/vakr/collector`. On a clean installation this directory does not exist yet. If it holds `identity.json`, move that file away, because it wins over the name: `sudo mv /var/lib/vakr/collector/identity.json /root/`.
9. Start vakr: `sudo systemctl enable --now vakr-collector.service vakr-api.service vakr.target`.
10. If hirdir gives the inventory, get its bundle again: `sudo vakr inventory pull`. Read `sudo vakr inventory plan`, then run `sudo vakr inventory apply`: with `apply = "auto"`, the timer waits for this first one.
11. Enable the timers that the old host used: `sudo systemctl enable --now vakr-update.timer vakr-inventory.timer`.
12. [Check the data and the identity](#check-after-a-restore). When all is well, delete the copy of the secrets: `sudo rm /root/vakr-etc.tar.gz`.

**To test a backup only,** use a spare host and stop after step 8. `sudo vakr status` and the first four checks below read the databases without a service. So the test polls no device, and it asks nothing of the other position or of hirdir. The spare host now holds the SNMP credentials: when you are done, run `sudo apt purge vakr` and `sudo rm /root/vakr-etc.tar.gz`.

**If you started under a wrong name,** stop vakr, move `identity.json` away as in step 8, and do steps 5 to 9 again. That start added a second collector to the metadata, and only the restore takes it out. Its spool stays, so `vakr check health` says "(2 spools)" and "(2 collectors)". That does no harm.

## Check after a restore

Run these commands in this order. Wait two poll intervals after the start, about two minutes, before the checks of the running collector.

| Check | Command | Good output |
|---|---|---|
| Both files are sound | `sudo vakr db status` | `current` and `integrity: ok` for each database, and exit status 0. |
| The accounts are there | `sudo vakr user list` | Each account, with its role. |
| The devices kept their UUIDs | `sudo sh -c 'vakr inventory list --all --json \| diff /root/vakr-devices.json -'` | Nothing. Each line that differs is a change made between the backup and the list, or a rediscovery since. |
| The inventory file matches | `sudo vakr inventory plan` | `no changes`. Else read the plan before any `vakr inventory apply`: it disables each device that the file lacks. With hirdir, `no bundle yet` means that you must pull it first. |
| The collector kept its identity | `sudo cat /var/lib/vakr/collector/identity.json`, then `sudo vakr status` | The old name in `name`. The second line of `vakr status` names each collector, by `node.position` if you set one: only those that you know, and this host's is `healthy`. |
| Polling works | `sudo vakr status` | Each device as before the loss, and an age of about one poll interval. |
| The interfaces kept their UUIDs | `sudo vakr interface review list` | `no open identity reviews`, or only reviews that you know. |
| vakr itself is well | `sudo vakr check health` | `VAKR OK`. |

After a restore of `telemetry.db`, check these too:

| Check | Command | Good output |
|---|---|---|
| Every partition is sound | `sudo vakr db status telemetry --full` | `integrity: ok (PRAGMA quick_check)`. On a 40 GB file this takes several minutes. |
| The history is back | `sudo vakr acceptance gaps --window 7d` | Each gap has a cause that you know. The time from the backup to the start is a gap of each device. Its cause is `host_restarted` on a new host, and `collector_stopped` if the host has not restarted since the backup. The last line says `PASS`. The report leaves out the last five minutes ([acceptance reports](acceptance.md)). |
| The graphs show it | An interface's page in the web UI, with a range that starts before the backup | The traffic up to the backup, a gap, and the traffic since the start. The gap is empty, never zero. |

Current state needs no step of its own: vakr reads it from the observations. The collector builds the [ranking projection](rollups.md#ranking-projection) again at its first start.

## Integrity checks

`vakr db status` and the health checks run `PRAGMA quick_check`. On `metadata.db` it takes well under a second at MVP size and covers the whole file. On `telemetry.db` the default covers the dictionaries, catalog, and staging tables; `vakr db status telemetry --full` checks every partition.

If `quick_check` fails, stop vakr, copy all three files of that database (`.db`, `-wal`, `-shm`) somewhere safe for the developers, and [restore](#restore) the newest good backup. Damage usually means a disk or filesystem fault, so check the disk before you trust the host again.

## Newer schema refused

`vakr db status` exits 2, and the service refuses to start, with a message such as:

```text
schema 2 was written by a newer vakr release; this release supports up to 1. Do not run this release on it: reinstall the newer release, or restore the backup taken before the upgrade
```

This happens when an older vakr runs against a database that a newer release has already migrated. Common causes are a manual downgrade, a rollback that skipped the database, or a database copied from a newer node. The older release cannot know what the newer migration changed, so it does not touch the file (MIG-004). For telemetry, the message says "its migration NNNN is breaking" when that is the reason; a newer telemetry schema with only additive changes is not refused at all (see [read-compatible telemetry](#migrations)). Do one of the following:

- **Go forward.** Reinstall the newer release, for example with `vakr self-update --version <newer>`.
- **Go back.** Restore the backup from before the upgrade. `vakr self-update --rollback` restores self-update's pre-update archive (UPD-005). Otherwise use the `<name>-<time>.db` that `vakr db migrate` wrote before it migrated (see [restore](#restore)). Changes made after the upgrade are lost.

Other refusals name their cause: "not a vakr metadata database" or "not a vakr telemetry database" means the path points at another file, and "differs from this release's" means a different build migrated the database. In both cases, check the path, then restore a backup.

## Going back before telemetry schema 3

Telemetry schema 3 (`0003_replication.sql`) adds observation replication's log and cursors ([two positions](two-positions.md#observation-replication)). It is additive, so a release with read-compatible versioning keeps running on it after a rollback. Releases from before read-compatible versioning (0.3.x) refuse it, so the release that adds it carries `manual-update-required`. To go back to such a release, remove schema 3 first. The two tables hold only the replication bookkeeping; every observation, local or replicated, stays:

Telemetry schema 4 (`0004_interface_status.sql`) adds interface status records (E.35): one table, `obs_ifstat_hot`, that holds an interface's status each time Stage 1 finds it changed. It is additive and older releases never read it, so a rollback needs nothing. Its rows stay in that table (the staging mover leaves them), retention deletes them behind the native horizon, and replication serves them with their poll's SNMP observation instead of logging them.

Telemetry schema 5 (`0005_health_measures.sql`, E.45 #38) adds six columns to `obs_health_hot`: the kernel boot ID, the collector's and the host's CPU, and the collector's and the host's memory (E.45 #37, #38). It is additive: the previous release reads and writes the table by column name and never sees the new columns, so a rollback needs nothing. From this schema on, health reports stay in `obs_health_hot`, as status records do. The day partitions they had before keep their rows until retention drops them, and read the new columns as missing. Health reports are still logged for replication, so the peer gets the measures.

Telemetry schema 6 (`0006_interface_discards.sql`, E.57) adds dropped packets to the interface samples: six columns of `obs_iface_hot`, a mark in `partition_catalog`, and the table `vocab_code_added` with the codes of the two new rollup metrics. It is additive, so a rollback needs no step from you. It loses a few drops: the older release moves the samples that still stand in staging without their new columns, up to about 17 minutes of them. The rest of those samples stays. The collector adds the six columns to a day partition when it writes there, today's included, which takes less than 0.01 s whatever its size. Older day partitions stay as they are and read the drops as not measured, until retention drops them.

Telemetry schema 7 (`0007_latency_usual.sql`, E.60 #9 and #24) adds two tables. `latency_usual` has the usual latency of each device at each collector. `rollup_late` marks the quarter-hours that got results after their rollup, so that the collector rolls them up again. It is additive, and older releases never read either table, so a rollback needs nothing. The collector works the usual latency out from the rollups at its first hourly pass, so the figures are there within minutes of the update. Each node works them out for itself.

Telemetry schema 8 (`0008_port_newest.sql`, E.69) adds an index of `obs_iface_hot` by interface, so that a graph finds the samples in staging without reading all of them. It also adds two tables: `port_newest`, with the newest sample of each interface at each collector, and `port_newest_mark`, which says up to which write those rows are right. It is additive. An older release writes samples and never sees the tables, so a rollback needs nothing. After the next update vakr sees from the marks that samples came in between, reads the samples themselves, and the collector builds the rows again at its start. That takes a moment at 1,600 interfaces, and about 6 s at 78,000. Add about 5 ms for each interface and collector that is up and carried no traffic in the stored days. Polling goes on meanwhile, and the new results are written after it ([what the collector does](collector.md#what-the-collector-does-while-it-runs)).

```console
$ sudo systemctl stop vakr-collector vakr-api
$ sudo -u vakr /opt/vakr/venv/bin/python -c 'import sqlite3; c = sqlite3.connect("/var/lib/vakr/telemetry.db"); c.executescript("BEGIN; DROP TABLE repl_log; DROP TABLE repl_cursor; DELETE FROM schema_compat WHERE version = 3; DELETE FROM schema_migrations WHERE version = 3; COMMIT;")'
```

Then install the older release. Upgrading again applies schema 3 with an empty log, whose sequence numbers start again at 1. The other node sees that this log is shorter than the cursor it holds and reads it again from the start, so it receives everything ingested after the upgrade. This node also pulls the other's log again from the start, and skips what it already holds. Observations ingested while the older release ran are not in any log, so the other node never receives them.
