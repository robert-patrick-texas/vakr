# ADR-039: One master time zone for the whole application

| Field | Value |
|---|---|
| Status | Accepted 2026-12-10 (the Architect's decision) |
| Date | 2026-12-10 |
| Decides | In which zone vakr shows a time to a person, where that zone comes from, how the web UI learns it, and which times stay in UTC |
| Requirements | Blueprint 8.13 (TIME-001 to TIME-004), 12.6, Appendix E.28 decision 6; CFGM-002 |
| Related | hirdir decision D-61; sunstone's time zone rule of 2026-12-10; ADR-031 (breaking changes before enterprise readiness) |

## Context

The Architect, on 2026-12-10: vakr gets one master time zone for the whole application, the
same for every person and every view, as the two sibling tools have.

- **hirdir, decision D-61:** "Every time is shown in the application's time zone, with the
  zone named, so that everybody refers to the same time whatever zone they are in. It is the
  `time_zone` setting, America/New_York by default. This holds for the web UI, the command
  line and the names of backup files. Storage and the API keep UTC."
- **sunstone (2026-12-10):** "Sunstone shows every time in one zone, the `time_zone`
  setting: America/New_York unless an organization sets another. The server keeps and sends
  every time in UTC. The browser shows each in the zone shown, never in its own zone, so two
  people who name a time mean the same moment. Times are on the 24-hour clock, and graphs,
  the time slider, and a time in full name their zone. A site's own `time_zone` is
  information only. A time typed into a form is read in the zone shown, named beside the
  field."

Where vakr stood:

- `time.timezone` was empty by default, and empty meant the host's zone (`TZ`, then
  `/etc/localtime`). Two hosts set up differently showed different times.
- Graphs used the zone the API named, but four web pages showed UTC, and the kiosk expiry
  notice and the stale-data notes used the browser's own zone.
- `vakr status` and the TUI used the zone. Other commands printed UTC, ISO 8601 text, or
  times with no zone at all.
- Backup and export file names carried UTC times.

## Decision

### 1. One zone, from one setting

- **The source.** The master time zone is `time.timezone`, `America/New_York` by default.
  The host's zone plays no part. A name that is not an IANA zone in the host's tz database,
  such as `localtime`, `posixrules` or `Factory`, gives the default zone, America/New_York.
  Only an unvalidated configuration can hold one. A command then writes the reason and the
  zone it used to stderr.
- **A site's zone** (`Site.timezone`) is information only. Graphs name it beside the master
  zone when the subject's site has one.

### 2. Where it holds

Every time shown to a person is in the master time zone, on the 24-hour clock, with the
zone named:

- **Web UI.** A single time carries the zone's short name, such as
  `2026-12-10 14:03:22 EST`. A graph says "Times in America/New_York" once. A group of small
  interface graphs says it once above them (the Architect, 2026-12-13). A custom graph
  range is typed in the master time zone, named beside the fields.
- **TUI and command-line text.** A time reads `2026-12-10 14:03:22 EST`. Table headings no
  longer say "(UTC)".
- **Operator-facing event times:** the overview's events, identity reviews, operations,
  kiosk and replication tokens, migrations, acceptance reports, and the node status and
  promotion.
- **Messages people read in other programs.** `vakr check health` summaries, which people
  read in CheckMK or Nagios: the rollup frontier, the time of the last update, and the
  two-primaries text. The update and CA error texts, such as `resets at 14:03 EST` and
  `expired on 2026-12-10 09:00 EST`.
- **Text written once for a person:** audit summaries, such as
  `created kiosk token noc-wall, expires 2027-01-09 14:03:22 EST`, and the acceptance
  reports' notes.
