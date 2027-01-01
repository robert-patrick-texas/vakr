# The web UI

vakr's web UI shows devices, interfaces, graphs, rankings, and vakr's own health in a browser. `vakr-api` serves it at the same address as the API, so once [web access](web-access.md) is set up, open `https://vakr.example.net/` and sign in. There is nothing else to install or start: the package ships the built pages in `/opt/vakr/share/web/`, and the browser needs no plug-in and loads nothing from the internet.

- [Signing in and out](#signing-in-and-out)
- [Pages](#pages)
- [What the page states mean](#what-the-page-states-mean)
- [The overview](#the-overview)
- [The page of one site](#the-page-of-one-site)
- [The page of one device](#the-page-of-one-device)
- [The page of one interface](#the-page-of-one-interface)
- [Finding your way](#finding-your-way)
- [Changing a comment or a tag](#changing-a-comment-or-a-tag)
- [Graphs](#graphs)
- [Graph together](#graph-together)
- [Themes](#themes)
- [Keyboard and screen readers](#keyboard-and-screen-readers)
- [Refresh](#refresh)
- [Who sees what](#who-sees-what)
- [Kiosk displays](#kiosk-displays)
- [Not in this release](#not-in-this-release)
- [Troubleshooting](#troubleshooting)

## Signing in and out

Sign in with a local account: `sudo vakr setup` creates the first admin, and `sudo vakr user add` creates others ([users](users.md)). The browser keeps a session cookie that scripts cannot read; it ends after 30 minutes without use or 12 hours at most (Appendix E.12), or when you choose **Sign out**.

| You see | Why | What to do |
|---|---|---|
| "Sign-in failed: check the username and password." | The account or password is wrong, or the account is disabled. vakr does not say which. | Try again, or ask an admin to check `vakr user list`. |
| "Too many failed sign-ins: wait 30 s and try again." | Repeated failures for this account from this address are slowed down (AUTH-004). | Wait the time shown. |
| "Sign-in needs HTTPS" | You reached vakr over plain HTTP from another machine. | Use the HTTPS address of the proxy. |
| "Your session ended" on the sign-in page | The session expired, was idle too long, or was signed out elsewhere while a page was open. | Sign in; you return to the page you were on. |

## Pages

The bar at the top has every section, a search box, your name and role, the release, **Sign out**, and the theme button. The current section is marked, and announced as the current page.

| Page | Address | What it shows |
|---|---|---|
| Overview | `/` | The [counts by state, and the devices in trouble](#the-overview) by name or every site as squares. Then the WAN circuits (down first, then the fullest) and the high-priority interfaces, five of each at first, top utilization and top errors for 15 minutes to 24 hours, recent events (devices and watched ports that went down or came back in the last 24 hours, but not in a planned maintenance; "found down" means that nobody saw the moment; restarts, rediscoveries, identity reviews, telemetry loss), and collector and database health. **Browse** opens the quick filters by carrier, region, site, tag, and group. Retired sites, regions and circuits are not offered there. |
| Devices | `/devices` | Every device in Attention, Active, Offline/Retired order (blueprint 7.7), with state, address, site, ICMP and loss, SNMP, agent uptime, interfaces, last poll, evidence age, collector, tags, and interval. Search, and filter by state and site; **More filters** has the exact state (Down, Degraded, Unknown, Maintenance, OK, Not polled), freshness, region, tag, group, collector, carrier, and admin state, and the operator where hirdir has given one. With two collectors it also has **Reached by one collector only** and **Not On everywhere** ([which collector polls a device](inventory.md#which-collector-polls-a-device)). Sort by state, name, site, or age. The page size and compact rows are under **More filters** too. **Show hardware** there adds the maker's one name, the PID and serial number that each device reports, and the model that vakr finds in hirdir's catalog ([hardware](#a-devices-hardware)); it is off at first. A model's name links to the list of the devices of that model. The list reads the catalog at most every 5 minutes, so a new catalog shows there within that time. The filters stay in the address, so you can bookmark or share a view. Tick devices to [graph their delay together](#graph-together); operators and admins can also change them at once. |
| A device | `/devices/<uuid>` | The [state, the figures, the ping strips and the delay graph](#the-page-of-one-device) first, then the interfaces, then the rest in parts that open. **Table** lists the Primary interfaces in full, High priority ones first, the others on request (searchable, 25 per page, sticky and WAN circuits first, optionally **Only not yet classified**), and the [Ignored](policies.md#ignored-interfaces) ones on request (25 per page), each with its [`ifIndex`](#a-devices-interfaces); **Graphs** shows a [small traffic graph](#small-interface-graphs) per interface, 12 per page, and none for an Ignored one. |
| Devices together | `/devices/together?id=<uuid>&id=…` | The delay of 1 to 8 devices in one graph, a line for each: [Graph together](#graph-together). |
| Add a device | `/devices/new` | The device form (admins): name, poll address, site, SNMP credential name, tags, groups, admin state, intervals, reachability, address family, and comment. **Several devices** adds a list of names and addresses at once. See [adding and changing devices](#adding-and-changing-devices). |
| Edit a device | `/devices/<uuid>/edit` | The same form on a stored device, and **Retire device** (admins). An operator has the tags and the comment alone. |
| Interfaces | `/interfaces` | Every interface, with [state](#the-state-of-a-port), lifecycle, traffic, use, packets, errors, dropped packets, capacity, addresses, and age, in [two views](#two-views-of-the-interface-list). A High priority, Primary, sticky or WAN port that is down comes first, then High priority, then Primary. Search, and filter by state, site and tier; **More filters** has region, tag, group, carrier, WAN, lifecycle, **Only not yet classified**, and the collector whose values are shown. Tick interfaces to [graph them together](#graph-together); admins can also tag them at once. |
| Interfaces together | `/interfaces/together?id=<uuid>&id=…` | What 2 to 12 interfaces carry, added up: [Graph together](#graph-together). |
| An interface | `/interfaces/<uuid>` | The [state of the port, the figures and the graphs](#the-page-of-one-interface) first: traffic, use, errors with a graph of dropped packets under them, and packets, over a chosen range, and the admin/oper state timeline. Then, in parts that open, the numbers of all graphs, identity and circuit metadata, current values, its classification, and the identity history with earlier `ifIndex` values. **Edit** opens the form of the annotation there; an operator has the tags and the comment alone. |
| Sites | `/sites` | Regions as a tree with the sites in each, sites in no region apart, and tags, groups, carriers, and admin states. The name of a site opens its page. Each leads to the matching devices or interfaces. A site with no code says **No code**. |
| A site | `/sites/<uuid>` | [One site](#the-page-of-one-site): its state, its WAN circuits, and its devices as a list or as rows. |
| Dashboards | `/dashboards` | The built-in dashboards (overview, rankings, high priority, WAN circuits) and the [custom pages](dashboards.md) that operators and admins make and change. A page can hold plots of latency, graphs for each site, and stacked bands of circuits. |
| Rankings | `/rankings` | Top utilization (p95 of the window against capacity) and top errors, 10 to 100 rows, with coverage per row, interfaces left out and why, and CSV/JSON downloads. Errors per million packets read "under 0.01" when they are very few; "0" means none. Under the errors stand the **drops**, in / out: the packets that the interface dropped in the window. They do not change the rank. "Not supported" means that the device has no such counter, "not measured" that nobody counted, and neither is 0. |
| High priority | `/high-priority` | Every interface marked High priority, with its state, rates, utilization, errors and dropped packets, and a [small graph of its last 24 hours](#small-graphs-on-the-high-priority-page). |
| WAN circuits | `/wan`, **WAN** in the bar | Circuits with carrier, carrier circuit ID, state, traffic, use, errors, dropped packets, capacity, and a [small graph of the last 24 hours](#small-graphs-on-the-high-priority-page). A circuit that is [down](#the-state-of-a-port) and carried traffic in the last 10 days comes first, and then a circuit whose device gives no answer. Then comes the fullest, by the higher of in and out; a circuit with no known use comes last. |
| Health | `/health` (`/collectors` opens it too) | Each collector with its state, report age, and spool use, and the API's own components. A collector on this node that is not healthy says why beside its state. Under **Trouble**: each collector's state with its reasons (a report at most 180 s old), the recent problems, collector-side or device-side (device, what failed, when; at most 50 rows from the last 24 hours). For admins, every check of `vakr check health` with its status and detail. Performance: graphs over 1 h, 24 h or 7 d of the collector's CPU and memory against the host's, event-loop lag, polls late and missed, and spool use; the slowest devices by poll time; the API's slowest requests. A gap in the data is a gap, never zero. |
| Identity reviews | `/identity-reviews` | Interfaces that discovery could not match with certainty. Admins decide them here. |
| Search | `/search?q=` | Devices, interfaces, regions, sites, carriers, circuits, tags, and groups whose names contain the text. Each hit says which field matched, and "Retired" beside the name of a record that is retired: the search finds it, because its history is kept. The line above the hits counts them by kind, and says when a kind has more than the page shows, or when the search did not read the whole inventory. A UUID finds its device or interface when you type all of it. A circuit is found by its carrier circuit ID or its enterprise circuit ID, and the hit says which one matched. Every hit opens its page, so any interface's history is two steps from the search box. A search with one hit opens it at once, and **Back** leads to where you began. |
| Admin | `/admin` | Admin tasks: the collectors, where one that is gone for good is [retired](two-positions.md#retiring-a-collector) and restored, and where you set what a new device gets, kiosk tokens, the newest manual rediscoveries, and which moves the [plots of latency](dashboards.md#plots-of-devices) show (admins only). It says what is managed on the node and what is edited on the pages. Trouble and the health checks are on the Health page. |
| Keywords | `/admin/keywords` | The description [keywords](policies.md#keywords-on-the-keywords-page) in force, with how many interfaces each matches. Admins add, change and remove their own, and try a description first; the files' and the packaged ones are read-only (admins only). |

If an address has a filter that a list page does not know, such as `provider` in an old bookmark, or a value that it can't read, the page names the filter in a short notice and shows the list without it.

## What the page states mean

Every page says what it knows and what it does not. Colour always comes with an icon and words.

| State | You see | Means |
|---|---|---|
| Loading | "Loading …" | The first answer has not arrived. |
| Empty | A gray note, such as "No device matches these filters." | The answer is complete and has nothing in it. |
| Stale | An amber **Stale** note | The last refresh failed and the page still shows the previous answer, with its time; or the newest evidence for a device is older than the freshness threshold. The values are not current. |
| Partial | An amber **Partial** note listing what is missing | Telemetry cannot be read, a collector is unhealthy or silent, or an answer reached its size bound. Devices without fresh evidence show **Unknown**, never **Down**. |
| Permission denied | "Permission denied" | Your role cannot see or do this. |
| Backend unavailable | A red "Backend unavailable" note | `vakr-api` or its database did not answer. This is about vakr, not the network; the page retries on its own. |

Device states use the colours of blueprint 12.8: red for confirmed trouble (✖ Down), amber for degraded or unknown (▲ Packet loss, ? Unknown), green for healthy and fresh (✔ OK), and gray for administratively offline (○ Disabled). No icon is used for two colours, so the states read in grayscale.

## The overview

**The strip at the top** has the devices by state, how many have fresh, old or no evidence, the WAN circuits that use 80% or more, and vakr itself. Under each figure stand the states that it holds. A figure opens the list of the same devices.

**View** has two choices. Your browser keeps the last one, and the address holds it, so a link shows what you see.

- **Names** lists the devices in trouble, the worst first, with the state in few words, the site, the loss and the delay, since when, and the last 24 hours.
  - Three or more devices of one site with the same fault are one line, such as "8 devices, Down". Press **Show the 8** to see them. The list names at most 12 devices of a site; the site's page has them all.
  - Devices that vakr can't judge for one reason, such as a silent collector, are one line at the end. That says nothing of the devices.
  - With two collectors, a cell has both values, such as "49 / 62 ms", in the order of their names. vakr never makes one number of them. The last column has a bar for each collector. Its marks are those of [the ping strips](#the-page-of-one-device), in steps of 15 minutes.
  - "Since" is known for a device that is Down. For another state, or when nobody saw the start, the cell says so.
- **Squares** shows every site, as large as its trouble.
  - The line at the top counts the devices, the sites that have one, and the devices without a site.
  - A site with no trouble is one square, in a row with the sites of its size. A site without a device has a square too, and so have the devices without a site.
  - A site in trouble has a tile, the one with the most devices Down first. With up to 60 devices, each device is a square: large in trouble, small for the others. With more, a bar shows the whole site, and each kind of device in trouble has a line.
  - Every square has a sign beside its colour: ✖ Down, ▲ degraded, ? Unknown, ✔ OK, ○ not polled. The line above the squares names the one under the pointer or the keyboard.
  - **Tab** goes from tile to tile, and the arrow keys from square to square. **Enter** opens the device or the site.
- **Copy to a custom page** (operators and admins) makes a [page of your own](dashboards.md#copying-a-page) that starts with every part of this one. The page of a site and the page of a device have the same button.
- **Nothing moves under your pointer.** While you are in the names or on the squares, the states change where they stand. A line below says that a new order waits.

## The page of one site

1. **The name, the worst state, and how many devices are in trouble.** Under it stand the organizations that hirdir gives its devices, the code, and the local time. Links open its devices or its interfaces as lists, its form (admins), and its record in hirdir.
2. **Its WAN circuits:** those that are down first, then the fullest, each with its last 24 hours.
3. **Its devices,** in two views. **Split** has the list at the left and the chosen device at the right: its state, its pings and delay, and its first interfaces. **Rows** is a table; press a name to open the device in its place.

**A site with more than 30 devices is folded.** Devices in trouble stand first. More than five of one kind with the same fault are one line. The key devices follow, then one line for each kind with no trouble. Devices that nobody polls stand last, in lines of their own, with the reason. Press a line to open it: it shows 25 devices at a time. **Find a device here** looks in all of them.

**Sort** has **Worst first**, **Our order** and **Name**. While your pointer or your keyboard is in the list, the values change and no row moves. **Show the new order** takes the new order at once. The device at the right stays too while you are in its panel.

### Arranging a list

Operators and admins arrange the devices of a site, and [the interfaces of a device](#a-devices-interfaces), by hand. There is one order for everybody. Choose **Our order**, then press **Arrange**.

| To move a row | Do this |
|---|---|
| Anywhere | Drag its handle ⠿. Hold it near the edge of the window to scroll |
| One place | Press ▲ or ▼ |
| Far | Press …, type the place, and press Enter. **Find a row** finds it first |
| By keyboard | On the handle, press Space, move with the arrow keys, and press Space again. Escape puts the row back |

- **Each move is saved at once.** **Undo** takes the last one back.
- **Clear our order** takes every number away, and the standard order is back: by name, the key devices first. The stars stay. **Undo** brings your order back.
- **☆ Key** marks a key device of the site. Key devices stand above the others, and a row moves among those of its own mark.
- **If somebody else changed the order meanwhile,** nothing changes. The page names the rows, and shows their order. Make your move again if you still want it.
- In **Worst first**, trouble still comes first, and our order decides the rest. **Arrange** is off in the other two orders, and says so.

## Finding your way

The pages of a site, a device and an interface start with their place, such as "Americas > Central › Dallas DC1 › core1". Each part is a link, and the time range goes along. If you opened the page from a list, **Previous** and **Next** go through that list in its order. The list's name leads back to it. A page that you found by a search or by its address has no such buttons.

## Changing a comment or a tag

On the page of a device or an interface, and beside a site's list, operators and admins press the comment or the ✎ beside the tags. **Enter** saves, and so does leaving the box. **Escape** leaves the value as it was, and **Shift** with **Enter** adds a line. Tags have a comma between them. After a save, **Undo** puts the old value back.

If vakr refuses the text, the box stays open with the reason and with what you typed. If somebody else changed the record meanwhile, the page shows their value. Press Enter to save yours in its place, or Escape to keep theirs. **Edit** still opens the whole form.

**Nothing that you typed is lost without a word.** If you press a link or choose another device, vakr saves the text first and then goes on. If the text can't be saved, the page stays and says why. Then correct it, or press **Leave without saving**. The browser's **Back** saves nothing: the page asks you first. A state that you chose and did not save asks too. A page asks once, whatever is open on it.

## The page of one device

The page opens with what you came for. It fits the first window of a laptop.

1. **The name and the state.** The buttons stand beside the name: **Set state**, **Discover now**, **Edit**, and **Open in hirdir** for a device that hirdir manages.
2. **One line of facts.** A device that is down first says since when, and when it last answered. Where vakr doesn't know, it says "not known". Then come the organization, the address, the tags and the comment, which you can [change there](#changing-a-comment-or-a-tag). The region and the site stand above the name. What does not fit ends in "…"; **All facts** has the whole.
3. **The figures:** loss, delay, jitter, SNMP, how long the SNMP agent has run, and the interfaces that are up. Each names the collector that measured it, or says why there is no value. An old value reads "(stale)". Without a fresh SNMP answer, the count of interfaces reads "last known".
4. **The ping strips,** one for each collector:

| On the strip | Means |
|---|---|
| Green | Every probe was answered |
| Amber, half as high | Some probes were lost. In a long window: probes were lost in this step |
| Red, crossed | No probe was answered |
| A dashed edge | The device was in maintenance |
| Hatched | Nothing was measured. This is not "no answer" |

   The line above the strips names the newest stretch that was not answered. In a long window one step of the strip holds many polls, so the line counts the steps, such as "Lost probes in 3 steps of 10 min". **About these graphs** counts the polls themselves. A collector with no reading at all has its words there and no strip.

5. **The delay graph,** with a graph or a line for each collector. vakr never joins them.

**Show delay as** changes the drawing. Your browser keeps the choice, and nothing is sent to vakr.

| Choice | Shows |
|---|---|
| **Smoke** | The median of each poll in the colour of its loss, and around it, in grey, the spread of the probes. Each collector has a graph of its own, on one scale |
| **Line** | The median of each collector as a line, the first solid and the second dashed. The bars are lost probes, on the axis at the right |
| **Colour** | A row of cells for each collector, with more colour where it is slower. The scale runs from the lowest to the highest delay in the window. A crossed cell had no answer, and a hatched one was not measured |

**Read the smoke so:**

| In the graph | Means |
|---|---|
| Green stroke | No probe was lost |
| Blue stroke, with a small mark on the line "loss" | Up to 20% of the probes were lost: 1 of 5 |
| Orange stroke, with a taller mark | Up to 60% were lost: 2 or 3 of 5 |
| Red stroke, with a mark that is taller still | More than 60% were lost: 4 of 5 |
| No stroke, and a red mark of the whole height | No probe was answered |
| Nothing at all | Nothing was measured. This is not "no loss" and not "no answer" |
| Grey around the stroke | From the fastest to the slowest probe, and darker from the second to the second slowest. Wide smoke is a line with much jitter |

In a window of more than 1,200 polls (about 20 hours) a stroke stands for a step of many polls. The grey then goes from the lowest to the highest median, and the key says "range of medians". The loss is that of all probes in the step, so a short outage in a long step reads as a small loss. Choose a shorter window to see its polls. The colours are those of the theme. Light-cb and Dark-cb have shades that colorblind readers tell apart, and the marks say the same in every theme.

Below the interfaces are parts that open. The line of a closed part says what is in it, that it is loading, or that it could not be read. When you print the page, every part is on the paper, and each graph has the width of the sheet.

| Part | Holds |
|---|---|
| **About these graphs** | How to read them, how many polls lost a probe, the table of numbers, the quality markers, **CSV** and **JSON** |
| **All facts** | Every fact that vakr has: ICMP, delay, SNMP, `sysUpTime` with its disclaimer, intervals, and the system name, description, object ID, contact and location that discovery stored. Also each collector's own verdict, and who manages the device |
| **Hardware** and **Hardware changes** | [What the device reports](#a-devices-hardware), beside what hirdir declares |
| **Rediscovery** | What **Discover now** does, and how the last one ended (operators and admins) |
| **Identity reviews** | How many interfaces wait for an admin's decision |

## The page of one interface

1. **The name and the state of the port,** in one word: **Up**, **Down**, **Admin down** (a person shut it) or **Unknown**. Beside it stands the pair that the device reports, such as "up/down". The words, the signs and the colours are those of [the lists](#the-state-of-a-port).
2. **One line.** A port that is down first says since when, and when the last traffic passed. Then come the carrier, the circuit IDs, the tags and the comment. You can [change the last two there](#changing-a-comment-or-a-tag).
3. **The figures:** the traffic in and out with its share of the capacity, the largest use that was measured in the window with its time, the errors, the dropped packets, the packets, and the age of the reading. A figure without a value says why.
4. **The graphs.** **View** has two choices. **Three graphs** shows the traffic at full width, with the use beside the errors and the [drops](#dropped-packets). **One graph** has a switch between traffic and use, then the errors and the drops. The address holds the view, so a link shows what you see. Your browser keeps your last choice.
5. **Packets** and the **State timeline** follow.

Below are parts that open: **Numbers of these graphs** (one table for all graphs, the quality markers once, and the downloads), **Identity and circuit**, **Current values**, **Classification** and **Identity history**.

- **Edit** opens the form on the page. An admin has every field, an operator the tags and the comment. Press **Edit** again to hide the form; what you typed stays in it. If you leave the page with text that is not saved, it asks first. The edit page of a device asks too.
- **Pin** adds the interface to a [custom page](dashboards.md) (operators and admins).

### Dropped packets

A full circuit drops packets without one error, so vakr counts both and never adds them up.

- **On an interface's page** the drops have a small graph under the errors, with the same times and a scale of their own. Where vakr has no count, a line says why, such as "the device does not report dropped packets". The figures, **Numbers of these graphs** and **Current values** have them too.
- **In the lists**, on the dashboards and on a wall they stand under the errors: "0/12" is none in and 12 out since the last sample. In the view **One line** they are in the row that opens.
- **In the rankings** they stand under the errors of the window, and do not change the rank.

## Graphs

Graphs follow blueprint 12.6:

- **Range.** Choose 1h, 6h, 24h, 7d, 30d, 90d, or 400d, or **Custom…** for a range of 1 minute to 400 days, typed in the master time zone. The range stays in the address. The bar says a custom range in words.
- **Pick a range on a graph.** Click on a graph where the range begins, move left or right, and click where it ends. Or press the button, drag, and let go. A shaded box shows the range on every graph of the page, and the bar says its two times and its length. The second click may be on another graph of the page. **Escape** or **Cancel** ends it. Your browser's **Back** goes to the range before, so you can look closer step by step and come back. A range has whole minutes, 1 at least. It works with a mouse or a pen, on the page of an interface, the page of a device and the [custom pages](dashboards.md). With a finger or the keyboard, use **Custom…**.
- **Time zone.** Times are in the master time zone (`time.timezone`, America/New_York by default), named with the numbers of the graphs, or once above a group of small graphs, with the site's zone when it differs. The site's zone is information only. After `time.timezone` changes, reload open pages: they keep the old zone until then.
- **Resolution.** With the numbers of the graphs: native samples, native samples in buckets, or 15-minute rollups (used beyond 30 days). Points are capped at 1,200 per series; when the cap applies, the page says so.
- **Missing data.** A missing or invalid value is a break in the line, never a drop to zero. Shaded stretches mark quality problems, each with a letter: G gap, B invalid counter baseline, R agent restart, D counter discontinuity, P partial collection, C collector trouble, O above capacity. **Quality markers** lists them with the reason. The small graphs in a table have the shade without the letters: point at one, and its title says what is shaded. The last step of a graph is no gap while its next poll is not due yet.
- **Inbound and outbound.** Inbound is a solid line and outbound a dashed one. Traffic is green in and blue out, errors are dark red in and amber out, and dropped packets are violet in and orange out. Green and blue never stand for errors, drops or lost packets. The key has a short sample of each line. Two collector positions differ by dash pattern as well. Each position is its own series; vakr never merges them.
- **Two collectors in one graph.** When another collector took over a device in the time that you look at, the graph has both lines, each with its collector's name. The first one ends at the change, and the other begins there. A collector that got the device back has one line with a break, and the other one's line stands in the break. Where the other one read nothing in that time, the break is a gap: no measured value. The state timeline goes on over the change, and a note names both collectors.
- **Latency.** The median breaks where all probes were lost. **Smoke** gives it the colour of its loss, with the spread of the probes around it, and beyond 1,200 polls the band from the lowest to the highest median. **Line** has a line for each collector, and the loss as bars against the right-hand axis. [The page of one device](#the-page-of-one-device) says how to read both.
- **Capacity.** On traffic graphs, the **Show … capacity** box draws the capacity line, or one line for each direction when they differ. Each line's label names its direction, its rate, and where the rate comes from.
- **Average and peak.** In a window of 24 hours and more, one point usually stands for several polls. The thick line is their average. The thin line above it is the highest poll, so a short burst shows. The space between them has a light fill. Where the traffic is so bursty that the thin lines would cover the graph, the fill alone shows the peaks. The key above the graph says both: "Average / peak: Inbound (east): 255 / 412". A narrow graph under a wide one leaves out the first words, and the numbers keep that order. **Largest use** is the highest poll too. vakr knows in which stretch it was, and not the minute, so it says "in the 2 h from 14:00". A break in the thin line means that no peak is known there. Small graphs, on cards and in lists, have the average alone. The CSV and JSON files have the peak in `high`.
- **Hide a line.** Click its name in the key above the graph, or go to the key with **Tab** and press **Enter**. The peak goes with its average. A hidden line has its name struck out. Do the same again to show it.
- **The 95th percentile.** The **Show the 95th percentile** box draws a level line for each direction of the traffic and of the use, and gives the figures. For 95% of the time, the 15-minute average was at or below the line. vakr takes the average of each 15 minutes in the window, leaves out the highest 5% of them, and shows the highest one that is left. The box is on for 10 days and more, and off for less, until you choose. Your browser keeps the choice. "98% measured" says how much of the window has data: the rest does not count, and never as 0. With under 5 hours of data there is no line, and the page says why. A device that vakr polls less often than every 15 minutes needs a longer window for it. **Your carrier's bill may differ.** Carriers often use averages of 5 minutes, which usually give a slightly higher figure.
- **One cursor for the page.** Point at a graph, a ping strip or the state timeline: the same moment is marked in all of them, and each legend shows its values there. With nothing marked, the legends show the newest measured values. Values older than a poll interval have their time: "At: 17:14" in front of them, or "at 17:14" beside one. They are the last ones that vakr has, and not the current ones.
- **The slider.** **Read values point by point**, under the range, holds a moment in every graph. A screen reader hears the time and the values of all graphs. **Now** lets the moment go. The bar with the range and the slider stays in sight down to the last graph.
- **Exact values.** One table for the page gives the last value, the minimum, the mean, and the maximum of each series, and how many points were missing. The minimum and the maximum are single polls, and the maximum has its time. An interface's table has the 95th percentile too. It is in **About these graphs** on a device's page and in **Numbers of these graphs** on an interface's page.
- **Downloads.** **CSV** and **JSON** download the same window from the API (at most 20,000 rows and 4 MiB).
- **State timeline.** The interface page shows admin and oper state over the last 7 days of the range, with a table of every segment. A port that was down has no samples, and the timeline says "down" there. "No data" means that vakr does not know: the device was silent, nothing was stored, or vakr does not read the port now, such as an Ignored one.
- **Pictures.** Right-click a graph and choose your browser's **Save image as** or **Copy image**. The picture holds the drawing alone, not the interface's name, the time range, or the legend. Edge's **Visual Search** sends the picture to Microsoft.

### Small interface graphs

A device's page (**Graphs**) and a dashboard show one small graph for each interface.

- **The numbers.** In, Out, and Errors are the latest reading. Point at the graph, or move its slider, to read them at another time; the time shows under the slider. Move away to see the latest reading again.
- **Errors.** The latest reading counts errors since the last sample: **Errors 2/0** is 2 in and 0 out. At another time the graph gives errors per second: **Errors/s 0.033/0**.
- **The description** is cut after two lines. Rest the pointer on it for the whole text, or open the interface.

### The lists

The lists of devices, interfaces and WAN circuits fit a laptop's window ([E.59](../../tool-blueprint.md#e59-lists-of-devices-interfaces-and-circuits)). A cell may hold two values, one above the other, and the head of the column names both.

- **Sort** with the buttons in the head of a column. A column with two values has a button for each: **Traffic** sorts by the higher direction, and **in** and **out** by one.
- **More filters** opens the filters with no room in the row. The number beside it says how many of them are in use.
- **Old values** are faint. The end of the row says "(stale)" once, under the age, for all of them.
- **A device's name** is shown without the domain that all the names on the page share. A long one is cut with "…", never at the letters that tell it from the others. Rest the pointer on it for the whole name; a screen reader hears it whole.
- **Use** is in percent of the capacity in its direction. A use below a tenth of a percent reads "under 0.1%"; "0.0%" means no traffic. From 80% it is amber with ▲, and from 95% red with ■. These marks change no state. A line under the table says what they mean. The bar beside the number is left out where it has no room.
- **A device's state** is short here: **✖ Down**, or the reason alone, such as **▲ packet loss**, **▲ high latency** or **▲ SNMP failing**. An unknown state has its reason under it.

#### Two views of the interface list

**Two lines** shows every value in the row. **One line** shows more rows; press **▸** at the start of a row for the rest of its values. Your browser keeps the choice. The address has it too (`view=two` or `view=one`), so a link you share shows what you see.

#### The state of a port

| Word | Means | Colour |
|---|---|---|
| Up | The port works | Green |
| Down | The port lost its link: nobody shut it | Red ✖ when its last traffic passed at most 1 hour ago, orange ◆ to 24 hours, amber ▲ to 10 days, then grey ○ |
| Admin down | A person shut the port | Grey |
| Unknown | The device gives no answer, or there is no fresh reading; the reason is under the word | Grey |

When vakr can't read its telemetry, each port is Unknown, "telemetry unavailable", and the notice over the list says why. Beside **Down** you see since when, and under it when the last traffic passed: the time if it was less than 24 hours ago, else the day. "Last traffic not known" means that vakr no longer stores a sample with traffic. A port that lost its link more than once says so on its own page, such as "lost its link 4 times in the last 24 h". The device's own two states, such as "up/down", stand beside the word. Only a High priority, Primary, sticky or WAN port gets a colour when it is down. On any other port it is plain text, because nobody watches it.

With one **State** chosen, the list also says how many ports are Unknown. Any of them may be in that state too, so an empty list for **Down** does not mean that no port is down.

### The collector of a row

With two collectors, the lists and the rankings show the values of this node's collector. Some devices are read by the other one alone. Their rows have its values and a small mark with its name, such as "West". So both nodes show the same traffic. When you choose a collector under **More filters**, every row comes from that one, and a device that it does not read has no values.

A ranking over the time of a change counts the samples of the collector that reads the device now. Until its window has passed, such a row says "partial". So look at the port's graph for errors from before the change: it has both collectors.

When the other collector stands still, or this node cannot copy from it, the state of these ports is "Unknown" and the reason names the collector. vakr never says "down" for that.

### Small graphs on the High-priority page

Each row of the High-priority page, and of the WAN page, has a small graph of the interface's traffic over the last 24 hours, in the **Last 24 h** column. Inbound is the solid line, outbound the dashed one. A gap in the line is time with no data, never 0. Open the interface for the full graph and its numbers.

- **The graphs load as you scroll.** The page asks for the graphs of 12 rows at once, when one of those rows comes into view, and refreshes them every minute ([E.52](../../tool-blueprint.md#e52-operations-gates-pages-and-the-record)).
- **A row without a graph says why:** **Loads when shown** (not asked for yet), **Loading…**, **Load failed** with the reason, **Not available** (vakr can't read its telemetry; this says nothing about the interface; the notice over the list has the reason), or **No data** (every point of the 24 hours is a gap). **Stale** beside a graph means its last refresh failed.
- **Screen readers** hear the span, the last inbound and outbound values and their time, and how many points have no data.

## Graph together

Compare the delay of some devices, or see what some interfaces carry together. Everyone who signs in can do it, and nothing is saved.

1. Open **Devices** or **Interfaces**.
2. Tick the rows. The ticks last across pages and filters, and the page names the ticked rows that the list does not show.
3. Press **Graph together**.

| List | One graph takes | It shows |
|---|---|---|
| **Devices** | 1 to 8 devices | The delay of each device as a line of its own, with its ping strip under the graph. vakr never averages devices |
| **Interfaces** | 2 to 12 interfaces, of any devices | The sum of the traffic, the use of capacity, the packets, the errors, and the dropped packets, inbound and outbound apart |

With too few or too many rows the button is off, and the words beside it say how many a graph takes.

- **To change the choice,** go **Back** in the browser: the list still has your ticks.
- **To share the graph,** send the address of the page. It holds the devices or the interfaces, and the time range.
- **To keep it for everybody,** press **Save as page** (operators and admins). The [editor of custom pages](dashboards.md#building-one) opens with the section filled in. Give the page a name, add what else belongs on it, and save.

[Delay of a group](dashboards.md#delay-of-a-group) and [combined interfaces](dashboards.md#combined-interfaces) say how to read the graphs.

## Themes

A theme changes how the pages look: the colours, the type and the corners. It never changes what a page shows or what a colour means. Red still means a failure, amber a warning or an unknown state, and green a healthy one, each with its icon and words.

1. Choose the theme button, at the right end of the bar. On the sign-in page it is in the top right corner.
2. Choose **Light**, **Dark**, **Light-cb**, **Dark-cb**, **America**, **Energy**, **Federal**, **Military** or **Texas**. The page changes at once.

- **Light-cb and Dark-cb are for colorblind readers.** Their lines and states keep apart for red-green and for blue-yellow blindness. In the other themes some colours can look alike, but each state has its icon and words, and each line has its own style.
- **Match system** is the choice until you make one: Light, or Dark while your device asks for dark.
- **The browser keeps your choice,** and nothing is sent to vakr. Another browser or another device has its own choice. Signing out does not change it.
- **If your browser blocks storage,** it cannot keep a choice. There is no theme button then, and the page follows your device.
- **A page prints in Light,** whatever the theme. From Light-cb and Dark-cb it prints in Light-cb.
- **A wall display** gets its theme when you set it up ([kiosk displays](kiosk.md#setting-a-display-up)).

## Keyboard and screen readers

- **Tab** reaches every control, and the focused one is outlined. The first **Tab** reaches **Skip to content**.
- Table headers that sort are buttons: **Enter** sorts, the header says its order to screen readers, and the change is announced ("Sorted by Name, A to Z").
- Graph ranges are a group of buttons; the chosen one is marked pressed. **Custom…** takes any range from the keyboard. A range that is picked on a graph with the mouse is announced.
- A graph's key is one stop of **Tab**. The left and right arrow keys go from line to line, and **Enter** or **Space** hides a line or shows it again. A screen reader says "pressed" for a line that shows.
- Each graph has a text description. One slider reads all graphs of a page point by point, and one table has the exact values.
- A part that opens is a heading: **Enter** opens and closes it.
- On a narrow screen, such as a phone, no page scrolls sideways. A table wider than the screen scrolls in its own box, which **Tab** reaches and the arrow keys scroll.
- After a save, a retirement, or a change to many devices or interfaces, the focus goes to the message that says what happened, or to the next control. It never falls back to the top of the page.
- The theme button says what is chosen ("Theme: Texas"). **Down arrow** opens its menu, the arrow keys move in it, **Enter** chooses, and **Escape** closes it.
- Statuses are read as words ("Down", "Unknown — collector unavailable"); the icons are decorative.
- With "reduce motion" set in the operating system, nothing animates.

## Refresh

Pages refresh themselves while the browser tab is visible, and stop while it is hidden (Appendix E.31):

| Page | Every |
|---|---|
| Overview, device and interface lists, high priority, WAN | 30 s |
| Device and interface pages (current values), collectors | 30 s |
| Graphs | 60 s |
| Rankings, identity reviews | 60 s |
| A manual rediscovery or a check while it is queued or running | 2 s |

A refresh replaces values in place: the page does not flash, the keyboard focus stays where it was, and unchanged content is not announced again. A failed refresh is retried twice (after 1 s and 2 s) when vakr-api did not answer, and the page then shows the stale note until a refresh succeeds.

## Who sees what

Viewers and kiosk displays see every page. Everyone who signs in has the selection boxes and [**Graph together**](#graph-together) on the lists of devices and interfaces; a kiosk display has none. Operators also see **Set state** and **Discover now** on the device list, **Save as page** on what they graph together, **Set state** ([device states](inventory.md#device-states)) and **Discover now** on each device's page, and **Edit** on the page of a device and of an interface, with the tags and the comment alone. **Discover now** asks the collector to walk the devices now; each device's page shows the result when the collector has finished ([inventory](inventory.md#rediscovering-a-device-now)). While the request waits for a collector, **Cancel** beside it takes it back; a discovery that runs is never stopped. On the list, it asks for every selected device, at most 500, all or none: a refusal names each device and its reason, and nothing is queued. **Check now** sends one ping and one SNMP read from each collector, or from one, and shows what each of them got ([checking a device](inventory.md#checking-a-device-now)). It stands on the page of a device and in the panel of the selected devices, for at most 100 devices. Admins also see **Admin**, the health checks on the **Health** page, **Add a device** and **Edit**, **Add a site**, **Add a region** and the **Edit** link of each site and region, **Move to site** and **Retire** on the device list, every field of the annotation form and **Pin** on each interface's page, **Tag selected interfaces** on the interface list, the selection boxes and **Change selected interfaces** on each device's page, and the decision buttons on identity reviews. vakr-api checks every request itself; hiding a button is not the control ([API: who may do what](api.md#who-may-do-what)).

To answer an identity review, an admin chooses **It is \<interface\>** (the row is that interface, and its history continues) or **It is a new interface**, then confirms. The decision is recorded with the admin's name in the identity history and the audit log.

## Adding and changing devices

An admin adds a device with **Devices** → **Add a device**, and changes or retires one with **Edit** on its page. The fields are those of a `[[devices]]` entry in `inventory.toml`, and vakr applies the same checks ([inventory](inventory.md#adding-devices-by-hand-the-web-ui-the-api-and-vakr-device)). A problem is shown beside its field, with the word "Problem" and the field marked invalid, and the summary above the buttons, "Correct the marked fields.", takes the keyboard focus so a screen reader reads it first. After a save the page says what changed and repeats any warning, such as a device without an SNMP credential. Collectors discover a new device within a minute.

- **Several devices at once.** Choose **Several devices** above the form, and type or paste one device per line into the **Devices** box: a name, then a poll address, separated by a tab, a comma or spaces. The fields to the left of the box (above it on a narrow screen) go to every device. **Check** shows a table with each line's problem, or "Ready"; a shared field's problem shows beside the field, and the summary takes the keyboard focus. **Add N devices** shows once a check of the same list finds no problem, and adds them all or none. Then the page lists each device added, linked to its page. At most 500 at once ([inventory](inventory.md#adding-many-devices-at-once)).
- **A device `inventory.toml` manages** opens read-only: the page names the file, every field says "Managed by inventory.toml" in a plain note, and there is no Save button. Change the file and run `vakr inventory apply`.
- **Someone else saved first.** The page says so and offers **Reload the device**; your change is not applied over theirs (DB-003). What you typed stays until you choose Reload, even when you leave the tab and come back. When the page has read a newer version than the form has, a line above the form says so and offers **Reload**. If the newest version can't be read, your text stays too, and the page says why. The site, region, annotation and custom page forms work the same way.
- **On a peer node** the save is refused and the message names the primary, where the change belongs ([two positions](two-positions.md#what-a-peer-refuses)).
- **Retire device** asks once more, naming the device. A retired device stops being polled and keeps its history; set its admin state back to **Active** to restore it.

## Adding and changing sites

An admin adds a site with **Sites** → **Add a site**, and changes, retires, or restores one with its **Edit** link. The fields are those of a `[[sites]]` entry in `inventory.toml`: name, code, region (chosen from the list, each with its whole path), time zone, and description ([inventory](inventory.md#adding-and-changing-sites-by-hand)). Problems, a site someone else saved first, and a peer node's refusal are shown as on the device form.

- **A site `inventory.toml` manages** opens read-only, naming the file.
- **Retire site** is offered only while no device names the site, retired devices included. Otherwise the page says how many do and links to them, so you can move them first. A device that `inventory.toml` manages moves only in that file, even when it is disabled ([inventory](inventory.md#adding-and-changing-sites-by-hand)). A retired site keeps its name, and no device can name it: the device form and **Move to site** leave it out. Filters, links, and dashboards that already name it show `<name> (retired)`.
- **Show retired sites and regions** on the Sites page lists retired ones too, marked "Retired". Open one and choose **Restore site** or **Restore region** to use it again. What you typed in its form stays, so you can save it after the restore. When someone else changed the record meanwhile, the form shows the newest version instead, as **Reload** does.
- **Two regions may each have a site of one name.** vakr saves the second one and says so in a warning. Wherever a site shows, its region's path shows with it, such as `Americas > Central`, and every choice of a site has the path too. A site code belongs to one site: a taken one is refused, and the message names the other site.

## Adding and changing regions

An admin adds a region with **Sites** → **Add a region**, and changes, moves, retires, or restores one with its **Edit** link. The fields are those of a `[[regions]]` entry in `inventory.toml`: name, code, parent, and description.

- **Parent** is the region that this one is inside. **None** puts it at the top. Choosing another parent moves the region with everything in it. The list leaves out the region itself and every region inside it.
- **A region `inventory.toml` manages** opens read-only, naming the file. A site in it can still be changed in vakr if vakr manages the site.
- **In a loop: choose another parent** marks a region whose parents lead back to itself. Only damaged data does that. Open the region and choose another parent, or **None**.
- **Retire region** is offered only while no site and no region in use is directly in it. Otherwise the page says how many are: move or retire them first. Retired ones don't count. Nothing can be put in a retired region, and a site or a region in one can't be restored until that region is.
- **Filtering by a region** includes every region inside it, on devices, interfaces, WAN circuits, rankings, and in dashboard widgets. With a site chosen as well, both must match.

## Moving and retiring many devices

On **Devices**, an operator or an admin ticks devices, or the box in the head of the column for every device on the page. The first tick opens the panel **Change selected devices**. The selection lasts across pages and filters, and the panel names the selected devices that the list does not show. **Set state** gives them one state: Active, Maintenance, Ping (ICMP only) or Disabled ([device states](inventory.md#device-states)). It works on every device, also one from `inventory.toml` or hirdir; the source's stricter state still counts. With two collectors, **Collector** says how one of them polls the devices: On, Ping only or Off ([which collector polls a device](inventory.md#which-collector-polls-a-device)). An admin also has **Move to site**, which gives every selected device one site or no site, and **Retire**, which retires them after one more confirmation. One change covers up to 500 devices and is all or nothing: if a move or a retirement names a device that `inventory.toml` or hirdir manages, or any device fails its checks, nothing changes and the page names those devices. The panel stays when a change empties the list, and says what the change did. When a change empties the last page of a longer list, the page before it shows. To empty a site before you retire it, open its **Edit** page and follow **Show these devices**.

**Collectors** on a device's page opens the same choice for one device, beside what each collector sees now. Each collector has a **Save** of its own. For a device of `inventory.toml` the file decides, and the box says so. A node with one collector shows no choice.

**Set state** on a device's page (**State** for a viewer) opens a box that shows what counts, such as "Disabled (by hirdir)", vakr's own state, and the source's state. An operator or an admin sets vakr's state there.

## Classifying interfaces

On an interface's page, **Classification** shows the [tier](policies.md#the-three-tiers) and where it comes from (a mark, its description, a policy rule, or none of them; for a keyword, its text, such as "Ignored (by keyword shutdown)"; for a rule, "by a policy rule"), the sticky and WAN flags, the vakr tags and the tags its description gives it, and whether it is still **not yet classified**. Admins change the annotation in the form that **Edit** opens: interest (High priority, Primary, Other, Ignored, or Not marked), sticky, WAN circuit, **Not a WAN circuit** (off the WAN page, whatever a keyword says), the circuit's fields, capacity override (whole bits per second), vakr tags, and comment. Description tags are not edited here; they follow the description.

The circuit's fields describe the circuit on this interface:

| Field | What to enter |
|---|---|
| Circuit type | Internet, MPLS, Point to point, Dark fiber, Wavelength, Voice, or Other. A type that your team added to hirdir's list shows as hirdir writes it |
| Carrier | The company that provides the circuit |
| Carrier circuit ID | The carrier's ID, as the carrier writes it |
| Enterprise circuit ID | Your own ID for the circuit, at most 100 characters |
| Download rate, in | The rate of traffic into this interface, in Mb/s. Blank: the port speed |
| Upload rate, out | The rate of traffic out of this interface, in Mb/s. Blank: the port speed |
| Circuit port speed | The speed of the circuit's port, in Mb/s, in each direction |

- **A blank rate takes the port speed.** A circuit with a port speed of 1000 Mb/s and an upload rate of 40 downloads at 1000. One rate alone needs the port speed, or the other rate: the form names what to add.
- **Rates** are 0.01 to 10,000,000 Mb/s, with two decimals at most.
- **Utilization** in each direction is measured against the first of these that is set: the capacity override, the circuit's rate in that direction, the circuit port speed, then the speed the device reports. Every page names the one it used. Lists, WAN circuits, and rankings show two capacities, **in** and **out**, when they differ. In the rankings and on an interface's page, use over 100% in either direction has the mark **▲ Over capacity**. [The lists](#the-lists) mark the number itself. Neither is an alarm: it changes no state.

To work through the interfaces nobody has classified, open **Interfaces**, tick **Only not yet classified** under **More filters**, select the rows (or every row on the page, with the box in the head of the column), name the vakr tags to add or remove, and choose **Apply**. One change covers up to 500 interfaces and is all or nothing: if `inventory.toml` governs any of them, nothing changes and the page names them. Tagged interfaces leave the "not yet classified" list; when none is left, the panel still says what you did. The same filter is under **Show other interfaces** on each device's page.

### A device's interfaces

A device's page lists its interfaces in three sections: **Primary interfaces** (High priority first), **Other interfaces** and **Ignored interfaces**. The last two load when you ask for them, 25 to a page. vakr polls nothing of an [Ignored](policies.md#ignored-interfaces) interface, so it has no traffic, status or graph. A row that a keyword ignores names the keyword, such as "by keyword shutdown".

- **The `ifIndex` column** shows the number the device gave the interface at its last discovery. Use it to compare with other tools. It can change after the device restarts, and vakr never uses it to tell interfaces apart.
- **Admins change many interfaces at once.** Tick the box at the left of each row, or **Select all** in a section, for the rows shown. From the first tick, **Change selected interfaces** gives the actions: **Set High priority**, **Set Primary**, **Set Other**, **Ignore** and **Stop ignoring**. The count of selected interfaces is read out as it changes.
- **One change covers up to 1,000 interfaces of the device, all or nothing.** If `inventory.toml` governs one of them, or one to ignore carries a circuit, nothing changes and the page names each one.
- **Stop ignoring** takes the mark away: the interface goes back to the tier its description's keyword gives, then a policy rule's, else Other. Its graphs show no data for the time it was ignored. If it was down when it was ignored, its state timeline can go on with "down" until vakr reads it again.
- **Operators and admins arrange the interfaces by hand.** Press **Arrange**: the interfaces stand in their groups, and you [move a row](#arranging-a-list) inside its group. A tier's sticky interfaces and its WAN circuits are groups of their own, because they lead the tier. vakr stores the order as numbers, which `inventory.toml` and `vakr interface order` set too ([inventory](inventory.md)). If `inventory.toml` governs an interface that must change, nothing changes and the page says so. A viewer sees the order, but no **Arrange** button.

### A device's hardware

The **Hardware** part of a device's page shows what the device reports, beside what hirdir declares (ADR-038). vakr reads it at each discovery. Nobody edits it in vakr.

- **Device and hirdir side by side:** the form, the vendor, the model, the PID, the serial number and the software version, and for a stack the count of its members. The hirdir column shows only for a device from hirdir. The **Model** row shows the model that vakr finds in hirdir's catalog from the device's PID or `sysObjectID` (E.47). hirdir declares no software version, so its column shows "—" there.
- **The Vendor row** gives one name for one maker, and says where it comes from ([Appendix E.76](../../tool-blueprint.md#e76-one-name-for-one-maker-and-the-software-version)). The maker's number in the device's SNMP ID (`sysObjectID`) gives the name, and the chassis' own code confirms it. The device's own words follow where they differ, such as "Cisco Systems Inc". **Not confirmed** means that only one of the two numbers is known, as before the first discovery after an update. Where nobody names the number, or there is none, the row shows the device's own words, else the vendor of the model that vakr finds in the catalog, unless that vendor has another number. If the two numbers disagree, the row shows no name and both numbers.
- **The Software row** shows the version in the device's description (`sysDescr`), else the chassis' own.
- **Differs** marks a value that hirdir declares and the device reports otherwise. vakr compares the form, the PID and the serial number without regard to case, and a value missing on either side is no difference. The vendor differs where hirdir's is neither the catalog's name for it nor one of its other names. vakr does not compare the vendor where the catalog has none for the device, where the two numbers disagree, or where the recognized model's vendor has another number than the device's. The model differs where hirdir names another model of the catalog. Two spellings of the same model's PID, such as an alias, don't differ.
- **A stack** is a device that reports more than one switch. A Catalyst 9300 alone is single, though it reports a stack entry. The form is compared only where hirdir records a single device or a stack.
- **Stack members** is a table of each switch: its number, role, state, model, serial number, and whether it is the active switch. A member is part of the device, never a device of its own.
- **Stack ports** is a table of each stack port of a Cisco stack: its switch, its name, and its state (`up`, `down` or `forced_down`). The device names a stack port only by its `ifIndex`. vakr shows the name of the interface that had that `ifIndex` at the last discovery, else "ifIndex" and the number. The switch comes from the name, such as 2 for `StackSub-St2-1` on a Catalyst 9300, or 1 for `StackPort1/1`; a name without a switch number shows none.
- **Changes** lists what the device reported differently at a later discovery, newest first: when, the set, the object, the row, the value before and after, and what read it. "—" alone means no value: it appeared or went. The newest 10 show at first; **Show all** shows every change that vakr keeps, up to 200 for each device. A device that changed nothing says "None yet." The list is read again when the page shows a new discovery, not every 30 s.
- **A missing value** shows "—" and a short reason: **not read yet**, **not supported**, **read failed**, **left blank**, **not found**, or **two maker IDs** for a vendor whose two numbers disagree. It is never an empty cell or a zero.

The page shows the text a device reports as plain text only. The system name, description, object ID, contact and location are in the page's **All facts**, each on one line of at most 255 characters. `vakr device hardware DEVICE` prints all of it on the node, with the whole values, and `--history` prints the changes ([inventory](inventory.md#adding-devices-by-hand-the-web-ui-the-api-and-vakr-device)).

## Kiosk displays

The overview, high-priority interfaces, WAN circuits, and rankings also run on a wall display without anyone signing in: `/kiosk/overview`, `/kiosk/high-priority`, `/kiosk/wan`, `/kiosk/rankings`, or several in turn with `/kiosk/rotate?pages=overview,wan&every=60`. An admin creates a kiosk token (**Admin** → **Kiosk tokens**, or `sudo vakr kiosk create`) and pastes it once at `/kiosk/setup`. Custom dashboards run there too, at `/kiosk/dashboard/<uuid>` or as `dashboard:<uuid>` in a rotation; a page for any device names its device too. See [kiosk displays](kiosk.md) and [dashboards](dashboards.md#on-a-kiosk-display).

## Not in this release

Public dashboards, policy explanations, and live updates (server-sent events) come later.

## Troubleshooting

| Symptom | Check |
|---|---|
| `https://vakr.example.net/` answers `{"code":"not_found",...}` | The web files are missing. `journalctl -u vakr-api` names the directory in an `api.web_unavailable` line; reinstall the package. |
| The page is blank | Use a current browser with JavaScript on. The page loads only files from vakr's own address; a proxy that rewrites pages or adds scripts will be blocked by the page's Content-Security-Policy. |
| Everything shows Unknown | Read the **Partial** note: telemetry unavailable or a silent collector. `vakr check health` and the Health page say which. |
| A collector shows degraded | The Health page says why, and lists the recent problems. See [when the collector is degraded](collector.md#when-the-collector-is-degraded). |
| Times look an hour off | Every page shows times in the master time zone, never in your browser's zone, and names it beside each time, or with each graph or group of graphs. Set `time.timezone` in `/etc/vakr/config.toml` ([configuration](configuration.md)). |
