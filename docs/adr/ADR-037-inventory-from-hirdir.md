# ADR-037: Inventory from hirdir: common keys, shared fields, and circuits

| Field | Value |
|---|---|
| Status | Proposed 2026-11-26, revised 2026-12-12 and 2026-12-13. Agreed tentatively on 2026-12-13: the Architect expects adjustments once hirdir and vakr work together. Each choice that the Architect has made since is marked with its date. The Architect set the direction: hirdir, vakr and sunstone move toward common keys for a device, a site and an operator, and share circuit IDs in all their forms, with the same fields holding the same content in each project. The other details below are proposals for the Architect to review. **When:** in two parts (decision 8), the first before vakr's production install, so that production starts on the shared names and no production data is migrated for them (the Architect, 2026-11-26: "a, renames before the production install") |
| Date | 2026-11-26 |
| Decides | Which keys vakr carries from hirdir; which of vakr's fields take hirdir's names; how regions and sites nest; how a WAN circuit is described; how vakr takes its inventory from hirdir and reports back to it; who decides what, alone and with hirdir; what other tools read vakr with |
| Requirements | Blueprint 1.2 (source of configuration truth), 2.4, 3.2, 3.3, 7.1, 8.2 (META-001, META-006 to META-010), 8.17 (API-003), 11.2, 14, 15.1, 22, Appendix E.26, E.30, E.37, E.38; SEC-008, API-T08 |
| Related | hirdir's [Integrations](https://github.com/robert-patrick-texas/hirdir/blob/main/docs/integrations.md) page and its P-329 to P-341 and P-346 to P-352; sunstone's SI-01 to SI-10; [ADR-038](ADR-038-observed-hardware-and-object-sets.md) |

## Context

hirdir is the Architect's inventory. It holds regions, sites and locations; devices, stacks
and clusters; the catalog of models; operators and contacts; and circuits. sunstone is
the Architect's network map. vakr holds a thin copy of some of those facts:
- sites, with no coordinates, no locations inside them, and the region as free text;
- devices, by a unique `name`;
- WAN circuits, as free text on one interface: `provider`, `circuit_id`,
  `contracted_bps`.

Today all three are typed by hand into `inventory.toml`, into a CSV or TOML import, or
through the admin API.

The Architect, on 2026-11-26: "The goal is to shape these projects to move toward one
another to enable integration and move to common approaches where it makes sense,
ultimately toward a common reference keys for a device, a site, an operator. Circuit ID
in all its forms should be shared across each project, carrier/provider circuit ID,
enterprise circuit ID, same fields with same content across the tools/projects."

The Architect gave three more points that day:
- **Places nest as in hirdir.** Devices go into locations, locations into sites, and
  sites into regions.
- **Regions and locations are built with this ADR, not before.** Until then vakr has
  sites alone, with `region` as free text (E.37, decision 12).
  On 2026-12-12 the Architect chose a simpler form: vakr ignores locations, and rolls
  devices up to sites (decision 2).
- **vakr may be subordinate to a source of truth.** When it is, how devices are added,
  removed and given a site must be looked at again. vakr has no mode setting. What it
  does today is the standalone behaviour.

Three facts from the code shape this ADR:
- **No external reference.** No vakr record has a field for an outside key. A
  caller-supplied `uuid` in `inventory.toml` and in an import is the nearest thing.
- **No machine reader.** The only machine credentials are kiosk tokens (`vkk_`), which
  read everything, and replication tokens (`vkr_`). A kiosk token had the operator role
  then; it is a viewer since Appendix E.45 #7. The integration reader of §3.2 and API-003
  is not built.
- **Lists change order while being read.** Device and interface lists are ordered by
  live status (E.30), so a row can move between pages while a reader walks them.

## Decision

### 1. Keys

- **Sites and devices carry their HID.** A site and a device carry `hid`: the HID of the
  record in hirdir, a lower-case UUIDv7. It is read-only, and set only by the inventory
  source.
- **References carry the other record's HID.** References to hirdir records are named
  `<name>_hid`: `site_hid`, `operator_hid`, `circuit_hid`, `carrier_hid`, and
  `catalog_entry_hid` (ADR-038).
