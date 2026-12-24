# Custom pages

Besides the built-in dashboards (overview, rankings, high-priority interfaces, WAN circuits), operators and admins can build pages of their own. A page can hold the uplinks of every core switch, the WAN circuits of one carrier, a graph of each site, or one view that opens for any device. Everyone signed in sees every page, and kiosk displays can show them, alone or in a rotation.

A custom page is also called a custom dashboard: the API, the audit log and the addresses keep that word. Its parts are sections, which the API calls widgets ([ADR-041](../adr/ADR-041-custom-pages.md)).

- [Viewing a page](#viewing-a-page)
- [Building one](#building-one)
- [Copying a page](#copying-a-page)
- [A page for any device](#a-page-for-any-device)
- [Pinning an interface from its page](#pinning-an-interface-from-its-page)
- [Sections](#sections)
- [Which devices](#which-devices)
- [Which interfaces](#which-interfaces)
- [One collector or two](#one-collector-or-two)
- [When someone else changed it](#when-someone-else-changed-it)
- [On a kiosk display](#on-a-kiosk-display)
- [Retired and missing interfaces](#retired-and-missing-interfaces)
- [The widget format](#the-widget-format)
- [Limits](#limits)
- [Not in this release](#not-in-this-release)

## Viewing a page

**Dashboards** in the navigation lists the built-in dashboards and then the custom ones. A custom page shows its sections in the order that its maker chose. The line under the title says when the data was read, which position (collector) it comes from, how often it refreshes, and the page's kiosk address.

A refresh is one request to vakr-api, whatever the page holds. Graphs load as they scroll into view. When a refresh fails, the page keeps what it had and says it is stale, as every page does ([web UI](web-ui.md#what-the-page-states-mean)).

## Building one

Operators and admins create, change, and delete pages. No page is private, and no page has an owner: any operator can change any page. Viewers see the same pages without the controls, and the API refuses them anyway.

> **In the web UI now:** its editor shows its controls to admins alone, and adds the first four kinds of section in [the table](#sections). It keeps the others as they are, but it cannot add, change or draw them yet. The API takes every kind, from operators too.

1. **Dashboards** → **New dashboard**.
2. Give it a name (unique, up to 80 characters), an optional description, and a refresh interval (15 s to 1 h; 60 s by default).
3. Add widgets: choose the kind under **Add a widget** and select **Add**. Give each a title; move widgets up and down, or remove them.
4. **Save**. The editor lists what is missing before it lets you save, for example a pinned widget without interfaces or a selection without a filter.

To change a page, open it and select **Edit**. **Delete dashboard** in the editor removes it after a confirmation; kiosk displays showing it say so at their next refresh.

Every create, change, and delete is recorded in the audit log with the person's name (SEC-018). The log says who changed a page and when, not what it held before. To keep a page as it is, copy it first.

## Copying a page

A copy is a new page. The first one never changes.

- **A custom page:** read its definition with `GET /api/v1/dashboards/{uuid}`, give it another name, and `POST` it.
- **A standard page:** `GET /api/v1/dashboards/templates/overview`, `/device`, or `/site?site=<uuid>` answers the body to `POST`. It has every section of that page, and a name that is free, such as "Overview, copy".

## A page for any device

A page is about a **set** of devices, or about **any device**. A page for any device is made once, and opened for one device by its address: `/view?device=<uuid>`. The answer names the device before it and the device after it, in the order of their names.

Sections about one device, such as its key figures and its ping, need such a page. The sections with interfaces then show those of the page's device.

## Pinning an interface from its page

An interface's page has **Pin** for admins. It opens **Pin to dashboard**. Choose a dashboard and select **Pin** there: the interface joins the first pinned-interfaces widget with room, or a new one at the end. If someone saved that dashboard at the same moment, the page says so; pin it again.

## Sections

Every section has a title, a drawing (`look`), a width (full or half), and a height (low, middle, or high). "Devices" means that the section takes [a selection](#which-devices).

| Section | `kind` | Shows | Drawings and choices |
|---|---|---|---|
| Pinned interfaces | `pinned_interfaces` | Interfaces you choose, across devices, in your order: state, rates, utilization, errors, age, and optionally a 24-hour graph card for each | Find interfaces with the search box and **Pin** them; order them with the arrows, or type a place in the **Place** box and press Enter; **Show a graph card per interface** |
| Interfaces | `interface_selection` | Every interface matching filters, in the device pages' order: High priority first, then Primary; inside each, by number, then by device ([E.49](../../tool-blueprint.md#e49-the-recognized-model-the-display-order-by-number-and-smaller-fixes)) | Region, site, tag, group, carrier, interest (High priority, Primary, or Other; Primary shows High priority too), WAN circuits only; at least one; rows shown (1 to 100, 25 by default) |
| Devices in a list | `device_selection` | Every device matching filters, Attention first, with Attention/Active/Offline counts | Region, site, tag, group; at least one; rows shown |
| Ranking | `ranking` | Top utilization (p95) or top errors among the interfaces matching filters, exactly as the rankings page computes it | Ranking, window (15m, 1h, 6h, 24h), rows (1 to 25), filters (none means every interface) |
| Head of the device | `head` | Its state and since when, its place, its comment, and its warnings | Any device |
| Key figures | `key_figures` | The newest figures of the page's device | Any device |
| Ping strips | `ping_strips` | Its ping over the time range, one strip for each collector | Any device; collector |
| Delay graph | `delay_graph` | Its delay | Any device; `line`, `range` (line and range), `color`; collector |
| Ping graph | `ping_graph` | Its delay with the spread, the jitter, and the loss in one graph | Any device; collector |
| About these graphs | `graph_numbers` | The numbers of the ping graphs, their quality markers, and the CSV and JSON files | Any device; collector |
| Facts, hardware, discovery | `facts`, `hardware`, `discovery` | What the device's own page shows under its graphs | Any device |
| Interface graphs | `interface_graphs` | A graph for each interface | `traffic`, `use`, `errors` (errors and drops); devices; [which interfaces](#which-interfaces); 1 to 24, 12 by default; collector |
| Interface table | `interface_table` | Interfaces with current values | Devices; which interfaces; 1 to 500 rows, 100 by default |
| Devices on a plot | `devices` | The chosen devices | `radar`, `usual` (against usual), `delay_loss`, `map` (latency map), `bars`, `columns`, `dots`, `squares`, `strips`; devices; for each site `one`, `two` (the best and the worst two) or `all`; collector |
| A graph for each site | `site_graphs` | One device's ping for each site, the site with the worst device first | `ping`, or `ping_wan` for the ping over the use of the site's WAN circuits; devices; 1 to 100 sites, 24 by default; collector |
| Stacked bands | `bands` | The traffic of 1 to 4 circuits, one on the other | `inbound`, `outbound`, `together`, or `three` graphs; collector |
| Needs attention | `attention` | Devices in trouble, the worst first | Devices; 1 to 100 rows |
| Counts | `counts` | Devices by state | Devices |
| WAN circuits, High priority | `wan_circuits`, `high_priority` | Those interfaces, of the chosen devices and sites | Devices; 1 to 100 rows |
| Events, health, browse | `events`, `health`, `browse` | The same parts of the overview | None |
| Facts of a site | `site_facts` | One site's facts | The site |
| Note | `note` | Your text, as you typed it, tabs and emoji too; never as markup | 1 to 2,000 characters |

**In a graph for each site,** the device that stands for a site is the first one in our order that has a delay now: a key device, then the numbers, then the names. The latency answer (`GET /api/v1/latency`) takes the same one. The section also says how many of the site's devices are in trouble, and which is the worst. So a device that answers never hides one that is down.

**A plot of latency** names the devices that stand out first: no answer, a loss, far from usual, or shaky. `latency` counts them, so a page can draw only those and say how many are within their usual.

**The next page of a section.** A section shows at most the number that you set. `GET /api/v1/dashboards/{uuid}/sections/{number}?version=<version>&offset=<n>` answers the rows, graphs, sites or devices after the first *n*. The number counts from 0. When someone changed the page since that version, the answer is 409.

**An empty section says why:** a chosen device is retired, a record is gone, or nothing matches now.

A selection that matches more than it shows says "Showing 25 of 140; 115 more not shown". In `interface_selection`, a tag matches an interface tagged with it or on a device tagged with it, as on the interfaces page.

## Which devices

A selection is a list of terms. Each term names a device, a site, a region (with every region inside it), an organization, a tag, a group, a kind of device, or a name pattern. Each adds devices, or takes them out (`without`).

- A device is chosen when a term adds it and no term takes it out.
- With no term that adds, the selection starts from every device. So an empty list means every device.
- Retired devices are never chosen.
- The selection is worked out again at each refresh. A new router joins a page of routers on its own.

**A pattern** covers the whole name. `*` stands for any run of characters, and `?` for exactly one. Upper and lower case are the same. `*-rtr-*` finds `mesa-rtr-01`. Nothing else is special: a pattern is not a regular expression.

**A kind** is the type of the model that vakr recognizes in the model catalog, such as `router`. Where vakr recognizes none, it is the type that hirdir gives. A device with neither has the kind `Kind not known`; vakr does not guess from the name.

`GET /api/v1/dashboards/choices?q=mesa` finds the terms that fit a text, each with the number of devices that it covers.

## Which interfaces

| `which` | Interfaces |
|---|---|
| `wan` | WAN circuits |
| `wan_sticky` | WAN circuits and sticky interfaces |
| `watched` | High priority, Primary, WAN and sticky interfaces |
| `all` | Every interface that vakr polls |
| `ignored` | The Ignored interfaces, by name alone; in a table only |
| `chosen` | The ones in `interfaces`, chosen one by one, in that order |

On a page for any device they are the interfaces of that device. Interfaces chosen one by one take no selection of devices. Those that are Ignored, on another device, retired, or gone are left out, and a note says how many and why. Read that note on stacked bands: the sum lacks those circuits.

## One collector or two

Sections with a collector take `both`, or the name of a position such as `east`.

- **One collector gives data:** the choice does not count, and nothing fails.
- **Two give data:** `both` shows each one apart. vakr never joins two collectors into one line or one sum. Traffic is counted by each collector, so the traffic sections show one position at a time.
- **The chosen one is silent:** the section shows the other one, and a note says so.

## When someone else changed it

The editor saves against the version it opened. If another person saved the page in between, saving is refused with "Someone changed this dashboard since you opened it" and **Reload the dashboard** opens their version; apply your change again. Nothing is overwritten silently.

## On a kiosk display

A custom page is at `/kiosk/dashboard/<uuid>`; its page shows the address. On a display it looks like the built-in kiosk dashboards: no navigation, names as plain text, the freshness line, and full-screen messages when the token expires or vakr-api stops answering ([kiosk displays](kiosk.md)). Without `?refresh=` it refreshes at the page's own interval.

In a rotation, a custom page is `dashboard:<uuid>`:

```text
/kiosk/rotate?pages=overview,dashboard:0190a3c4-0000-7000-8000-000000000001,wan&every=60
```

The rotation names it by its name ("next: Core uplinks in 40 s") and reads it a few seconds before its turn, like the built-in ones. If the page is deleted, the display says so in full instead of skipping it.

## Retired and missing interfaces

A pinned interface that is retired keeps its row with its names and "Retired: no current values". One that no longer exists (after restoring an older backup, for example) keeps its row as "No longer exists". Neither disappears silently or breaks the page; take them out in the editor.

## The widget format

The API takes and returns widgets as JSON (widget schema 4); unknown fields are refused, so a typo never drops a filter silently:

```json
{
  "name": "Routers in the west", "about": "set", "refresh_s": 60,
  "widgets": [
    {"kind": "devices", "title": "Latency map", "look": "map", "per_site": "one",
     "collector": "both", "width": "full", "height": "high",
     "devices": [{"by": "region", "id": "<region uuid>"},
                 {"by": "pattern", "text": "*-rtr-*"},
                 {"by": "site", "id": "<site uuid>", "without": true}]},
    {"kind": "bands", "title": "Four circuits", "look": "three",
     "interfaces": ["<interface uuid>", "<interface uuid>"]},
    {"kind": "pinned_interfaces", "title": "Uplinks",
     "interfaces": ["<interface uuid>"], "graphs": true},
    {"kind": "interface_selection", "title": "Example ISP at Dallas",
     "criteria": {"site_id": "<site uuid>", "carrier": "Example ISP", "wan_only": true}},
    {"kind": "ranking", "title": "Busiest WAN", "ranking": "utilization", "width": "half",
     "criteria": {"wan_only": true}, "window": "1h", "limit": 10}
  ]
}
```

`about` is `set` or `device`. A choice that is left out takes its default. A choice that a kind does not take is refused.

Interface criteria are `site_id`, `region_id`, `tag_id`, `group_id`, `carrier`, `wan_only`, and `interest` (`high`, `primary`, which finds `high` too, or `secondary`); device criteria the first four. A `region_id` covers every region inside that region, too. With `site_id` as well, both must match. UUIDs come from `GET /api/v1/sites`, `/regions`, `/tags`, `/groups`, and the interface endpoints ([API](api.md#endpoints)). A UUID that does not exist is refused with its field path, such as `widgets[1].criteria.site_id` or `widgets[0].devices[2].id`.

`POST /api/v1/dashboards/preview` takes the same body, makes the same checks, and answers what the page would show. It stores nothing.

Stored pages keep the schema version that wrote them. A later release that changes the format upgrades older pages when it reads them, and the next save stores the new format. A dashboard of schema 1, 2 or 3 opens as it was. **Going back to an older release** needs the metadata backup from before the update ([database](database.md)): the older release refuses the newer database. The pages saved since the update are then lost.

**A page that cannot be read** stays in the list with the reason, for example when a newer release saved it. The other pages open as usual.

## Limits

| Limit | Value |
|---|---|
| Pages | 200 |
| Name, description, title of a section | 80, 500, 80 characters |
| Sections of a page | 24, of which at most 2 rankings |
| Table rows of a page, over all its sections | 1,200 |
| Graphs of a page, over all its sections | 240; they load as they come into view |
| Pinned interfaces, or interfaces chosen one by one, in a section | 50 |
| Rows of a selection | 1 to 100 (25 by default) |
| Rows of a ranking | 1 to 25 (10 by default) |
| Terms of a selection of devices | 40, of which at most 10 patterns |
| A name pattern | 64 characters |
| The whole page as JSON, when you save it | 64 KiB (`api.max_body_bytes`) |
| Refresh | 15 s to 1 h |
| Graph cards of pinned interfaces, on a page | 12, for the first live pinned interfaces |

These are the bounds of Appendix E.31 and [E.61](../../tool-blueprint.md#e61-custom-pages).

## Not in this release

- **Pages from a file.** Every page is managed through the web UI or the API. `/etc/vakr/dashboards.toml` comes later; each page already records who manages it, so file-managed ones will not need a migration.
- **Public pages.** Publishing a page for anonymous viewers is deferred.
- **A dashboard command.** There is no `vakr dashboard` command; use the web UI, or the API over the local socket as root or a member of `vakr` or `vakr-admin`.
