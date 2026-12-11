# ADR-039: One master time zone for the whole application

| Field | Value |
|---|---|
| Status | Accepted 2026-12-10 (the Architect's decision). Two points wait for the Architect to confirm; see "Points to confirm" |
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
  The host's zone plays no part. A name the host's tz database does not know gives `UTC`;
  only an unvalidated configuration can hold one, and the zone shown then says `UTC`.
- **A site's zone** (`Site.timezone`) is information only. Graphs name it beside the master
  zone when the subject's site has one.

### 2. Where it holds

Every time shown to a person is in the master time zone, on the 24-hour clock, with the
zone named:

- **Web UI.** A single time carries the zone's short name, such as
  `2026-12-10 14:03:22 EST`. A graph says "Times in America/New_York" once. A custom graph
  range is typed in the master time zone, named beside the fields.
- **TUI and command-line text.** A time reads `2026-12-10 14:03:22 EST`. Table headings no
  longer say "(UTC)".
- **Operator-facing event times:** the overview's events, identity reviews, operations,
  kiosk and replication tokens, migrations, acceptance reports, and the node status and
  promotion.

### 3. File names

The Architect, 2026-12-10, as in hirdir: file names use the master time zone too. This
replaces an earlier draft that kept them in UTC.

- **The form** is hirdir's: the time in the master time zone with its offset from UTC,
  `20261112T210000-0500` (`%Y%m%dT%H%M%S%z`). The offset keeps two names apart in the hour
  that comes twice when clocks go back.
- **Where:** `vakr db` backups (`metadata-<time>.db`), self-update's `pre-update-` and
  `pre-rollback-` archives, the configuration backups in `/var/lib/vakr/config-backups/`,
  and the names of graph and ranking downloads.
- **Order.** Such names do not sort by time as text. No code reads a time from a name:
  self-update orders its archives by modification time, for pruning and for rollback alike.
- **Older names** need no support (the Architect, 2026-12-10). They still match the same
  patterns and are ordered the same way, because nothing reads their text.
- **Portable tools** (`vakr.lifecycle`, blueprint 29) do not read vakr's setting. They take
  the zone from their caller: an aware time for configuration backups, and `Layout.zone`
  for self-update.

### 4. What stays in UTC

- Storage (TIME-001), the API (TIME-004), `--json` output, the content of CSV and JSON
  exports (`time_utc`), and logs.
- Text that vakr stores or hands to other programs: audit summaries, health-check
  messages, and the update state file.
- The field kit's bundles and their names. The kit runs before vakr is installed, so it has
  no master time zone, and the inbox reads its names.
- Telemetry partition tables (`<family>_dYYYYMMDD`) and acceptance-report days: they count
  UTC days.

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
- **An empty zone is refused at version 2.** The option has the pattern
  `^[A-Za-z0-9_+/-]+$`, so a file written for this release must name a zone. A zone that is
  not empty is still checked against the tz database.

## Points to confirm

1. **Field-kit names stay in UTC** (decision 4). The kit has no setting to read before
   vakr is installed. Changing it means a new option on the kit and a change to the inbox.
2. **Stored and monitoring text stays in UTC** (decision 4): audit summaries and
   health-check messages. vakr keeps the first and hands the second to monitoring systems;
   a few of them name a time.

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
  orders by modification time; a person who sorts a directory listing by name may be misled
  in the repeated hour.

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

## Test changes

TIME-T01 to TIME-T09 (blueprint 19.7): the zone's source, the migration, the session
answer, file names and the repeated hour, command-line text, the web store and formats, and
the pages in a browser set to another zone.

## Documentation changes

- Blueprint TIME-002, TIME-003, 12.6, Appendix E.28 decision 6, and the test table.
- `docs/operations/configuration.md` (generated), `web-ui.md`, `status-and-tui.md`,
  `database.md`, `updates.md`, `kiosk.md`, `users.md`, `two-positions.md`, and
  `docs/features.md`.
- `docs/traceability.md`.

## Rollback and revisit criteria

- Set `time.timezone = "UTC"` to show UTC everywhere.
- Revisit if the sibling tools change their rule, or if people need their own zone beside
  the master time zone.