- **A device's `hid` names the managed node.** That is a hirdir item that stands alone,
  or a stack or cluster managed as one device, named by the group's HID.
- **`hid` is a reference, not identity.** META-001 is unchanged: vakr's own `id` is the
  device's identity, and its history hangs on it. When hirdir records a replacement of a
  device that stands alone, the next pull gives the vakr device the new item's `hid`.
  The device and its graphs stay as they are.
- **vakr also sends its own key** (the Architect, 2026-12-12). Every record in vakr's API
  has vakr's own `id` beside `hid`. A tool can then keep vakr's `id` where there is no
  hirdir. vakr itself stores no other tool's key but `hid`.
- **`hid` is unique and can be looked up.** It is unique among devices that are not
  retired. `GET /api/v1/devices?hid=` finds a device by it, and `device-lookup?key=`
  accepts it beside the name and the UUID.

### 2. Shared fields under hirdir's names

A field that vakr and hirdir hold for the same fact takes hirdir's name, in vakr's
model, files and API. vakr's own fields keep their names: `address`, `credential`,
`admin_state`, intervals, `interest`, `sticky`, `capacity_override_bps`.

| Record | Now | Proposed |
|---|---|---|
| Site | `timezone` | `time_zone`, an IANA name, from hirdir's `sites.time_zone` |
| Site | `region` (free text) | `region_hid`, and `region`: hirdir's name for that region |
| Region | (none) | a record of its own: `code`, `name`, `parent_region_hid` |
| Site | `code`: may repeat, and a blank one is filled with the name in capitals | `code`: unique without regard to case, and a blank one stays blank (the Architect, 2026-12-12) |
| Device | `site` (by name) | `site_hid`: the site of its location in hirdir. A hand-written file may still name the site |
| Device | (none) | `hostname`, `fqdn` from hirdir, shown beside `name`, which is hirdir's name in force |
| Device | (none) | `operator_hid` and `operator` (the operator's label). Device lists filter by them, and rankings group by them |
| Region, site, device, circuit | (none) | a link to the record in hirdir, built from hirdir's address in the configuration and its page for that kind of record. One template with `{hid}` can't do it: hirdir has a different page for each kind (corrected 2026-12-13) |

vakr holds no owners, contacts or people. A page that needs them links to hirdir.

**Places: a device is at a site, and a site is in a region.** Regions become records.
Locations do not (the Architect, 2026-12-12):

- **vakr ignores locations.** hirdir puts a device in a location, and a location at a
  site. vakr takes the site alone: the site of the device's location in force. The exact
  place, such as a room or a rack, is one click away, by the link to hirdir.
- **So the two never disagree on the level of detail.** "At site A" in vakr and "in
  location B at site A" in hirdir are the same site.
- **Nesting.** A site is in one region. A site typed by hand may have none, as today. A
  region may be inside another region, at most sixteen deep, and never inside itself.
- **Identity.** A region has vakr's own `id`, as a site has. vakr's records refer to each
  other by `id`, because a record typed by hand has no HID. The `_hid` fields stand
  beside it.
- **Names and codes.** A name is unique inside the region that holds it, as in hirdir, so
  two regions may each have a site of one name. The code tells them apart. A file or an
  import may give the name alone where one site has it. Otherwise it gives the code, or
  hirdir's path, such as `Americas > Central > Site-2`.
- **Sites with no code.** hirdir shares only sites that have a code (the Architect,
  2026-12-12).
- **Filters and rankings.** Device lists filter by region and site, and rankings group by
  them. A region includes every region inside it.
- **Retired, never deleted** (META-009). A region that still holds a site or a region in
  use cannot be retired. This extends the rule that sites have now (E.37, decision 14).
- **Left in hirdir:** locations, addresses, coordinates and contacts.

### 3. A circuit's fields, the same as hirdir's and sunstone's

An interface's circuit annotation becomes hirdir's block of circuit fields:

| Field | Content | Replaces |
|---|---|---|
| `circuit_hid` | the circuit's HID in hirdir | (none) |
| `enterprise_circuit_id` | the enterprise's own ID, one value for the whole circuit | (none) |
| `circuit_type` | from hirdir's list: `internet`, `mpls`, `point_to_point`, `dark_fiber`, `wavelength`, `voice`, `other`. A team can edit that list, so vakr keeps another type as hirdir writes it | (none) |
| `carrier`, `carrier_hid` | the primary carrier: a vendor's name and HID | `provider` |
| `carrier_circuit_id` | the ID the primary carrier gives the circuit, as the carrier writes it | `circuit_id` |
| `port_mbps`, `down_mbps`, `up_mbps` | the port's speed, and the download and upload rates the circuit is limited to, in Mbps, as the interface sees them. A blank rate takes the port's speed (note of 2026-12-16 below) | `contracted_bps` |

`is_wan_circuit` stays. `capacity_override_bps` stays, as vakr's own override of the rate
it computes utilization against.

**The primary carrier alone** (the Architect, 2026-12-12; hirdir P-347). A circuit may be
made of segments, each with a carrier of its own. hirdir keeps those, and sends only the
primary carrier, which answers for the circuit. So vakr has no list of the others.

**Which rate each direction uses** (the Architect, 2026-12-12). Traffic is downloaded into
an interface and uploaded out of it. So inbound traffic is compared with `down_mbps`, and
outbound traffic with `up_mbps`, on every interface. vakr has no `side`: an annotation
belongs to one interface, so its rates are already that interface's own.

hirdir keeps one record for both ends of a circuit, and a blank rate there means the port's
speed.

**Note of 2026-12-16** (the Architect). Until then vakr read hirdir's `down_mbps` as the
rate toward the A side, so the pull swapped the two rates for an interface on the Z side.
The swap is gone. hirdir's download is what an interface receives at every end of a circuit, so the pull takes the rates as given at the A
end and the Z end alike. A blank rate takes the port speed, in vakr too: one rate alone no
longer counts in both directions, and one rate with no port speed is refused. Migrations
keep today's numbers ([Appendix E.41](../../tool-blueprint.md#e41-shared-names-regions-site-codes-and-circuit-rates-adr-037-part-1)
decisions 12 and 18, E.43 decision 25).

