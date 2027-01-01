# Custom pages

Besides the built-in dashboards (overview, rankings, high-priority interfaces, WAN circuits), operators and admins can build pages of their own. A page can hold the uplinks of every core switch, the WAN circuits of one carrier, a graph of each site, or one view that opens for any device. Everyone signed in sees every page, and kiosk displays can show them, alone or in a rotation.

A custom page is also called a custom dashboard: the API, the audit log and the addresses keep that word. Its parts are sections, which the API calls widgets ([ADR-041](../adr/ADR-041-custom-pages.md)).

- [Viewing a page](#viewing-a-page)
- [Building one](#building-one)
- [Copying a page](#copying-a-page)
- [A page for any device](#a-page-for-any-device)
- [Pinning an interface from its page](#pinning-an-interface-from-its-page)
- [Sections](#sections)
- [Plots of devices](#plots-of-devices)
- [Graphs of ping and circuits](#graphs-of-ping-and-circuits)
- [Delay of a group](#delay-of-a-group)
- [Combined interfaces](#combined-interfaces)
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

**Dashboards** in the navigation lists the built-in dashboards and then the custom pages. A custom page shows its sections in the order that its maker chose. The line at the foot says when the data was read, which position (collector) it comes from, how often it refreshes, and the page's kiosk address. **Other pages** leads to the next one.

A refresh is one request to vakr-api, whatever the page holds. Every section loads as it comes near the window, at most four reads of graphs and plots at a time. Graphs and plots are taken away when they are far. When a refresh fails, the page keeps what it had and says it is stale, as every page does ([web UI](web-ui.md#what-the-page-states-mean)).

**One slider moves the mark on every graph.** Each graph says its values at that moment beside its name. **Now** goes back to the newest values. A range can be [picked on any of the graphs](web-ui.md#graphs), with two clicks or a drag. Every graph of the page has the same start and end. Graphs of one width stand exactly under each other, so a loss, a slow line and a full circuit at one moment are in one column. The range buttons change all graphs at once.

What you choose while you look is for you alone: the collector, one site of a map, the shadow, and the next part of a long section. It stays while the page is open, also when the page goes to another device. The page keeps the choices of its maker.

## Building one

Operators and admins make, change, and delete pages. No page is private, and no page has an owner: any operator can change any page. Viewers see the same pages without the controls, and the API refuses them anyway.

1. **Dashboards** → **New page**, then what the page is about: **A set of devices**, or [**Any device**](#a-page-for-any-device).
2. Give it a name (unique, up to 80 characters), an optional description, and a refresh interval (15 s to 1 h; 60 s by default).
3. Under **Add a section**, choose a kind. The section appears at once, with its controls above what it shows. The preview follows your typing.
4. **Save**, in the bar at the foot. The bar lists what is still missing, for example stacked bands without a circuit.

**Or start from a list.** Tick devices or interfaces, press [**Graph together**](web-ui.md#graph-together), and then **Save as page**. The editor opens with that section filled in.

To change a page, open it and select **Edit page**. The editor is the page itself:

| To | Do |
|---|---|
| Move a section | Drag its handle ⠿, press the arrow keys on the handle, or use ↑ and ↓ |
| Choose a drawing, the width, the height, the collector | The boxes above the section |
| Copy a section | **Copy**; the copy stands right after it |
| Take a section off | **Remove**. **Undo** stands in its place until you save |
| Choose devices | Type in **Add devices**; [below](#which-devices) |
| Choose circuits for stacked bands | Type in **Add a circuit**, or add the WAN circuits of a site. When they do not all fit in four, none is added, and the page says so |
| Choose the interfaces of a sum | Type in **Add an interface**; 2 to 12, of any devices |

Leaving the editor with something unsaved asks first, also with **Back** from a new page. **Delete page** removes the page after a confirmation; kiosk displays showing it say so at their next refresh.

Every create, change, and delete is recorded in the audit log with the person's name (SEC-018). The log says who changed a page and when, not what it held before. To keep a page as it is, copy it first.

## Copying a page

A copy is a new page. The first one never changes, and nothing is stored before you save the copy.

- **A custom page:** open it and select **Copy page**.
- **The overview, or the page of a site:** select **Copy to a custom page** at its top.
- **The page of a device:** select **Copy to a custom page** at its foot.
- **From the list of pages:** **Dashboards** → **Start from a standard page** has all three.

Operators and admins see these buttons.

A copy of a standard page has every section of that page. In the API, `GET /api/v1/dashboards/templates/overview`, `/device`, or `/site?site=<uuid>` answers the body to `POST`, with a name that is free, such as "Overview, copy". For a custom page, read its definition with `GET /api/v1/dashboards/{uuid}` and `POST` it under another name.

## A page for any device

A page is about a **set** of devices, or about **any device**. A page for any device is made once, and opened for one device by its address: `/dashboards/<uuid>?device=<uuid>`. Choose the device at the top of the page. **Previous** and **Next** go through the devices in the order of their names. The page of each device links to every such page, on the line **Custom pages**.

Sections about one device, such as its key figures and its ping, need such a page. The sections with interfaces then show those of the page's device.

## Pinning an interface from its page

An interface's page has **Pin** for operators and admins. It opens **Pin to dashboard**. Choose a dashboard and select **Pin** there: the interface joins the first section of pinned interfaces with room, or a new one at the end. If someone saved that dashboard at the same moment, the page says so; pin it again.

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
| Delay graph | `delay_graph` | Its delay | Any device; `line`, `range` (Smoke: the median in the colour of its loss, with the spread of the probes; a graph for each collector), `color`; collector |
| Ping graph | `ping_graph` | Its delay with the spread, the jitter, and the loss in one graph | Any device; collector |
| About these graphs | `graph_numbers` | The numbers of the ping graphs, their quality markers, and the CSV and JSON files | Any device; collector |
| Facts, hardware, discovery | `facts`, `hardware`, `discovery` | What the device's own page shows under its graphs | Any device |
| Interface graphs | `interface_graphs` | A graph for each interface | `traffic`, `use`, `packets`, `errors` (errors and drops), `state` (admin and oper state over time, 7 days at most); devices; [which interfaces](#which-interfaces); 1 to 24, 12 by default; collector |
| Interface table | `interface_table` | Interfaces with current values | Devices; which interfaces; 1 to 500 rows, 100 by default |
| Devices on a plot | `devices` | The chosen devices | `radar`, `usual` (against usual), `delay_loss`, `map` (latency map), `bars`, `columns`, `dots`, `squares`, `strips`; devices; for each site `one`, `two` (the best and the worst two) or `all`; collector. Squares and strips always have every device of a site, so that none that is down is hidden |
| A graph for each site | `site_graphs` | One device's ping for each site, the site with the worst device first | `ping`, or `ping_wan` for the ping over the use of the site's WAN circuits; devices; 1 to 100 sites, 24 by default; collector |
| Stacked bands | `bands` | The traffic of 1 to 4 circuits, one on the other | `inbound`, `outbound`, `together`, or `three` graphs; collector |
| Combined interfaces | `combined` | What 2 to 12 interfaces carry, [added up](#combined-interfaces) | `all` (every graph), `traffic`, `use` (of capacity), `packets`, `errors` (errors and drops); the interfaces, one by one; collector |
| Delay of a group | `group_delay` | The delay of up to 8 devices in [one graph](#delay-of-a-group), a line for each | Devices; collector |
| Needs attention | `attention` | Devices in trouble, the worst first | `names` (by site, with names, as on the [overview](web-ui.md#the-overview); at most 12 of a site) or `list` (one line for each device, with **Previous** and **Next** to reach them all); devices; 1 to 100 rows |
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

**Half the width.** A table in half the width leaves out some columns, such as the capacity, so that nothing scrolls sideways on a laptop. In the full width it has them all.

## Plots of devices

Every plot shows the delay as the median of the last three polls, against the usual delay: the median of 14 days ([E.60](../../tool-blueprint.md#e60-latency-against-usual-sites-at-a-glance-and-our-order-of-devices)). Point at a mark, or go to it with Tab and the arrow keys, and its values stand beside it. Enter opens the device. **As a table** under a plot has the same facts for each device and collector.

| Drawing | Read it so |
|---|---|
| Radar | Distance from the centre is the delay. The angle is only the place in the list: region, site, name. |
| Latency map | The same, with one mark for each site, its best and worst two devices, or all. No coordinates are needed. **Only the site** turns it to one site, with every device of it. "Mesa 2/47" means that 2 of the 47 devices of Mesa need attention. |
| Against usual | Delay now over usual delay. The pale band is usual. Only devices that are far from it, or give no answer, are drawn. |
| Delay and loss | Loss upward. The bottom quarter is for devices that lose nothing but are slow or shaky: there the height is how many times the usual. A square around a mark means jitter. |
| Ranked bars, ranked columns | The highest delay first. The thick mark is the usual delay, the thin line goes from the lowest to the highest of 24 hours. Amber with ▲ is far from usual now. A bracket with ↕ is a wide spread in the last 5 hours: the delay was far from usual for 45 minutes or more, or the jitter is far above usual. The delay may be back by now. |
| Dots on lines | A line for each device, with a mark for each collector |
| Squares | The state of each device, by site, as on the [overview](web-ui.md#the-overview). At 12 sites or fewer, each site has a tile. With more, a site with no trouble is one square |
| Table with strips | The rows of the overview's list: state, site, loss, delay and since when, with the ping over the time range as a strip |

**A name is a link.** The name of a site opens its page, and a mark or the name of a device opens that device. A device's name stands without the domain that all names on the page share, as in the [lists](web-ui.md#the-lists); the words of its mark have the whole name. With the keyboard, the arrow keys go through the marks and then through the names of the sites.

**The two scatter plots draw at most 40 devices, those that stand out.** A line under them says how many are within their usual, and how many have no reading. **Draw them too** adds the others. "Within their usual" counts only devices that vakr could compare. A device without a reading, or without a usual figure yet, is counted apart and has no mark there. When telemetry cannot be read, the plot says that and nothing else.

**A device that gives no answer has a cross** at the edge, and never a delay. The shapes differ, so a plot reads without its colours: a circle and a diamond for the two collectors, a triangle for degraded, a cross for no answer, a dashed ring for maintenance or no reading.

**A shadow** leads from the usual delay, a dashed ring, to the delay now. **Trail** shows the path of the last 5 hours instead. An admin sets which moves count and how many devices get a shadow, on the **Admin** page under **Plots of latency**: large moves only (the default), 10 ms and more, or 5 ms and more; 5, 12 (the default) or all.

## Graphs of ping and circuits

**The ping graph** has the delay with its spread, the jitter on the same scale, and the loss on a foot of its own. Each collector has a graph of its own.

**A graph for each site** can show the use of the site's WAN circuits under its ping. A loss that comes when a circuit is full then stands right above the peak.

**Stacked bands** put up to four circuits on each other, the first at the bottom. Where one of them was not measured, its band goes and the others stay. That stretch is hatched, and the sum is [**at least**](#combined-interfaces) what it says. A line above the graphs names the circuit, the time and the reason. A circuit without any reading in the window is left out, and a line says so. The table has the volume of each circuit inbound, outbound and together, its share, and the time that was not measured. **Three graphs** share one scale.

## Delay of a group

One graph has the median delay of 1 to 8 devices, a line for each. vakr never makes an average of devices or of collectors, so the graph shows one collector at a time. A device that a person turned Off for that collector has no line, and the words under the graph say "Not polled by East".

- **A line that stops** is a gap in the data, never a delay of 0. The thin ping strip of each device under the graph shows when it gave no answer.
- **Each line has a number,** and the key has the same number before the name. So you can tell the lines apart without colour, also on a kiosk display and on paper.
- **Point at a name in the key** to make its line thick and the others faint. Four colours are drawn solid, and then dashed.
- **More than 8 devices:** the graph has the first 8 in our order. A line says how many are left out, and **Next** shows them, 8 at a time. The section has no number of rows to set.

**Two groups on one page,** such as four east routers and four west routers: add the section twice, choose the devices of each, and set **Width** to **Half** on both. They then stand side by side. Each graph has a scale of its own. **Same scale**, beside the range, puts every group of the page on one scale. It is there when a page has two groups or more. It is your own choice, and it is not saved.

## Combined interfaces

The graphs add up 2 to 12 interfaces, of any devices: traffic, use of capacity, packets, errors, and dropped packets. Inbound and outbound are apart.

**At least.** vakr reads the counters of a port only while the port is up. So a circuit that is down has no traffic value, and vakr never puts a 0 in its place. The sum goes on with the other interfaces, and that stretch has a light hatched band. The key then says how many were measured, such as "at least 3.2 Gbit/s (3 of 4)". A line above the graphs names the interface, the time and the reason, such as "was down 13:06 to 13:26". The reason is known for 7 days; in a longer window the line says "not measured". Grey is a time at which none was measured.

**The figures on top** are the newest values of the sum: in, out, use, errors, drops and packets. **Fullest** is the one interface that is nearest to its own capacity, with its direction. An old value has its time beside it.

- **The use of capacity** compares the measured traffic with the capacity of the same interfaces. With one circuit down it is the use of what is left. An interface without a known capacity is left out of the use, and a line names it.
- **Total, Stacked, Each alone** is a switch for the traffic: one sum, a band for each interface, or a small graph for each.
- **The table of volumes** has a tick on each row. Take a tick off to leave that interface out of every graph at once. That is for you alone; the page keeps its interfaces.
- **The strip of each interface,** under the table, shows when its port was up, down, or "admin down" (a person shut it). It has the time axis of the graphs. vakr keeps 7 days of states, so in a longer window a strip begins there.
- **No peak and no 95th percentile.** The peak of a sum is not the sum of the peaks, so vakr shows neither.

**Do not count traffic twice.** Choose a port-channel or its member ports, not both. vakr does not know which ports belong to a port-channel, so it warns when a port-channel and another port of the same device are both chosen. The two ends of one link carry the same traffic too: choose one end. vakr gives no warning for that.

## Which devices

A selection is a list of terms. Each term names a device, a site, a region (with every region inside it), an organization, a tag, a group, a kind of device, or a name pattern. Each adds devices, or takes them out (`without`).

- A device is chosen when a term adds it and no term takes it out.
- With no term that adds, the selection starts from every device. So an empty list means every device.
- Retired devices are never chosen.
- The selection is worked out again at each refresh. A new router joins a page of routers on its own.

**A pattern** covers the whole name. `*` stands for any run of characters, and `?` for exactly one. Upper and lower case are the same. `*-rtr-*` finds `mesa-rtr-01`. Nothing else is special: a pattern is not a regular expression.

**A kind** is the type of the model that vakr recognizes in the model catalog, such as `router`. Where vakr recognizes none, it is the type that hirdir gives. A device with neither has the kind `Kind not known`; vakr does not guess from the name.

In the editor, type a part of a name in **Add devices**: groups, sites, kinds and devices that fit come up, each with the number of devices that it covers. A text with `*` or `?` is a pattern. Enter takes the first of them: a whole name, such as `Mesa DC1`, comes before the rest. The text as the start of a name stands last. Select **with** on a term to turn it to **without**. The number beside the box counts the devices of the whole selection. `GET /api/v1/dashboards/choices?q=mesa` finds the same terms.

## Which interfaces

| `which` | Interfaces |
|---|---|
| `wan` | WAN circuits |
| `wan_sticky` | WAN circuits and sticky interfaces |
| `watched` | High priority, Primary, WAN and sticky interfaces |
| `all` | Every interface that vakr polls |
| `ignored` | The Ignored interfaces, by name alone; in a table only |
| `chosen` | The ones in `interfaces`, chosen one by one, in that order |

On a page for any device they are the interfaces of that device. Interfaces chosen one by one take no selection of devices. Those that are Ignored, on another device, retired, or gone are left out, and a note says how many and why. Read that note on stacked bands and on combined interfaces: the sum lacks those.

## One collector or two

Sections with a collector take `both`, or the name of a position such as `east`.

- **One collector gives data:** the choice does not count, and nothing fails.
- **Two give data:** `both` shows each one apart. vakr never joins two collectors into one line. Both count the same traffic, so a traffic section takes each interface from one of them.
- **The chosen one is silent:** the section shows the other one, and a note says so.
- **Only one of them reads a device:** with `both`, the section takes that device from the collector that reads it. Its name then has the collector, such as "Globex GLX-2002 (West)". So a sum has every circuit, also one that East cannot reach. Each circuit counts once.
- **You choose East or West on the page:** every interface then comes from that one. What it does not read is not in the sum, and a line names it. Where the interfaces come from both, **East and West** goes back to that.

With two, each section has **East**, **West** and **Both** beside its title (the names are those of your positions). A radar for both has two marks for a device with a line between them, and a map for both is two maps in which a site has the same place.

## When someone else changed it

The editor saves against the version it opened. If another person saved the page in between, saving is refused: "Someone changed this page since you opened it". What you typed is still there. **Save mine as a new page** keeps both. **Reload the page** shows their version and drops yours. If the other person deleted the page, **Save mine as a new page** is still there.

## On a kiosk display

A custom page is at `/kiosk/dashboard/<uuid>`; its page shows the address. On a display it looks like the built-in kiosk dashboards: no navigation, names as plain text, the freshness line, and full-screen messages when the token expires or vakr-api stops answering ([kiosk displays](kiosk.md)). Without `?refresh=` it refreshes at the page's own interval.

In a rotation, a custom page is `dashboard:<uuid>`:

```text
/kiosk/rotate?pages=overview,dashboard:0190a3c4-0000-7000-8000-000000000001,wan&every=60
```

A page for any device needs its device: `/kiosk/dashboard/<uuid>?device=<device uuid>`, and in a rotation `dashboard:<uuid>@<device uuid>`. Open the page for that device, and it shows the whole address. The wall shows the last 24 hours, without the slider and the choices.

The rotation names it by its name ("next: Core uplinks in 40 s") and reads it a few seconds before its turn, like the built-in ones. If the page is deleted, the display says so in full instead of skipping it.

## Retired and missing interfaces

A pinned interface that is retired keeps its row with its names and "Retired: no current values". One that no longer exists (after restoring an older backup, for example) keeps its row as "No longer exists". Neither disappears silently or breaks the page; take them out in the editor.

## The widget format

The API takes and returns widgets as JSON (widget schema 5); unknown fields are refused, so a typo never drops a filter silently:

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

`POST /api/v1/dashboards/preview` takes the same body, makes the same checks, and answers what the page would show. It stores nothing, so a viewer may ask too.

Stored pages keep the schema version that wrote them. A later release that changes the format upgrades older pages when it reads them, and the next save stores the new format. A page of an older schema opens as it was. A page that this release saved does not open on a release of an older schema: the list there names it and says to update vakr. **Going back to an older release** needs the metadata backup from before the update ([database](database.md)): the older release refuses the newer database. The pages saved since the update are then lost.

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
| Requests for graphs and plots at one time | 4 |
| Devices of a scatter plot | 40, the worst first |
| Devices in one graph of a group | 8; the pager has the others |
| Interfaces of a sum | 2 to 12 |
| Volume of stacked bands and of a sum | windows of at most 90 days |

These are the bounds of Appendix E.31, [E.61](../../tool-blueprint.md#e61-custom-pages) and [E.63](../../tool-blueprint.md#e63-custom-pages-the-drawing-the-editor-and-the-plots).

A page with the ping and the WAN circuits of 86 sites asks 4 times for graphs before you scroll, and holds at most 28 of its 172 graphs in memory (measured on 2026-12-24).

## Not in this release

- **A whole page on paper.** Printing has the graphs that are near the window; the others have not been read.
- **Pages from a file.** Every page is managed through the web UI or the API. `/etc/vakr/dashboards.toml` comes later; each page already records who manages it, so file-managed ones will not need a migration.
- **Public pages.** Publishing a page for anonymous viewers is deferred.
- **A dashboard command.** There is no `vakr dashboard` command; use the web UI, or the API over the local socket as root or a member of `vakr` or `vakr-admin`.
