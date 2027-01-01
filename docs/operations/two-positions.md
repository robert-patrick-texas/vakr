# Two positions

vakr can run as two complete nodes at two network vantage points, for example `east` and `west`. Each node polls every device from where it stands, unless a person [chose otherwise for it](#a-device-that-one-collector-reads), stores what it sees, and serves the web UI, the TUI, and kiosk displays on its own. One node, the **primary**, owns inventory, accounts, and dashboards. The other, the **peer**, copies them from the primary every 60 seconds. During a partition both go on polling everything they can reach, and the peer works from its last-known copy (ADR-024, blueprint 27.5).

Two things replicate:

- **Metadata**, from the primary to the peer: inventory, interface identity and annotations, sites, tags, groups, policies, accounts, dashboards, the order of a site's devices, the display settings, and identity reviews.
- **Observations**, both ways: each node pulls the other's collector observations every 30 seconds, so every device view shows both positions' verdicts side by side, with the composite status ("Reachable from east only"), and the latency graphs show one series per position ([observation replication](#observation-replication)).

Contents:

- [Planning](#planning)
- [Setting up the primary](#setting-up-the-primary)
- [Setting up the peer](#setting-up-the-peer)
- [The way back](#the-way-back)
- [What a peer refuses](#what-a-peer-refuses)
- [Observation replication](#observation-replication)
- [A device that one collector reads](#a-device-that-one-collector-reads)
- [During a partition](#during-a-partition)
- [Losing the primary](#losing-the-primary)
- [When the old primary comes back](#when-the-old-primary-comes-back)
- [Swapping the roles on purpose](#swapping-the-roles-on-purpose)
- [Watching replication](#watching-replication)
- [Rotating and revoking the token](#rotating-and-revoking-the-token)
- [Taking the primary's records whole](#taking-the-primarys-records-whole)
- [Two collectors of one name](#two-collectors-of-one-name)
- [Retiring a collector](#retiring-a-collector)
- [Building a node again](#building-a-node-again)
- [Troubleshooting](#troubleshooting)

## Planning

| Decision | What to choose |
|---|---|
| Which node is the primary | The one people use to change inventory, accounts, and dashboards. |
| Positions | Short labels shown in every view, such as `east` and `west`: letters, digits, `.`, `_`, `-`, at most 32 characters. |
| The primary's address | An `https://` URL the peer can reach, normally the primary's reverse proxy ([web access](web-access.md)). Plain HTTP is refused. |
| The peer's address | An `https://` URL the primary can reach. The peer needs its own reverse proxy and certificate for it, as the primary has ([web access](web-access.md)). |
| Firewall | Port 443 both ways: each node pulls from the other one. |
| TLS trust | Each node verifies the other one's certificate like any outbound HTTPS. A private CA goes in with `sudo vakr tls trust-ca FILE`, on both nodes ([updates](updates.md#trusting-the-ca)). |
| SNMP credentials | Each node has its own `/etc/vakr/secrets/credentials.toml`. The peer needs every credential that the devices name ([credentials](credentials.md)). Without it, it pings a device and reads nothing. |
| Proxy | `network.https_proxy` and `network.no_proxy` apply, as for self-update. |
| Release | Both nodes must run the same vakr release: the peer refuses metadata from another schema version. |
| SNMP source addresses | Each node's own `snmp.source_ipv4` and `snmp.source_ipv6`, in its own `config.toml`, when the host has several network paths. Permit both nodes' addresses in each device's SNMP access list ([SNMP](snmp.md#port-context-and-source-address)). |

Configuration files stay node-local. Copy `/etc/vakr/policies.toml` and any `[interface_classification]` keywords from the primary to the peer, so both classify interfaces the same way, then run `sudo systemctl reload vakr-collector` on the peer to apply them without a restart.

## Setting up the primary

The primary needs nothing new beyond `vakr-api` and its reverse proxy. Give it a position, and start it. Its own collector must have run once before you add the other one. A node that ran alone had the name of its host as its position. Its collector takes the new one when it starts, and so does each section of a custom page that names it. `inventory.toml` stays yours: name a collector there by its name, not by its position, because a position can change:

```console
$ sudo vakr setup --role primary --position east
$ sudo systemctl restart vakr.target
```

Then add the collector of the other position. Here it starts Off, so the new node polls no device until you [turn it on](inventory.md#which-collector-polls-a-device) for some:

```console
$ sudo vakr collector add west --start off
Added the collector west at west (ID 0190a5d3-11c4-7e02-9a7f-6b1d2c3e4f50).
It is Off for each device, until you turn it on.
120 devices changed.

Its replication token, which expires 2028-01-01 09:12:04 EST, is shown once:

    vkr_...

On the node of west, with vakr installed and not started yet:
  1. sudo vakr setup --role peer --position west --primary-url https://PRIMARY --collector-name west --collector-id 0190a5d3-11c4-7e02-9a7f-6b1d2c3e4f50
  ...
```

Keep that text until you have done its eight steps: the token is shown this one time.

| `--start` | What the new collector does |
|---|---|
| `on` (without the option) | It polls every device, and each one that you add later |
| `ping` | It only pings each device, until you turn it on |
| `off` | It leaves each device alone, until you turn it on |

The choice is the collector's own for each device, and your other collector's stays. `--position` gives a position that is not the name. `--lifetime 90d` shortens the life of the token, from 1 to 730 days, 365 by default. vakr has two positions, so it refuses a second collector beside its own until you [retire](#retiring-a-collector) the first one. It also refuses a node that comes under another name or ID, and stores nothing from it. The `replication` part of `vakr check health` then says why.

**What a new device gets.** A device that you add later gets the same start mode, also one from an import, from `inventory.toml` or from hirdir. Change that with `sudo vakr collector start west on`, or under **Collectors** on the Admin page. The devices of today keep what they have. vakr refuses Off while nobody would then poll a new device, or a device of `inventory.toml`. The message names what to write in the file.

**Until the new node runs,** `vakr collector list` says that the collector waits for its first report. No device is judged by it. You can set it for your devices now: on the page of a device, for ticked rows, or in the file. If vakr has no report of it after a day, the list and `vakr check health` say so, with the time at which it was added.

## Setting up the peer

1. **Install the package** as usual ([install](install.md)), with an empty inventory, and don't start vakr.
2. **Trust your own CA, if you have one,** on both nodes: `sudo vakr tls trust-ca FILE`.
3. **Do steps 1 to 4 that `vakr collector add` printed,** here with real addresses. PRIMARY and PEER are the addresses of the two web UIs:

   ```console
   $ sudo vakr setup --role peer --position west --primary-url https://vakr-east.example.net --collector-name west --collector-id ID
   $ sudo install -D -m 0640 -o root -g vakr /dev/stdin /etc/vakr/secrets/replication.token
   vkr_...
   ^D
   $ sudo vakr config edit credentials.toml
   $ sudo systemctl enable --now vakr.target vakr-collector vakr-api
   ```

   Before the last one, copy `/etc/vakr/policies.toml` and any `[interface_classification]` keywords from the primary.

Within a minute the peer has the devices of the primary. `vakr replication status` there says when it copied them.

### The way back

The primary must also get the observations of the peer. So the peer's web UI needs its own [reverse proxy and certificate](web-access.md), which the primary can reach on port 443. When `https://vakr-west.example.net` answers, do steps 5 to 8. On the peer:

```console
$ sudo vakr replication token create east
```

On the primary, put that token in its file, and name the peer:

```console
$ sudo install -D -m 0640 -o root -g vakr /dev/stdin /etc/vakr/secrets/replication.token
vkr_...
^D
$ sudo vakr setup --peer-url https://vakr-west.example.net
$ sudo systemctl restart vakr.target
$ sudo vakr collector list
```

Without `node.peer_url` the primary replicates nothing, and its views show only its own collector.

On a peer, `vakr setup` creates no admin account: accounts are copied from the primary, so the primary's users sign in on the peer with the same passwords. Within a minute of the collector starting, the peer holds the primary's inventory, and polls what it may.

**`vakr setup` refuses a node that has run under another ID,** and changes nothing. The message has the steps: stop vakr, move the identity file and `metadata.db` away, make a new database, and run the command again.

**Without `vakr collector add`** the older way works too: `sudo vakr replication token create west` on the primary, and on the peer `sudo vakr setup --role peer --position west --primary-url URL` with the token in its file. The new collector then registers itself when the primary first pulls from it, and is On for every device.

## What a peer refuses

A peer's metadata is replaced at every pull, so local changes are refused, naming the primary:

| Where | What is refused |
|---|---|
| API and web UI | Every change except sign-in, sign-out, kiosk display setup, kiosk tokens, and [checks](inventory.md#checking-a-device-now), which change no record: 409 `peer_read_only`, "this node is a peer; its primary is https://vakr-east.example.net: change metadata there (MPOS-003)". That covers sites, devices (one at a time or in bulk), collectors, interface annotations and tags, dashboards, identity-review decisions, and manual rediscovery. |
| CLI | `vakr user add`, `passwd`, `disable`, `enable`, `role`; `vakr inventory apply`; `vakr inventory import --apply` (the dry run works); `vakr device add`, `set`, `state`, `collector`, and `remove`; `vakr site add`, `set`, `rename`, `retire`, and `restore`; `vakr collector add`, `start`, `retire`, and `restore`; `vakr interface claim`, `annotate`, and `tag`; `vakr interface review map` and `new`; `vakr inventory rediscover` and `vakr device rediscover`. Each exits 1 with the same message. |
| Discovery | The peer's collector still walks its devices, but writes nothing to metadata: interface identity belongs to the primary, and the peer polls with the interfaces it copied. It keeps what it found only of a device that the primary does not read, for the primary to take ([below](#a-device-that-one-collector-reads)). |

Kiosk tokens and sessions are each node's own: create a kiosk token on the node the display points at.

## Observation replication

Every observation belongs to the collector that made it, so the two nodes never write the same row. Each node logs what its own spool ingests, in order, and serves it from `GET /api/v1/replication/observations` to the holder of its replication token. The other node pulls every 30 seconds, after the newest sequence number it already holds (Appendix E.13, ADR-024):

- **Pulled from:** a peer pulls from `node.primary_url`, a primary from `node.peer_url`.
- **Order and duplicates:** oldest first. A page is stored with its new cursor in one transaction, and observation UUIDs make every insert idempotent, so a replay or a crash in the middle stores nothing twice and skips nothing (MPOS-004).
- **Pace:** at most 50,000 observations a pass, 10,000 a page. While the local spool holds more than 10,000 unacknowledged records, a pass stores at most half of what local ingestion stored since the previous one, so a backfill never starves local ingestion (E.13).
- **Merging:** none. Latency, loss, jitter, and counters stay per collector; graphs show one series per position. Traffic graphs show this node's collector, and where that one does not read a device, the collector that does (MPOS-008, [E.87](../../tool-blueprint.md#e87-graphs-lists-and-sums-of-devices-that-one-collector-reads)).
- **Retention:** replicated observations are ordinary rows of the partner's collector: they are rolled up and expire like local ones.
- **Gaps:** if the partner's retention removed observations before this node could pull them, they are counted as gaps and reported in the `replication` check, never hidden (MPOS-005).

The log costs about 40 bytes per observation, about 3 GB per node over 30 days at the MVP workload, and expires with native retention. It is in telemetry schema 3 ([databases](database.md#going-back-before-telemetry-schema-3)).

A node rolled back onto schema 3 by a release that predates replication keeps polling, but it does not log what it ingests meanwhile, so the partner never receives those observations.

While you update the two nodes one by one, a node on the release before dropped packets (telemetry schema 6, [E.57](../../tool-blueprint.md#e57-dropped-packets)) goes on copying from the updated one. The samples that it copies in that time have no dropped packets in its copy, and read "not measured" there. The node that polled them has them.

## A device that one collector reads

On many networks only one node can reach a device. That is no fault, so you choose for each device and each collector: **On** (ping and SNMP), **Ping only**, or **Off** (nothing is sent). Without a choice a collector is On. The device's own state goes first: a Disabled device is polled by nobody.

Where the primary's collector is Ping only or Off and the peer's is On, the peer does the work that the primary does for every other device:

1. The peer hears of the choice with its next copy of the metadata, within 60 seconds. It discovers the device within a minute after that, and then once a day. It reads the hardware too.
2. It keeps what it found in `/var/lib/vakr/replication/walks/`, one file for each such device. It changes no metadata.
3. The primary takes it at its next observation pull, within 30 seconds, and stores the interfaces by its own rules. So an interface keeps its identity when you change the choice later.
4. The peer copies the interfaces back, and polls their traffic. The primary pulls the samples, as it does for every device.

**Discover now** does not wait for the next pull: the primary takes what the peer found at once. If you press it in the first minute after the choice, it can end with "the other node does not know yet that it discovers this device". You need do nothing: the discovery then comes by itself.

From the choice to the first traffic it takes about 3 to 6 minutes. After that, up and down of the ports follow the peer's polls.

Keep the clocks of both nodes right. The primary refuses a discovery whose time is more than 5 minutes ahead of its own clock, and logs `replication.walk_failed`. Correct the peer's clock, then discover the device again. Without that, its next daily discovery counts. If the peer's clock is behind, a discovery made just after the primary's own one is not taken. Correct the clock, then discover the device again.

The primary needs `node.peer_url` for this ([setting up the primary](#setting-up-the-primary)). Without it the device has no interfaces on either node.

Both nodes need a release that knows the choice. Update the primary first, then the peer. Until the peer is updated, it polls on by its old copy.

`sudo -u vakr vakr collector once DEVICE` on a node whose collector is Off for the device sends nothing and says so.

## During a partition

- Both nodes keep polling every device they can reach (MPOS-002).
- The peer keeps its last-known metadata and retries every 60 seconds. Changes made on the primary meanwhile arrive at the first successful pull after the partition heals.
- Each node's view of the other position goes stale: its evidence stops arriving and ages out (E.3), so a device the other position could not see reads Unknown from it, never Down.
- When the partition heals, each node backfills what the other collected, oldest first. A 30-minute partition at the MVP workload is about 57,000 observations a direction, one or two passes. A month-long one takes at least 14 hours.
- A failed pull is reported as node health (`replication` check, below), never as any device's state.

## Losing the primary

A partition needs nothing from you: the peer polls on with its last-known metadata, and replication catches up when the link returns. Promote the peer only when the primary is **gone**, for example its host or disk is lost, and the people who change inventory, accounts, or dashboards need to keep working. Promotion is manual on purpose, because from the peer a partition looks just like a dead primary. Neither node ever changes its own role (ADR-024 decisions 23 to 30, Appendix E.39).

1. **Make sure the primary is really out of service.** If its host may come back on its own, stop it there if you can (`sudo systemctl stop vakr.target`), or keep it cut off. Anything changed on it from now on is discarded later.
2. **Look at the peer:**

   ```console
   $ vakr node status
   role peer, position west
   primary https://vakr-east.example.net (east)
   newest metadata pull: 2026-10-27 05:58:12 EDT (42 min ago)
   ```

   Edits made on the primary after that pull are not on the peer.
3. **Promote the peer:**

   ```console
   $ sudo vakr node promote
   newest metadata pull: 2026-10-27 05:58:12 EDT (42 min ago); edits made on the old primary after it are not on this node
   old primary https://vakr-east.example.net: tcp: cannot connect to vakr-east.example.net:443: timed out
   Promote this node now? [y/N]: y
   promoted: node.role = primary in /etc/vakr/config.toml; backup /var/lib/vakr/config-backups/20261027T064012-0400
   restarted vakr-collector.service and vakr-api.service (if they were running)
   ```

   The command asks the old primary whether it is still up, with the replication token, over the usual HTTPS path. It refuses, and changes nothing, in these cases:

   | Refusal | Why | What to do |
   |---|---|---|
   | `the primary at ... still answers` | Promoting would make two primaries that each accept edits. | Demote it first (`sudo vakr node demote` there), cut it off, or pass `--force` if it answers but is beyond use, for example its database is lost. |
   | `it cannot be told whether the primary ... is up` | Its address answered TLS, the exchange broke, or the token file is missing. | Find out. Pass `--force` once you know it is down. |
   | `this node never copied the primary's metadata` | No pull ever succeeded, so the node would start with no inventory or accounts. | Pass `--force` only if you mean to rebuild the inventory here. |
   | `nothing changed: a service would not start with these files` (exit 78) | A file has a mistake that was saved while the services ran. The restart would stop them. The lines above it name the file and the problem. | Correct the file, check it with `sudo vakr config validate`, and promote again. In an emergency, `--no-start-check` goes on anyway. |

   Then it rewrites `[node]` for you, in whichever file sets it (`config.toml` or a `conf.d` drop-in). It sets `role = "primary"`, removes `primary_url`, and sets `peer_url` to the old primary, so observations keep replicating both ways. A timestamped backup goes to `/var/lib/vakr/config-backups/`, and the old values go to `/var/lib/vakr/replication/node-role.json`. The audit gets a `node.promote` record. Only `vakr-collector` and `vakr-api` restart; `--no-restart` leaves that to you, and `--yes` skips the question.
4. **Point people at the new primary.** Metadata edits are now accepted here. Accounts and their passwords are the ones replicated from the old primary. Sessions are node-local, so people who used the old primary sign in again here; kiosk displays pointed at the old primary need a kiosk token from this node.
5. **Turn this node on where only the old primary polled.** A device that is Off or Ping only for this node's collector stays so, and nobody reads it while the old primary is gone. If this node can reach it, turn it on: `sudo vakr device collector west on DEVICE`, with this node's own collector. The filter **Not On everywhere** of the Devices list finds these devices. For devices added later: `sudo vakr collector start west on`.
6. **Check:** `sudo vakr check health` and `vakr node status`. The `replication` check reports the observation lag towards the old primary, which grows while it is gone. That is expected.

## When the old primary comes back

When the old primary returns still configured as a primary, the two nodes would both accept edits. They detect this from each other's replication state at the next observation pull (30 s). Each one reports it:

- **`vakr check health`:** `replication` is CRITICAL: "two primaries: this node and west both have node.role = primary ...". It names the node that looks like the old primary, the one promoted earlier or never, and the command to run there. Performance data `replication_primaries=2`.
- **`vakr status`, the TUI header, and the web UI health panel:** `TWO PRIMARIES`.
- **`vakr node status`:** the same, as a `CRITICAL` line.

It is node health only: every device keeps the state its evidence gives it (MPOS-006). The CRITICAL lasts while the partner's newest `primary` answer is at most 5 minutes old. If you switch the old primary off instead of demoting it, its last answer goes stale: after 5 minutes the check says WARNING, "partner east was last seen as a primary at T, and no newer answer has been recorded since", with T in the master time zone, and the health line says "the partner was last seen as a primary". Demote it before it rejoins (on the old primary itself, the check says to demote this node when the other one answers again), or, if it is gone for good, run `sudo vakr setup --peer-url ''` on this node and restart vakr. The CRITICAL comes back if it answers as a primary again (Appendix E.39). The old primary sees the conflict only through its own observation pull, so it needs its `peer_url`, as every two-position setup has. The new primary always sees it.

With [hirdir as the inventory source](inventory.md#every-hour-by-itself), `vakr-inventory.timer` does nothing on the old primary until you demote it, and `vakr check health` says so there (`inventory_source`). If the new primary is gone for good and this node stays alone, run `sudo vakr setup --peer-url ''` here and restart vakr: the timer then works again. Until the old primary is demoted, the new one reports to hirdir only what it sees itself.

Make the old primary a peer of the new one:

```console
$ sudo vakr node demote
new primary https://vakr-west.example.net: answers as primary
Demote this node now? [y/N]: y
demoted: node.role = peer in /etc/vakr/config.toml; backup /var/lib/vakr/config-backups/20261027T080301-0400
the collector replaces this node's metadata with https://vakr-west.example.net's at its next successful pull, after a backup; `vakr node status` reports it
restarted vakr-collector.service and vakr-api.service (if they were running)
```

`--primary-url URL` names the new primary when `node.peer_url` is not set. The node needs a `node.position`. Like promote, demote first checks the files as the services would at their start, and changes nothing if a running service would refuse one. The command writes `/var/lib/vakr/replication/resync.json` before it changes the role; if it cannot, it changes nothing and exits 1. At its first successful pull, normally within a minute, the demoted node's collector:

1. writes a verified backup of `metadata.db` to `/var/lib/vakr/backups/`, once: if the pull fails and is retried, the same copy is reused;
2. replaces its replicated metadata with the new primary's, exactly. **The new primary wins:** anything changed on the old primary during the partition is removed or overwritten;
3. writes `/var/lib/vakr/replication/resync-report.json` before it commits, so nothing is discarded without it; the report lists the backup, every row it removed or overwrote (table, key, and name, never a value), and this node's own metadata edits from the audit since the new primary's last pull from it, minus one minute.

`vakr node status` summarizes the report, and `vakr node status --json` has all of it:

```console
$ vakr node status
role peer, position east
primary https://vakr-west.example.net (west)
newest metadata pull: 2026-10-27 08:04:10 EDT (20 s ago)
newest role change: demote at 2026-10-27 08:03:01 EDT by cli:alice (sudo)
resynced at 2026-10-27 08:03:15 EDT from https://vakr-west.example.net: 3 local rows discarded, 2 metadata edits here since 2026-10-27 05:58:12 EDT; backup /var/lib/vakr/backups/metadata-20261027T080315-0400.db
  discarded replaced device edge-sw1
  discarded removed device lab-r7
  edit 2026-10-27 07:20:05 EDT cli:bob (sudo) device.create: ...
```

To keep a discarded edit, make it again on the new primary. The rows are in the backup if you need the old values: `vakr db status --database FILE` checks it.

## Swapping the roles on purpose

To move the primary role without a partition, demote first, then promote:

1. On the primary (east): `sudo vakr node demote --primary-url https://vakr-west.example.net`. East's pulls are refused ("names another peer") until west is promoted. East keeps its metadata and keeps polling meanwhile.
2. On the peer (west): `sudo vakr node promote`. East now answers as a peer, so no `--force` is needed.
3. Within a minute east resyncs from west. The report should list nothing discarded, apart from edits made on east in the last minute before the swap.

## Watching replication

| Where | What it shows |
|---|---|
| `sudo vakr check health` | `replication`: the metadata pull on a peer, WARNING when the newest successful pull is 5 minutes old, CRITICAL at 30 minutes or when none has succeeded. On a node with a partner URL, also the observation pull: WARNING while nothing has arrived, when the newest partner observation is 5 minutes old, when gaps were found, or when the newest pull failed; CRITICAL at 30 minutes (Appendix E.13). The worse of the two decides. On a primary whose partner says it is a primary too: CRITICAL, two primaries (E.39). Performance data `replication_metadata_age_s`, `replication_observation_lag_s`, `replication_backlog`, `replication_gaps`, and `replication_primaries` with two primaries. |
| `vakr replication status [--json]` | Role, position, the partner, the newest metadata pull, and a line on observations: how far behind, the backlog, and any loss. `--json` has both records. |
| `vakr node status [--json]` | Role, position, the primary and its position, the newest metadata pull and its age, the partner's role as last seen, two primaries, the newest role change, a pending resync, and the newest resync report ([losing the primary](#losing-the-primary)). |
| Self-metrics | `vakr_replication_metadata_age_seconds`, `vakr_replication_metadata_pulls_total{result}`, `vakr_replication_observation_lag_seconds`, `vakr_replication_backlog`, `vakr_replication_gaps_total`, `vakr_replication_observations_total{result}`, and `vakr_replication_observation_pulls_total{result}` ([self-metrics](metrics.md)). |
| `vakr status`, the TUI header, the web UI health panel | A `replication` part of the health line: for example `replication east 42 s behind (backlog 0)`. |
| Web UI and TUI headers | The position and role of the node you are looking at. |
| Journal | `journalctl -u vakr-collector`: `replication.metadata_applied`, `replication.metadata_failed`, `replication.own_record_changed` (a site of the peer's own got another name or lost its code, or a region of its own was removed, because of the primary's records), `replication.observations`, `replication.observations_failed`, `replication.walk_taken` (the primary took the peer's discovery of a device), `replication.walk_failed`, `replication.walks_unavailable` (the folder of the discoveries or their list can't be read; `vakr-api` logs it too), `replication.lifecycle_unavailable`, and, after a demotion, `replication.resync_done` events. |

The lag is the age of the newest partner observation held here. It grows during a partition, and also when the partner itself stops polling: both are node health. A lag never changes a device's state (MPOS-006).

## Rotating and revoking the token

1. On the primary, `sudo vakr replication token create west-2026`.
2. On the peer, replace `/etc/vakr/secrets/replication.token` with the new token. It is read at every pull, so no restart is needed.
3. On the primary, `sudo vakr replication token revoke west` once `vakr replication status` on the peer shows a recent success.

`sudo vakr replication token list` shows labels, expiry, and last use, never the tokens. The ended token of a retired collector stands there with the name of the collector. You need do nothing with it. A revoked or expired token is refused at the peer's next pull.

With the token, the other node reads the metadata and the observations. It can also make this node [check a device](inventory.md#checking-a-device-now) that this node knows, and make a peer discover one: nothing else, and never another address.

## Taking the primary's records whole

Do this when the peer's copy stops at a record of the peer's own. A peer refuses edits, so you can't rename or delete that record there. A new name for the primary's record would let the copy go on, but the peer's own record would stay: an account left this way can still sign in on the peer.

1. If you need the peer's own record, note what it holds, and add it on the primary under another name.
2. On the peer, run these two commands. Nothing restarts between them, so the peer never works as a primary:

   ```console
   $ sudo vakr node promote --force --no-restart
   $ sudo vakr node demote
   ```

3. Within a minute the peer backs up its `metadata.db`, removes every record that the primary doesn't have, and copies the rest. `vakr node status` lists what it removed, and names the backup ([when the old primary comes back](#when-the-old-primary-comes-back)).

### Two collectors of one name

Each node's collector record stays when a peer takes the primary's records, so the steps above don't help here. The name is `scheduler.collector_name`, by default the host's short name, and a registered collector keeps it. Register the peer's collector again, under another name, in a new `metadata.db`:

1. On the peer, stop vakr: `sudo systemctl stop vakr.target`.
2. Set another `scheduler.collector_name` in `/etc/vakr/config.toml`.
3. Move `metadata.db`, `metadata.db-wal` and `metadata.db-shm` out of `/var/lib/vakr`, and keep them as a backup. Leave `collector/identity.json` in place: the history of this position belongs to its UUID.
4. Create the new database: `sudo -u vakr vakr db migrate`.
5. Start vakr: `sudo systemctl start vakr.target`. Within a minute the peer has the primary's metadata again.

This also removes the peer's own sessions and kiosk tokens: sign in again, and create the kiosk tokens again.

### Retiring a collector

Retire a collector that is gone for good: a position that ends, or a node that you built again under a new ID. Nothing is deleted. Its history stays under its position, and its graphs keep their line until the moment you retire it. From then on no state, list, ranking, check, choice or report has it, also not one of a time in the past, and its name is free (MPOS-012, [E.89](../../tool-blueprint.md#e89-retiring-a-collector-and-bringing-it-back)).

On the primary, as an admin:

1. Look at the collectors:

   ```console
   $ sudo vakr collector list
   NAME              POSITION  STATE                                 ON   PING ONLY  OFF  NEW DEVICES  ID
   east (this node)  east      polls                                 118  2          0    on           0190a5d2-7b31-7c11-8c5e-2f6f0c9d1a22
   west              west      silent since 2027-01-01 09:12:04 EST  97   0          23   off          0190a5d3-11c4-7e02-9a7f-6b1d2c3e4f50
   ```

2. If the node still runs, stop its collector there: `sudo systemctl disable --now vakr-collector`. Then wait 10 minutes.
3. Retire it: `sudo vakr collector retire west`. Or press **Retire** under **Collectors** on the Admin page.
4. Read what the command says is left to do. vakr revokes the replication token with the collector's name, so its node gets no metadata any more. A token with another label stays. If that node uses it, revoke it with `sudo vakr replication token revoke LABEL` after the node has stopped. A node whose token you revoke so never hears that it is retired, and polls on.
5. Remove vakr from the old node, or take that node out of your monitoring. Its collector was stopped before you retired it, so it never heard of that, and `vakr check health` there goes on warning that it does not run.
6. If no other node takes its place, run `sudo vakr setup --peer-url ''` here, and restart vakr: `sudo systemctl restart vakr.target`. Else `vakr check health` goes on reporting that the partner does not answer.

vakr refuses, and says what to do first, when:

- it is the collector of this node;
- it reported in the last 10 minutes;
- a device would be left that no collector polls. The message has the number, up to ten names, and the command that turns another collector on for them. For a device of `inventory.toml`, change `collectors_off` in the file.

**Look at the devices that only it polled.** vakr refuses to leave one in use without a collector. A retired device is not counted. When you take it up again, turn another collector on for it first: vakr refuses it otherwise, and says so. hirdir can bring such a device back by itself. The list of devices then shows it under **Attention** as "Unknown — Off at every collector".

**To bring it back,** run `sudo vakr collector restore west`, or press **Restore**. It has its old name, and the choices that were made for it count again. When another collector has that name now, or the second position, retire that one first. Its token was revoked, so make a new one for its node: `sudo vakr collector add west`. Its node may run meanwhile. It has its files, so do step 2 of the printed ones alone. Do steps 7 and 8 too if you removed `node.peer_url` here.

**If a retired collector still runs,** it polls nothing once it hears of it from the primary, within about a minute. It hears it by the token with its name, or by its next copy of the metadata with another one. Its log says so once, and `vakr check health` warns on its node. On the primary `vakr check health` warns while its reports come. Stop the service on that node, or restore the collector.

### Building a node again

The choices of [which collector polls a device](inventory.md#which-collector-polls-a-device) belong to the collector's own ID, in `/var/lib/vakr/collector/identity.json`. A node that you build again can have its old ID, and then it has its choices. The other node has its history, and shows it. The new node itself shows what it reads from now on.

**If the node is lost,** let the primary give it its ID again. Its collector must have been silent for 10 minutes:

1. On the primary: `sudo vakr collector add west`, with the name that `vakr collector list` shows. vakr changes no choice. It makes a new token, revokes the old one of that name, and prints the steps with the old ID. It names the other tokens in force: revoke the one that the lost node used.
2. Do the steps as for a [new peer](#setting-up-the-peer). If vakr has started on the new node already, `vakr setup` says first how to make room.
3. Look at a device with a choice: **Collectors** on its page shows it. `vakr replication status` on the node shows its newest copy of the metadata.

Never start the old node again: both would have one ID, and their observations would mix.

**If you have the old node,** you can also copy `/var/lib/vakr/collector/identity.json` from it before you build it again. Put the file in the same place before vakr starts there for the first time, with `sudo chown -R vakr:vakr /var/lib/vakr/collector`. Use the same `scheduler.collector_name` and `node.position` as before, and the old token.

**If you want a new start,** [retire the old collector](#retiring-a-collector), and add one of the same name. The graphs then have two lines for the position, one for each collector.

## Troubleshooting

| The `replication` check says | Why | What to do |
|---|---|---|
| `partner answered HTTP 403 collector_retired` | The primary retired this node's collector, and its token with it. | Nothing, if the node is gone for good: stop vakr on it. Else restore the collector, and [make a new token](#building-a-node-again). |
| `no replication token at ...`, or `... file is readable by others` | The token file is missing or unsafe. | Install it as above: one line, mode 0640, owner `root:vakr`. |
| `partner answered HTTP 401 unauthenticated` | The token is wrong, expired, or revoked, or was issued by another node. | Issue a new one on the primary. |
| `certificate verify failed` | This node does not trust the other one's certificate. | Trust its CA here: `sudo vakr tls trust-ca FILE`. |
| `the other node's collector ... is new here: vakr has two positions` | A node started under another name or ID than the one that was added. | Do the printed `vakr setup` step there. Or retire the collector that the message names. |
| `the primary runs metadata schema N and this peer M` | The releases differ. | Update the other node to the same release. |
| `node.primary_url names another peer` | The URL points at a peer. | Point it at the primary. |
| `does not match the primary's digest` (once) | Metadata changed on the primary during the pull. | Nothing: the next pull copies it whole. |
| Nothing, but the journal says `cannot take the discovery of device ... from the other node` | The peer discovered a device that the primary does not read, and the primary could not get or store it. The reason follows. | A busy or silent partner is asked again every 30 seconds. For another reason, look at the peer's journal: its next discovery of the device comes within a day, or at once with a new address. |
| `two primaries: ...` (CRITICAL) | A promoted peer and a returning old primary are both primaries. | `sudo vakr node demote` on the node the message names ([when the old primary comes back](#when-the-old-primary-comes-back)). |
| `partner ... was last seen as a primary at ...` (WARNING) | The old primary answered as a primary more than 5 minutes ago and has been silent since, for example it was switched off instead of demoted. | Demote it before it rejoins. If it is gone for good, run `sudo vakr setup --peer-url ''` here and restart vakr. |
| `this node's own device with name ... already exists` (or `local_user with username`, `tag`, `device_group`, `collection_policy`) | The peer holds a record that the primary doesn't have, and the primary has another one of that name. It can be left from a time when this node was not a peer. The copy stops, and the peer works on with its last copy. | [Take the primary's records whole](#taking-the-primarys-records-whole). |
| `this node's own collector with name ... already exists` | The two nodes use one collector name, or this node was built again and the primary still has its old collector. | Give the peer [another collector name](#two-collectors-of-one-name), or [retire the old collector](#retiring-a-collector). |
| `the partner's collector name ... is taken here` | The same, as the primary sees it. | As above. |