**Utilization is measured against the circuit's rate, not the port's speed** (the
Architect, 2026-12-12). A full 100 Mb/s circuit on a 1 Gb/s port shows 100%, not 10%.
RATE-008 already allows this, and the page names the rate it used. A rate has at most
two decimals, as in hirdir. An interface with no circuit rate keeps the order of
RATE-008.

**Reading circuits.** `GET /api/v1/wan-circuits` returns the whole block. The filter
`provider` becomes `carrier`, and the device and interface lists also filter by
`enterprise_circuit_id` and `circuit_hid`.

### 4. Inventory from hirdir, and what vakr reports back

**A bundle, not hirdir's API** (the Architect, 2026-12-12). hirdir writes its records as one
JSON file, a bundle, in a versioned format that the projects share. vakr reads the bundle,
so it depends on the format and not on the version of hirdir's API.

**Configuration.** `[inventory.source]` names `kind = "hirdir"`, where the bundle is (a
file, or an HTTPS address), and `apply = "review"` (the default) or `"auto"`. For an HTTPS
address it also names a credential reference, for a token of a hirdir service account
with View-only. A further setting names the SNMP credential that a new device gets, because
hirdir never sends one (the Architect, 2026-12-13). Without it, vakr only pings the new
device, and the plan names it. Appendix E.43 of the blueprint lists every setting and bound.

