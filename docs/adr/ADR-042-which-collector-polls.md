# ADR-042: Which collector polls a device

| Field | Value |
|---|---|
| Status | Accepted 2026-12-31 (the owner's decisions) |
| Date | 2026-12-31 |
| Decides | How a person says which collector polls a device, what the nodes do for a device that only one of them reads, how a check on demand travels, and how a collector is added, and retired when it is gone (2027-01-01) |
| Requirements | MPOS-008 (changed), MPOS-009, MPOS-010, MPOS-011, MPOS-012, MPOS-013; MPOS-T07 to MPOS-T12; Appendix E.83 to E.90 |
| Related | ADR-024 (two positions), ADR-038 (the walk of the hardware), ADR-040 (the state of a device, and who may set it) |

## Context

The owner, on 2026-12-31: "there are some devices only one collector can reach and this is expected on some enterprise networks, where not all devices are reachable from both collectors and this isn't an error condition, especially during a roll-out where many devices may only allow one collector and only select devices allow both". And then: "yes to three options per collector - ping only, on and off. yes, on-demand checks where a device can be checked from each collector which sends one ping and one SNMP read from one or both collectors".

Where vakr stood before this decision:

- Both collectors polled every device. A device that only one could reach read "Reachable from west only", amber, for good. hirdir heard "degraded".
- The collector that could not reach it asked again at each poll, and waited for no answer.
- The primary alone stores what a discovery finds (ADR-024). So a device that only the peer reaches had no interfaces, and no traffic.
- Nothing said whether a collector could reach a device before someone relied on it.

## Options

### Where the choice is kept

**Two columns, "primary" and "peer".** Simple, but the meaning swaps when the roles are changed. Refused.

**A table with a row for each device and collector.** The database checks the collector's ID. Each list of devices costs a read more, also where nobody chose anything.

**A list in a column of the device** (chosen). It costs no read, moves the device's version, and reaches the peer with its device. The store checks the collector's ID when a device is written.

### Who discovers a device that the primary does not read

**Nobody, and a person enters the interfaces.** No traffic without hand work. Refused.

**The peer writes the interfaces itself.** Two nodes would then decide the identity of interfaces, and after a partition they would disagree. Refused.

**The peer walks the device and hands the walk over** (chosen). The primary applies it by its own rules, as it does its own walks. Identity stays with the primary.

### How a check reaches the other collector

**Through the copy of the metadata.** It takes up to two minutes, and a peer writes no metadata. Refused.

**The node that was asked calls the other node with the replication token** (chosen). The answer is there in seconds. The token can then make the other node send a ping and an SNMP read to a device that it knows, and make a peer discover one (**Discover now**, E.85 #7), and nothing else. A right of its own would need new tokens on every pair.

### What becomes of a collector that is gone for good (2027-01-01)

The owner: "yes, collector choice should include adding and removing/retiring a collector". This decides the retiring.

**Delete its record.** Every observation names its ID, so its history would lose its position. Refused.

**Let the new node take the old ID alone.** The runbook does so, and it still works. But it needs the old file or the old ID, and it does not help where a position ends for good.

**Retire the record** (chosen). It stays with its history, every list leaves it out, and its name is free.

### How a new collector comes (2027-01-01)

The owner: "yes to both, two positions only".

**It registers itself, On for every device.** So it was. In a roll-out each device that does not allow it turns amber until somebody acts. It still works for a node that nobody added.

**A page that adds it.** The new node needs a token and a shell, and a token shown in a browser can stay in its history. Refused.

**A command on the primary makes the record before the node runs** (chosen). The node starts with that ID, and with what the record says.

**More than two collectors.** Each node has one `primary_url` or one `peer_url`. Refused for now.

## Decision

1. **Three modes for each device and collector:** On (ping and SNMP), Ping only, and Off (nothing is sent). Without a choice a collector is On, so an update changes nothing. Off at every collector is refused: Disabled is the state for that.
2. **The state of the device goes first** (ADR-040). A disabled device is polled by nobody, whatever was chosen.
3. **Operators and admins set it,** as they set the state. For a device of `inventory.toml` the file decides, and the page shows the choice and names the file. For a device of hirdir vakr decides.
4. **A collector that is Off has no part in the state.** The device is "Polled by East", and no longer amber. The coverage and gaps reports expect polls from the moment of the choice on.
5. **The peer walks what the primary does not read,** and the primary takes the walk.
6. **Every page shows the figures of a collector that reads the device,** by one rule (Appendix E.83 #4). A graph over the time of a change has both collectors' lines, each with its name, never joined.
7. **One counter is never counted twice** (MPOS-008, changed). A sum takes each circuit from one collector, and two circuits may come from two. Before, a sum had one collector for all of them, so a circuit that only West reads was missing from a sum on East.
8. **A check asks one or every collector:** one ping, up to two more when the first gets no answer, and one SNMP read. It changes nothing that vakr knows of the device. Where the other node is silent, the answer says that.
9. **A rollback restores the backup** from before the update, so choices made since are lost.
10. **An admin retires a collector that is gone for good,** and may bring it back. It has no part in anything from then on, and its graphs keep their line until then. vakr refuses this node's own collector, one that still reports, and one without which a device would have no collector. The name of the retired one is free, so a node that was built again registers by itself (Appendix E.89).
11. **`vakr collector add` adds the second collector on the primary,** with what it starts with: On, Ping only or Off. Each device stores that as its own choice. The new node starts under the ID that the primary gave. A lost node is built again in the same way. Retiring a collector ends its token (Appendix E.90).

Appendix E.83 to E.90 of the blueprint hold the details.

## Consequences

- A person decides, not vakr. vakr never turns a collector off by itself, because a wrong access list would then say nothing.
- The Devices list finds what needs a choice: the filter for devices that one collector alone reaches now.
- A node that was built again without its `collector/identity.json` has a new ID, and is On for every device. Keep that file, or write it again with the old ID, and the node has its choices. Or retire the old collector, and the node starts with a new one. `vakr collector add` prints the steps for both.
- Both nodes must run one release, as before (ADR-024). Update the primary first, then the peer.
