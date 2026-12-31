# ADR-041: Custom pages from the sections of the standard pages

| Field | Value |
|---|---|
| Status | Accepted 2026-12-24 (the owner's decisions; the numbers of E.61 are proposed, from a measurement) |
| Date | 2026-12-24 |
| Decides | What a custom page holds, how it is stored, who may change it, and who works out its devices |
| Requirements | UI-004, DASH-006, DASH-007, DASH-010, DASH-T06, DB-003, META-008, MPOS-008, SEC-006, SEC-018, SEC-019; Appendix E.31 #17, E.61 |
| Related | ADR-035 (web pages), ADR-040 (roles), E.47 (the model catalog), E.56 to E.59 (states of ports, dropped packets, the pages and the lists), E.60 (latency, sites and our order) |

## Context

The owner, on 2026-12-24: "Consider support in vakr for custom dashboard / detail pages to be created by operators, where all page sections are available to add into a page [...] a copy of standard page can be used as the basis of a new custom dashboard and each widget changed or customized by the operator". And on who may do it: "operators can change pages and all see the pages, none private".

Where vakr stood before this decision (E.31 #17):

- A dashboard held up to 12 widgets of four kinds. Each had one drawing, over the full width.
- Only an admin could make one.
- A widget chose its devices by one site, region, tag and group together. No mix, no name pattern, no "without".
- No page could be made once and opened for each device.

## Options

**A new record for custom pages, beside dashboards.**

- For: nothing of today changes.
- Against: two editors, two addresses, two wall displays and two sets of rights for one idea. Every stored dashboard would need a move by hand.

**Dashboards grow into custom pages** (chosen).

- For: one record, one set of routes, one address on the wall. The versioned widget format exists for this (DASH-007), so a stored dashboard upgrades itself when it is read.
- Against: the word "dashboard" stays in the API and the database, while the pages say "page".

**The page's answer carries every value, graphs too.**

- For: one request for a page.
- Against: a page with a graph for each of 86 sites would read 172 histories before it shows anything. E.31's rule is that a graph asks when it comes into sight.

**The page's answer names what each section reads** (chosen).

- For: the first answer is small and quick, and a graph asks only when a person can see it.
- Against: more requests in all. E.61 bounds them.

**The browser works out which devices a section covers.**

- For: no new code on the server.
- Against: each client needs the whole inventory and its own rule for patterns, regions and kinds. The wall, the editor and the page could then disagree.

**The server works it out at each read** (chosen).

- For: one rule. A new router joins a page of routers on its own.
- Against: some work at each read. It is bounded, and measured in E.61.

## Decision

1. **A custom page is a dashboard record.** Same record, same routes, same version check and audit. The widget schema goes from 3 to 4. A dashboard of schema 1, 2 or 3 opens as it was, on the page and on the wall.
2. **A page is about a set of devices, or about any device.** A page for any device is made once and opened for one device by its address. The answer names the device before it and after it.
3. **Every section has a title, a drawing, a width and a height.** One table of kinds in the code says which other choices each kind takes. The codec, the API's schemas and the limits follow that table.
4. **The server works out the devices, the interfaces and the collectors of a section** at each read. A definition names records by ID. Only a name pattern and a kind of device are text.
5. **A name pattern is never a regular expression.** It has `*` and `?`, and a match takes one step for each character of the name.
6. **Operators and admins make, change, copy and delete pages.** Everyone signed in sees every page. No page is private, and no page has an owner. A kiosk display stays a reader.
7. **The server gives each standard page as a template** with every section of that page. A copy is a new page that starts from it. The standard page never changes.
8. **No migration of its own.** What a page is about is stored with its sections, under the number of the widget schema.

Appendix E.61 holds the details and the numbers.

## Consequences

- An operator can build a page at night without an admin. Every change is in the audit log with their name.
- One person can spoil another's page. The version check stops a silent overwrite, but there is no undo of a saved change. The audit log says who changed it, not what it held.
- A release before schema 4 cannot read a page that this one saved. It never has to: this release also brings metadata migration 0024 (Appendix E.60). A peer that still runs the older release refuses the whole copy, keeps its last one, and goes on polling until it is updated too (E.13). An older release refuses the whole database, so a step back needs the metadata backup from before the update, and the pages saved since are then lost.
- **Widget schema 5** adds two kinds of section, `combined` (interfaces added up) and `group_delay` (the delay of a group of devices), and changes nothing that schema 4 wrote. It needs no migration. A release of schema 4 names a page that this one saved, says "update vakr", and opens every page saved before. A peer that still runs it goes on copying, and shows the page once it is updated. Without a new number the older release would call the page damaged.
- From this release on, a list of pages names a page that it cannot read, with the reason, and shows the others (E.61 #21).
- The standard pages and the custom pages can draw from the same parts, so they need not drift apart. The server keeps the same rule: a section asks the services of the lists, the sites and the latency answer, and has no judgement of its own.
- A new section of a standard page must also become a kind and join the template. A test holds each template to the list of its own page.

## Rollback and revisit criteria

- Limit the right to admins by taking `Permission.EDIT_PAGES` from the operator role.
- Revisit "none private" if a team asks for drafts, and the limits of E.61 when a site has more than 100 devices.
