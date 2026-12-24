# ADR-040: Device state as a running status

| Field | Value |
|---|---|
| Status | Accepted 2026-12-17 (the Architect's decision) |
| Date | 2026-12-17 |
| Decides | Who sets a device's state, where the state of its source goes, how the two combine, and which roles may set it |
| Requirements | Blueprint 3.1, 7.5; META-008, META-021, META-025, META-026; SEC-005, SEC-006; Appendix E.12, E.44, E.45 #1 to #10 |
| Related | ADR-037 (inventory from hirdir), E.43 #21 (two stored states), E.44 (the Ping state) |

## Context

The Architect, on 2026-12-17: "why "Set state" controlled only by the device original source: hirdir, inventory.toml, and allowing only devices added through the web interface or CLI to have state modified easily by the NOC operator especially during night shift when no admins are available? Prefer to manage state in vakr as a runtime status, sticky across service restarts and reboots, and consider allowing hirdir as a second method to change state on devices it shares with vakr".

Where vakr stood before this decision:

- Each device stored two states: vakr's own and hirdir's. The stricter counted, in one order: Active, Maintenance, Ping, Disabled, Retired.
- `inventory.toml` wrote vakr's own state. The file decided every field of its devices, so the web UI, the API and the command line refused any change, the state too.
- The bulk **Set state** refused every device that was not added in vakr, hirdir's too, with no reason of its own (E.44 #6).
- Every write needed the admin role. A kiosk token was an operator. So no NOC operator could pause a device.
- A Ping device that hirdir put in Maintenance stayed Ping, without the Maintenance mark (E.44 #1).

## Options

**Keep the state locked to the source.**

- For: one writer for each field, so a file apply or a hirdir pull never undoes a person's change. The file in git is the whole record. It matches Move and Retire.
- Against: the night shift can't pause a device without an admin, and without root for the file. State is operational and short-lived, not inventory. The bulk refusal of hirdir devices had no reason at all.

**Make vakr's own state a running status, with the source's state as a second layer** (chosen).

- For: a NOC operator acts at once, on any device. No source undoes a person's change, because each writes its own layer. vakr never brings back a device that its source ended, because the stricter layer counts.
- Against: two places to look. The device page must say which layer counts, and a person can't make a device less strict than its source.

The lock is right for the inventory fields (name, address, site). It is not right for the state.

## Decision

1. **vakr's own state is a running status** for every device, whatever its source. People set it on one or many devices from the web UI, the command line and the API. It stays in `metadata.db`, so it holds across restarts and reboots.
2. **The source's state is a second layer.** `inventory.toml`'s `admin_state` and hirdir's state are written there, each by its own source only. Metadata migration 0016 moves the file's values. An apply never undoes a person's change, and vakr never brings back a device that its source ended. A person can't make a device less strict than its source: that change belongs at the source. The device page shows both layers.
3. **State in two parts:** what is polled (all, ICMP only, nothing) and a Maintenance mark. The most restrictive polling of the two layers counts, and the mark holds while either layer says Maintenance. Retired ends the device. A Ping device that hirdir puts in Maintenance gets ICMP alone and the mark.
4. **Three roles.** `viewer` views only; kiosk tokens are viewers. `operator` views and sets a device's state: Active, Maintenance, Ping and Disabled, not Retire, and no inventory edits. `admin` does everything. Each state change is audited with its actor. *Added later:* an operator also orders interfaces (Appendix E.49 #11), and changes the comment and the tags of a device and of an interface (Appendix E.56 #15 to #17).
5. **hirdir** keeps writing its layer through its pull. That `ping` joins the contract's values for vakr, and that vakr's report gives hirdir vakr's own state, is a contract change made beside this one (netops-contract D-20).

Appendix E.45 decisions 1 to 10 hold the details.

## Consequences

- A NOC operator can pause, ping or disable any device at night without an admin.
- `vakr inventory apply` and a hirdir pull no longer touch a person's state.
- A kiosk token can no longer set a state. It could change nothing before either.
- The `vakr` group is operator on the local socket, and `vakr-view` is viewer.
- The status table and the polls carry the Maintenance mark of either layer, also on a Ping device.