**What vakr polls is decided in hirdir.** It is the records registered in hirdir with
vakr's external system, as `pending` (asked for), `registered` (confirmed) or
`not_reported` (missing from vakr's last report, which the next one puts right). A person
asks by ticking vakr's box on the item's or the stack's page in hirdir (hirdir P-341). A
registration that is `removed` disables the device. Nothing is deleted (META-009).

**The bundle for vakr holds only records registered with vakr** (the Architect,
2026-12-12), the `removed` ones included, each with the status of its registration.
Without this rule, vakr would take in the whole of hirdir's inventory. The shared format,
[netops-contract](https://github.com/robert-patrick-texas/netops-contract), has the status
in each record's `registrations`, and names vakr as the bundle's `audience`.

**`vakr inventory pull`** reads the bundle, and with each record:
- the status of its registration, and vakr's `id` where hirdir holds it;
- the site of its location in force, and every region above that site;
- its primary management address, or its FQDN;
- its model (ADR-038);
- its operator;
- its form, such as a stack, which says in which file the report names it;
- the circuits it is connected to, with the interface and side of each.

**What the pull writes.**
- It keeps the bundle on the node, and the records are managed by the source:
  `managed_by_kind = "file"`, `managed_by_source = "source:hirdir"`.
- The source owns a fixed list of fields of each record, and not the whole record
  (corrected 2026-12-13). A device from hirdir refuses a new name, and still takes a new
  credential. Appendix E.43 has the list.
- `vakr inventory plan` shows what would change, and `apply` applies it, as for any
  inventory file.
- Pages show these records as managed in hirdir, with the link from decision 2, and
  refuse to change what came from hirdir (`409 managed_by_file`, META-008).
- If the bundle cannot be read, the inventory last applied stays as it is, and the pull
  says why it failed.
- Two hirdir records that would give two devices the same `name` are named in the plan,
  and neither is applied until one is renamed in hirdir.

**Who decides, alone and with hirdir.** vakr still gets no mode setting:
`[inventory.source]` is the switch. Without it, vakr works alone, as today. With it,
hirdir is the source of truth, and vakr follows.

| Change | vakr alone | With hirdir as the source |
|---|---|---|
| Add a device | An admin adds it in vakr: by hand, by import or in the file | A person ticks vakr's box in hirdir, and the next pull adds it. vakr refuses a device added any other way |
| Remove a device | An admin retires it, alone or in bulk | A person ends the registration in hirdir, and the next pull disables the device. vakr refuses to retire it |
| Give a device its site | An admin sets it, for one device or in bulk | The site of its location in hirdir decides, and the next pull moves it. vakr refuses to move it |
| Add, change or retire a region or a site | An admin does it in vakr | Done in hirdir. vakr refuses |
| Disable a device, or put it in maintenance | An admin does it in vakr | Either side can, and neither undoes the other's stop: the stricter of the two states counts (the Architect, 2026-12-13) |
| Credential, polling intervals, interest | An admin sets them in vakr | The same: these are vakr's own |

- **The web UI** leaves out each control that vakr would refuse, and links to the record
  in hirdir in its place.
- **A device that hirdir does not hold,** such as a lab router, is refused, so that
  hirdir stays complete (the Architect, 2026-12-12).

**When a running vakr joins hirdir,** nothing stops, and a person confirms each first match
(the Architect, 2026-12-12):

1. A person registers vakr's devices in hirdir, in bulk from a file or with the box. They
   come in the bundle as `pending`.
2. `vakr inventory plan` proposes a match for each device and site, by host name, FQDN,
   address and site code, and for each region by its path or its name (added 2026-12-13:
   a region's name is unique in its parent, so a second one of that name would be refused).
   A match that is not unique is named, and not proposed.
3. A person confirms the matches, one at a time or as a list. vakr stores each `hid`, and
   its next report tells hirdir vakr's `id`. No later pull works a match out again.
4. A device or a site with no match stays in vakr, and the device is still polled. An
   admin can change it or retire it there. The plan lists every one.

**When the two differ on a device's site:**

| vakr says | hirdir says | What happens |
|---|---|---|
| site A | location B at site A | The same site. Nothing changes |
| site A | location C at site D | hirdir decides. The plan shows the move from A to D. At a first match it is also a warning that the match may be wrong |
| site A | no location | hirdir says nothing about the place. vakr keeps site A, and the plan lists the device so that a person gives it a location in hirdir |

**Annotations from the source.**
- An interface annotation from the source takes effect without the per-interface
  `vakr interface claim` of E.26, which was meant for hand-written files.
- A circuit that a person typed in vakr passes to hirdir without a question where both say
  the same, and a field that is blank in vakr is filled. Where a value differs, it is a
  conflict, as §22 says: the plan shows both and overwrites nothing until a person confirms
  (the way over was added 2026-12-13: when production joins, every circuit on record is one).
- A circuit that hirdir does not have stays as it was typed, and the plan lists it.

**`vakr inventory report`** sends hirdir what vakr sees:
- It writes two JSON files under the shared names: one of items, and one of device
  groups for stacks and clusters.
- It sends them to hirdir's import API with `system` set to vakr's external system, the
  mode `update`, and `complete`, then applies them.
- It uses a token of a hirdir service account with the Inventory role.
- Each row gives `hid`, `external_id` (vakr's `id`), and, where vakr has a fresh reading,
  `observed_status` and `observed_at`. ADR-038 adds the observed hardware.

| vakr sees | `observed_status` |
|---|---|
| reachable from every position | `online` |
| reachable from some positions only, or with loss or latency over its threshold | `degraded` |
| unreachable from every position, with fresh readings | `unreachable` |
| stale or never polled, or `admin_state` `maintenance` or `disabled` | not given: the row only confirms the registration, and hirdir's value stays |

A device with no fresh reading still has its row, so that `complete` does not mark it
as no longer reported. Missing data is never sent as down. A device that hirdir gives vakr
no longer has no row, because a row would register it there again (added 2026-12-14).

### 5. Access for other tools

- **The integration reader (§3.2, API-003)** comes first: a bearer token that can read
  inventory, current state, history, WAN circuits and exports, and can change nothing
  (API-T08). It is apart from kiosk tokens. The database roles of SEC-008 follow with
  PostgreSQL. Until the reader is built, no other tool reads vakr: a kiosk token is not for
  machines (the Architect, 2026-12-12; it had the operator role then, and is a viewer since
  Appendix E.45 #7). *Amended by Appendix E.55 #19:* the reader and the database roles are
  deferred past the MVP. Until the reader is built, another tool reads the API with a
  viewer account, which can change nothing.
- **Stable paging.** The lists take `sort=id`, an order by vakr's `id` that does not
  change while a reader walks the pages.
- **An events feed.** `/api/v1/events` (§14) is moved ahead for sunstone: device state
  changes from each position, and interface operational changes.

### 6. One rule for an interface's name

Files, imports and the source match `(device, ifname)` by the canonical form of hirdir's
P-331. It takes out spaces, uses lower case, and writes the short form of a type out in
full from one table, with no prefix guessing. The stored `if_name` stays as the device
reports it. Identity reconciliation (§8.10) is unchanged. The table and its test vectors
are in netops-contract, in `contract/interface-names.json`, and vakr's tests use the same
vectors. The table gains more forms, such as `Et` and `HundredGigabitEthernet`, once they
are checked against the names in vakr's SNMP simulator data (the Architect, 2026-12-12).

### 7. What does not change

- Credentials stay vakr's.
- Discovery still creates no devices.
- vakr holds no intended hardware facts: ADR-038 keeps what is seen apart from what
  hirdir says. (Amended by ADR-038 on 2026-12-17: vakr keeps a read-only copy of the
  hardware that hirdir declares, to show and report a difference. Nothing in vakr edits it.)
- Hand-written inventory without a source keeps working as it does today.

### 8. Built in two parts

The Architect, 2026-12-12. The pull needs parts of hirdir 0.9.20 that were designed and
not built at that time, and vakr's production install did not wait for them:

1. **Before the production install,** with no need of hirdir: the renamed fields, site
   codes, regions, and the circuit fields with their rates, typed by hand. Production
   then starts on the shared names and the final meaning of utilization. The blueprint's
   Appendix E.41 holds the bounds and the rules.
2. **After hirdir 0.9.20:** the bundle, the pull, joining, the report, decisions 5 and 6,
   and every field that only hirdir can fill: `hid`, `circuit_hid`, `carrier_hid`,
   `hostname`, `fqdn`, the operator, and the link to hirdir (moved from
   part 1 by the Architect, 2026-12-12: until the pull they would be empty). It needs from
   hirdir the bundle, the box (P-341), the interface of a circuit's device (P-330), a
   site's time zone (P-339), and the handover of a registration when a device is replaced
   (P-332). hirdir 0.9.20 came out on 2026-12-12 with all of them. The blueprint's Appendix
   E.43 holds the bounds and the rules. This part comes in two releases (the Architect,
   2026-12-13): the link with hirdir first, both ways, and then decision 5, which only
   other tools need.

## Alternatives

- **hirdir writes vakr's file.** Rejected. hirdir adds no outbound hooks before 1.0.0,
  and its later sync works in batches from its audit trail (hirdir P-223). A reader that
  pulls from the owner keeps each project's adapter in that project. The bundle is not
  vakr's file: hirdir writes it when asked, in the shared format, and vakr's own adapter
  reads it.
- **vakr's device UUID set to hirdir's HID.** Rejected. A hirdir item is hardware, and a
  replacement makes a new item, while vakr's device is the node and keeps its history.
  A stack's HID would fit, but a device that stands alone would not.
- **A neutral `source_ref` in place of `hid`.** Rejected by the Architect's direction toward
  common keys. `hid` says what it is. vakr's own `id` is sent beside it, not in its
  place (decision 1).
- **Keep vakr's names and map them in a connector.** Rejected. The Architect asked for the
  same fields with the same content in every project, so a file from one project loads
  in another with little translation.
- **A mode setting, `standalone` or `integrated`.** Rejected. It could contradict
  `[inventory.source]`, and the source alone says which one applies.
- **Regions as free text.** Rejected. Text cannot nest, so a filter by a region could not
  find the sites in the regions inside it.
- **Locations in vakr, with a placeholder location at each site** for a device whose
  location nobody gave. Rejected. The placeholder is a place that does not exist, and
  each tool that reads vakr would have to know that. vakr's work needs the site alone.
- **Reading hirdir's API directly.** Rejected. vakr would depend on the version of
  hirdir's API, and could take its inventory from no other tool.
- **Utilization against the port's speed, with the circuit's rate shown as a limit.**
  Rejected. A full circuit on a faster port would look almost idle.
- **A hirdir filter in place of registrations to choose what vakr polls.** Possible, but
  a registration also records, in hirdir, who asked for monitoring and when vakr
  confirmed it.

## Rationale

The keys and names that the three projects share make every later integration a matter
of moving rows, not translating them. hirdir already keeps registrations, observations
apart from intent, an import of what a tool reports, and a mode that changes only what
is there (hirdir P-248, P-334). vakr already keeps records managed by a file and refuses
API writes to them. Those two halves meet with little new machinery.

## Benefits

- A device, site, operator or circuit is the same record in every tool, through renames,
  moves and replacements.
- hirdir shows which devices vakr watches, what it sees, and what nobody watches.
- Circuit rates in hirdir set utilization in vakr, both ways, for asymmetric circuits.
- Operators are typed once, in hirdir.

## Risks

- **hirdir becomes a dependency of vakr's inventory.** The last applied inventory stays
  when hirdir is down, and a pull is never needed for collection. But nobody can add a
  device to vakr until hirdir is back.
- **API churn on both sides** (vakr's ADR-031, hirdir before 1.0.0). Contract tests run
  against each project's OpenAPI document.
- **Renaming fields breaks hand-written files and scripts.** Config and data migrations
  carry them over (ADR-031 still requires migrations), and the changelog names each one.
- **Registration-driven polling needs discipline in hirdir.** When a running vakr joins,
  its devices are registered in bulk, and a person confirms each first match (decision
  4). An unmatched device stays and is still polled, so nothing is lost at the start.
- **A mistake in hirdir could stop the polling of many devices.** A person applies each
  plan unless `apply` is `auto`, and `auto` waits for a person where a plan would stop more
  than a set share of the devices (Appendix E.43).

## Security impact

- The hirdir tokens are credential references in `/etc/vakr/secrets/credentials.toml`,
  and are never logged (§15.2).
- The pull's account in hirdir, for a bundle read over HTTPS, is View-only. The report's
  account has the Inventory role, but its imports are in the mode `update` and so create
  nothing.
- Outbound HTTPS follows ADR-032, through the proxy and trusted CAs. A token is never sent
  to another host on a redirect.
- vakr sends the default SNMP credential to each address that hirdir names. So `auto` with a
  default credential needs a list of allowed networks (§15.5).
- The integration reader opens a read-only door into vakr that does not exist today. It
  is a separate role with its own tokens, which can be revoked.

## Performance impact

A pull reads one file, off the collection path. vakr refuses a bundle over a size limit
(Appendix E.43). A report is two imports a run, once an hour, and is not on the collection
path either. An hourly report keeps the status that hirdir shows at most about an hour old;
the discovery interval, named here before, is a day.

## Compatibility and migration impact

- A config migration renames `timezone` to `time_zone` (§28.4).
- A data migration moves `provider` to `carrier`, `circuit_id` to
  `carrier_circuit_id`, and `contracted_bps` to `down_mbps` and `up_mbps` (bps
  divided by 1,000,000, to two decimals), and adds the new columns empty. A T1's 1.544
  becomes 1.54. `capacity_override_bps` still holds an exact rate where one is needed.
- The percentages of a circuit with a contracted rate change, because that rate becomes
  the one they are measured against. The changelog says so.
- A data migration makes a region record from each `region` text, with no parent, and
  each site refers to it. Texts that differ only in case or outer spaces become one
  region. Devices keep their sites.
- Site codes stay as they are, with two exceptions, both without regard to case. Where two
  sites have one code, the migration clears the code of both. It also clears a code that is
  another site's name, so that a device still finds the site it named (the Architect,
  2026-12-12). The Sites page shows the sites with no code. A blank code is no longer filled
  in, and the next `vakr inventory apply` clears one that vakr had filled in, unless the file
  states it.
- The old codes, region texts and contracted rates stay in the database, unused. A migration
  that deletes data needs an operator's consent, which would stop every package update (the
  Architect, 2026-12-12).
- A peer receives regions by metadata replication, as it receives sites.
- API fields and filters change name. ADR-031 allows this before enterprise readiness,
  and the changelog marks each change.

## Test changes

- Contract tests: the pull against the shared format's schema and examples, and the report
  against hirdir's OpenAPI document.
- Plan tests: a conflict with an API-managed annotation, two records with one name,
  a removed registration.
- Places: regions inside regions and the limit, two sites of one name in two regions, a
  repeated site code, a filter that includes inner regions, a refused retirement, and the
  migration of `region` texts and codes.
- The three cases of a site that differs (decision 4), a first match that a person
  confirms, one that is not unique, and a bundle that holds an unregistered record.
- Utilization against a circuit's rate in each direction, and the same rates at the A end
  and the Z end of a circuit (no swap since 2026-12-16).
- Each row of the table in decision 4, alone and with a source, in the API, the CLI and
  the web UI; and a running vakr that joins hirdir.
- The interface-name vectors.
- The status mapping, including the stale row.
- API-T08 for the integration reader.
- Stable paging with `sort=id` while statuses change.

## Documentation changes

- `docs/operations/inventory.md`: the source, pull, plan and report; regions; joining
  hirdir; who decides what with a source.
- `docs/operations/api.md`: the reader, the circuit block, `sort=id`.
- Blueprint §7.1, §8.2 (META-006, META-007 and META-010), §11.2 and Appendix E.26, E.29
  (decision 7, the rate that utilization uses) and E.37, once accepted.
- `docs/traceability.md` for the new requirement IDs.

## Rollback and revisit criteria

- With `[inventory.source]` removed, `vakr inventory adopt` gives the records back to vakr:
  an admin can change every field again that vakr has an edit for, and vakr works alone. The HIDs stay, so a later
  return needs no first match.
- Revisit if hirdir 1.0.0 changes its import contract, or if sunstone needs a field vakr
  does not have.