- **The parallel-run comparison report** (`tools/acceptance`): its Markdown named each
  time in `[report] timezone`, `America/New_York` by default. Removed with the compare
  tooling (blueprint E.51 #26).

**What stays in UTC.** A value that code stores or reads back stays UTC ISO 8601: a state
file, a record, an ISO time in JSON, a value a check compares. It is converted only where
it is shown. A text written once for a person is written in the master time zone, with
the zone named (the Architect, 2026-12-10).

### 3. File names

The Architect, 2026-12-10, as in hirdir: file names use the master time zone too. This
replaces an earlier draft that kept them in UTC.

- **The form** is hirdir's: the time in the master time zone with its offset from UTC,
  `20261112T210000-0500` (`%Y%m%dT%H%M%S%z`). The offset keeps two names apart in the hour
  that comes twice when clocks go back.
- **Where:** `vakr db` backups (`metadata-<time>.db`), self-update's `pre-update-` and
  `pre-rollback-` archives, the configuration backups in `/var/lib/vakr/config-backups/`,
  the names of graph and ranking downloads, and the field kit's bundles
  (`vakr-field-<host>-<time>.tar.gz`). A zone east of UTC puts `+` in a name, such as
  `20261112T030000+0100`; the field inbox accepts it.
- **Order.** Such names do not sort by time as text. No code reads a time from a name:
  self-update orders its archives by modification time, for pruning and for rollback alike;
  the field inbox takes waiting bundles by file time; the comparison tool reads bundles by
  the `created_utc` of their manifests.
- **Older names** need no support (the Architect, 2026-12-10). They still match the same
  patterns and are ordered the same way, because nothing reads their text.
- **Portable tools** (`vakr.lifecycle` and `tools/`, blueprint 29) do not read vakr's
  setting. They take the zone from their caller or their own configuration: an aware time
  for configuration backups and CA checks, and `Layout.zone` for self-update and its
  release lookups. The field kit takes `--timezone`, which `vakr field collect` sets to
  `time.timezone`; a run before vakr is installed uses the kit's `fieldkit.toml` value,
  `America/New_York`. The comparison tool reads `[report] timezone` from `acceptance.toml`.

### 4. What stays in UTC

- Storage (TIME-001), the API (TIME-004), `--json` output, the content of CSV and JSON
  exports (`time_utc`), and logs.
- State files and records that code reads back: the update state file, the replication
  records, a field bundle's `created_utc`, and the comparison tool's JSON report.
- Telemetry partition tables (`<family>_dYYYYMMDD`): they count UTC days.
- **One exception among the texts people read:** the "UTC day" lines of
  `vakr acceptance schedule`: its per-day drift rows and the drift check's count of days.
  The MVP-ACC-01 judge counts UTC days, so each row names the day the verdict counts.
  Shown in another zone, a day's row would not match the day that was judged.

### 5. How the browser learns the zone

The session answer carries `timezone`, the zone's IANA name: `GET /api/v1/auth/session`,
the sign-in answer, and the kiosk exchange. Every page loads it, so no extra request or
endpoint is needed. The web UI reads it in one place, `masterZone()` in the session store.
Graph and ranking answers still name the zone in `window.timezone`; it is the same zone.

### 6. The configuration migration

- **Migration 1 to 2** maps an empty `time.timezone` to `America/New_York`, with
  `map_values`, which works on a string option. A file at version 1 loads at once, migrated
  in memory; `vakr config upgrade` writes the change and keeps the line's comment.
- **`config_version` is 2.**
- **An empty zone is refused at version 2.** The zone check requires a name from the
  host's list of IANA zones (`zoneinfo.available_timezones()`, without `Factory`). The
  option has no pattern.

## Points settled

The first draft kept two groups of times in UTC and asked the Architect to confirm. His
rule of 2026-12-10 covers both: every time a person sees is in the master time zone.

1. **Field-kit names** use the master time zone (decision 3). The kit gained `--timezone`
   and a default in `fieldkit.toml` for runs before vakr is installed.
2. **Health-check messages and audit summaries** use it too (decision 2). What code stores
   or reads back stays UTC (decision 4).

## Alternatives

- **Each person's own zone, or the browser's.** Rejected. Two people would name two times
  for one moment, which is what the Architect's decision prevents.
- **The host's zone by default.** Rejected. The time shown would depend on how a server was
  set up, and the sibling tools default to `America/New_York`.
- **UTC everywhere.** Rejected. Operators work in local time, and hirdir and sunstone show
  it.
- **File names in UTC.** The first draft; replaced by the Architect's decision of
  2026-12-10 (decision 3).
- **A separate endpoint for the zone.** Not needed: every page already loads the session.

## Rationale

One zone, from one setting, is the simplest rule that lets people at different sites talk
about the same moment. Naming the zone beside each time makes daylight saving time and a
non-default zone plain to the reader.

## Benefits

- vakr, hirdir and sunstone show the same time for the same moment.
- A time on a page, in a terminal, and in a file name reads the same.
- Nothing depends on the host's or the browser's zone settings.

## Risks

- **A changed default.** A host that relied on its own zone now shows `America/New_York`.
  The changelog tells operators to set `time.timezone` to keep another zone.
- **Short names differ for some zones.** Python writes `CET` for Europe/Berlin; a browser
  writes `GMT+1`. Both name the zone; the graph label gives the full IANA name.
- **Names that do not sort.** A name with an offset does not sort by time as text. Code
  orders by modification time or by the manifest's `created_utc`; a person who sorts a
  directory listing by name may be misled in the repeated hour.
- **Monitoring text.** A tool that parsed a time out of a health-check summary breaks.
  Summaries are for people; performance data carries the numbers.

## Security impact

None. The zone is a setting, not a secret; only signed-in callers and kiosk displays see
the session answer.

## Performance impact

None to speak of. A command reads the configuration once more to learn the zone.

## Compatibility and migration impact

- Configuration: migration 1 to 2 (decision 6). Breaking changes are allowed before
  enterprise readiness (ADR-031); configuration migrations stay mandatory.
- API: the session answer gains a required `timezone` field; nothing is removed.
- File names change form. Rollback to an earlier release still finds the newest archive,
  because every release orders archives by modification time.
- Field bundles from an older kit (`...T101500Z`) still process, in the order they arrive.
  The comparison tool's configuration gains `[report] timezone`.

## Test changes

TIME-T01 to TIME-T15 (blueprint 19.7). TIME-T01 to TIME-T09: the zone's source, the
migration, the session answer, file names and the repeated hour, command-line text, the web
store and formats, and the pages in a browser set to another zone. TIME-T10 to TIME-T12:
the zone check, its fallback, and the warning on stderr. TIME-T13 to TIME-T15: field-bundle
names and their order, the messages and summaries people read, and the comparison report.

## Documentation changes

- Blueprint TIME-002, TIME-003, FIELD-003, 12.6, Appendix E.28 decision 6, E.34, and the
  test table.
- `docs/operations/configuration.md` (generated), `web-ui.md`, `status-and-tui.md`,
  `database.md`, `updates.md`, `kiosk.md`, `users.md`, `two-positions.md`, `rollups.md`,
  `field-data.md`, and `docs/features.md`; `tools/fieldkit/README.md` and
  `tools/acceptance/README.md`.
- `docs/traceability.md`.

## Rollback and revisit criteria

- Set `time.timezone = "UTC"` to show UTC everywhere.
- Revisit if the sibling tools change their rule, or if people need their own zone beside
  the master time zone.
