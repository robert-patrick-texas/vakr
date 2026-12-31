# SNMP polling and discovery

vakr reads devices over SNMPv2c or SNMPv3 (see [credentials](credentials.md#recommended-snmpv3-authpriv-with-sha-2-and-aes)). It does three things over SNMP:

- **Discovery** reads what a device says about itself: the system group, every interface (name, description, type, speed, MAC, state), and the interface IP addresses. It runs when a device is added and every 24 hours after that (`snmp.rediscovery_interval`).
- **Stage 1** runs on every poll, every 60 seconds by default. It reads `sysUpTime.0` and the admin and operational state of each known interface, by exact OID. It never walks whole tables.
- **Stage 2** reads traffic, packet, and error counters, but only for interfaces that are *admin up and oper up right now*. Interfaces that are down or shut are still inventoried and status-checked; there is just nothing to count.

Each device gets at most one SNMP request in flight at a time, because weak agents drop or time out parallel requests. A request carries at most 30 values and is halved automatically if the device answers `tooBig`. It also asks for no more than should fit in one packet of the path (see [Links with a small MTU](#links-with-a-small-mtu)).

## Credentials: by name only

Devices never hold a community. They name a credential in `/etc/vakr/secrets/credentials.toml`, for example `network-v2c`. See [credentials](credentials.md) for the file, its permissions, and rotation. vakr reads the community from that file when it opens each SNMP session and forgets it when the session closes. It never logs a community, never puts one in an error message, and never accepts one on the command line: `vakr snmp` refuses `--community` and `-c` without repeating the value. If you typed a real community there, it is in your shell history, so rotate it.

## Port, context, and source address

Each poll, discovery, and `vakr snmp` command builds its target by one rule (Appendix E.51 decisions 9 to 12):

- **Port:** the credential's `port`, else `snmp.port` (161). Put devices that listen on another port under a credential of their own.
- **SNMPv3 context:** the credential's `context`, else the default context.
- **Source address:** this collector's `snmp.source_ipv4` for an IPv4 device, and `snmp.source_ipv6` for an IPv6 device. Empty lets the kernel choose. A device named by a DNS name with no address family resolves in IPv4 when `snmp.source_ipv4` is set, else in IPv6 when only `snmp.source_ipv6` is. So once `snmp.source_ipv4` is set, give a device whose name has only IPv6 addresses `address_family = "ipv6"`.

Each position sets its own source addresses in its own `config.toml`, so the device's access list can permit both:

```toml
[snmp]
source_ipv4 = "192.0.2.10"
source_ipv6 = "2001:db8::10"
```

`vakr config validate` refuses a value that is not one unicast address of its family. An address that this host doesn't have now is only a note: the collector then reports each poll as collector trouble ("cannot send from ..."), never as the device being down.

## Preparing Cisco IOS XE devices

A minimal read-only configuration, limited to the vakr collectors:

```text
ip access-list standard VAKR-SNMP
 permit 192.0.2.10                          ! each vakr position
snmp-server community <community> RO VAKR-SNMP
snmp-server ifindex persist
snmp ifmib ifalias long
snmp-server location <site and rack>
snmp-server contact <team>
```

Things worth knowing on IOS XE:

- **`snmp ifmib ifalias long`** lets `ifAlias` carry the full interface description instead of the first 64 characters. vakr classifies interfaces from description keywords (ISP, WAN, UPLINK; see [policies](policies.md)), so a truncated description can lose its keyword.
- **`snmp-server ifindex persist`** keeps `ifIndex` numbers across reloads. vakr does not depend on it, because it tracks interfaces by its own identity, but it means fewer renumberings to reconcile.
- **Tunnel interfaces report 100 kb/s** (`ifSpeed` 100000, `ifHighSpeed` 0) unless `bandwidth` is configured. That is not a link's speed, so vakr shows a tunnel's traffic without a percentage (Appendix E.17 #15). To get one, set the circuit's rate or a capacity override on the interface.
- **10 Gb/s and faster ports report `ifSpeed` 4294967295**, the 32-bit maximum. vakr uses `ifHighSpeed` (in Mb/s) for those, and `ifSpeed` only below 20 Mb/s, where it is more precise.
- **Catalyst SVIs (`VlanN`) all report the chassis MAC.** A MAC address is evidence about an interface, not proof of which one it is.
- **`ifCounterDiscontinuityTime`** is missing on many interfaces and releases. vakr notices, stops asking for it, and checks again after `snmp.capability_reprobe_interval` (7 days). The same applies to interfaces without 64-bit (HC) counters, which then fall back to 32-bit counters.
- **Some ports have a status and no counters at all,** such as the `VLAN-*` and `StackSub-St*` ports of a Catalyst 9300. After two polls that found none, vakr stops asking for their counters, and checks again after the same 7 days. Their values stay "not reported". A restart of the collector, or a discovery that changes the device's ports, starts this again.
- **Addresses** come from `ipAddressTable` (IPv4 and IPv6). If a device lists no IPv4 addresses there, vakr falls back to the older IPv4-only `ipAddrTable`.
- **Control-plane policing** can rate-limit SNMP the way it rate-limits ICMP. vakr's one-request-at-a-time, 30-value limit keeps a poll of a 48-port switch to about 18 small requests.
- **An `snmp-server view`** that excludes IF-MIB or IP-MIB makes those tables look absent. `vakr snmp discover` shows each table's status, so you can see which one.

## Checking a device: `vakr snmp discover` and `vakr snmp poll`

Both commands talk to one device directly, using the same code the collector uses, and print what they find in plain language.

```console
$ sudo vakr snmp discover 192.0.2.1 --credential network-v2c
SNMP discovery of 192.0.2.1:161 with credential 'network-v2c' (SNMPv2c)
The agent answered: 18 requests, 18 answered, 0 timed out, 0 retries, 0.21 s waiting.

  sysName      rtr1.example.net
  sysDescr     Cisco IOS XE Software, Version 17.12.04
  sysObjectID  1.3.6.1.4.1.9.1.2734
  sysLocation  Lab site 2, rack 1
  sysContact   noc@example.net
  sysUpTime    0 d 02:48:00 (management-agent uptime; an agent restart resets it, so it does not prove chassis uptime)

  system          complete  6 values
  ifTable         complete  104 values
  ifXTable        complete  64 values
  ipAddressTable  complete  24 values
  ipAddrTable     skipped   not needed: ipAddressTable listed the IPv4 addresses

13 interfaces discovered, 10 admin up and oper up:
IFINDEX  NAME                  TYPE  ADMIN  OPER  SPEED   COUNTERS   DESCRIPTION        ADDRESSES
1        GigabitEthernet0/0/0  6     up     up    1 Gb/s  HC 64-bit  ISP ckt 4711       192.0.2.0/31, 2001:db8:0:1::1/64
...
```

`vakr snmp poll` runs discovery and then one Stage 1/Stage 2 poll, and shows the raw counters. Counters are cumulative, so with `--rate-after SECONDS` (1 to 300) it polls a second time and shows traffic rates, computed exactly as the collector computes them. A rate that cannot be computed says why, for example "the SNMP agent restarted between the samples". It never shows 0.

| Option | Meaning |
|---|---|
| `TARGET` | IP address or DNS name of the device |
| `--credential NAME` | Credential name in the credentials file (required) |
| `--port`, `--timeout`, `--retries` | Override the port (the credential's, else `snmp.port`), `snmp.timeout` (1 to 30 s), and `snmp.retries` (0 to 5) |
| `--family ipv4\|ipv6`, `--source ADDRESS` | Address family for a DNS name; local address to send from, in place of `snmp.source_ipv4` or `snmp.source_ipv6` |
| `--dev` | Development only: warn about unsafe credential-file permissions instead of refusing |

| Exit status | Meaning |
|---|---|
| 0 | The device answered everything that vakr asked for. A value that the device does not have is normal, and is shown as `?`: a Catalyst 9300, for example, has ports without counters. An address whose prefix the device does not give is shown with /32 or /128, and the line "Interfaces with missing fields" names the first five such interfaces |
| 1 | The device answered, but a table was cut short; or a poll lost an answer, or got no counter from any interface |
| 2 | Usage error or invalid target (for example a multicast address) |
| 4 | No usable SNMP answer from the device |
| 5 | A collector problem: the credential, DNS, or the collector's own socket |

## Reading the results

- **SNMP answering is not the same as reachable.** A device can answer ping and not SNMP: a wrong community, an ACL, a restricted view, or an overloaded agent. When SNMP gets no answer, vakr says so; it does not say the device is down. Reachability comes from ICMP.
- **`sysUpTime` is the management agent's uptime.** An SNMP agent restart resets it without the chassis rebooting. vakr reports a drop as an agent restart, never as a proven reboot. The counter also wraps to 0 every 497 days, and vakr recognizes that as continuous.
- **Missing is not zero.** A value the device did not return is shown as `?` and stored as missing. The quality flags say why: `MISSING_FIELDS` when the device said "no such object", and `PARTIAL_RESPONSE` when a request timed out or failed.
- **Collector problems are not device problems.** A missing credential, a DNS failure, or the collector's own socket failing makes the SNMP state *unknown* (`COLLECTOR_DEGRADED`), never *timeout*. One misconfigured collector therefore cannot paint every device red.
- **Effort is recorded.** Each SNMP observation keeps its requests, answers, timeouts, and retries. `RETRIED` means a request needed a second attempt. `REQUEST_SIZE_REDUCED` means that vakr made its requests smaller, because the device answered `tooBig` or an answer that may have been too large was lost.
- **Rates need a valid baseline.** After an agent restart, a counter discontinuity, a change between 32-bit and 64-bit counters, or a long gap, the first sample only starts a new baseline. The graph shows a gap, not a spike.
- **Drops are not errors.** `ifOutDiscards` counts packets that the device threw away, most often because a queue was full. A circuit at its limit has drops and no errors. A device without the counters is shown as "not supported".
- **On a Catalyst 9000 switch, a drop may be a byte.** Cisco says that these switches show output drops [in bytes and not in packets by default](https://www.cisco.com/c/en/us/support/docs/switches/catalyst-9600-series-switches/220491-understand-output-drops-on-high-speed-in.html). It doesn't say which of the two `ifOutDiscards` gives. Compare it with the switch's own output before you read the number as packets.

## Settings

All options live under `[snmp]`; see the [configuration reference](configuration.md#snmp) for the full table and limits. The defaults come from blueprint Appendix E.4, E.9, and E.23.

```toml
[snmp]
timeout = "2s"                        # per attempt, 1s to 30s
retries = 1                           # complete new attempts after a timeout, 0 to 5
max_varbinds = 30                     # per request; halves after tooBig, down to 5
max_repetitions = 25                  # most GETBULK rows per discovery request
mtu = 1400                            # largest IP packet on the way to a device
rediscovery_interval = "24h"
capability_reprobe_interval = "7d"    # retry counters a device said it lacks
```

### Links with a small MTU

An IPsec tunnel leaves less room in a packet, and many tunnels and firewalls drop the fragments of a larger one. An SNMP answer that is too large is then lost, and the device looks as if it did not answer. Typical signs are a device that polls well but whose discovery is incomplete, with port descriptions missing.

`snmp.mtu` is the largest IP packet, in bytes, that SNMP may need. vakr asks for fewer values at a time, so that each answer should fit. The default, 1400, suits most IPsec links.

- **Set it to the smallest MTU** between this collector and its devices. Each collector has its own setting.
- **To find the MTU of a path,** send a ping that must not be fragmented from the collector: `ping -M do -s 1372 <device>`. The packet is 28 bytes larger than the number, so 1372 tests 1400.
- **A change needs no restart:** run `vakr config edit`, or edit the file and reload vakr.
- **With SNMPv3,** vakr also tells the device its limit, and the device must keep to it.
- **With SNMPv2c,** the device decides, so vakr estimates. A port description of more than 64 characters can still be lost once. vakr then asks for 4 rows at a time.
- **A discovery that stays incomplete** has a line in the collector's log (`discovery.incomplete`) and a row on the Health page. `vakr snmp discover` shows which table was cut, and ends with status 1.

## What vakr reads (OID catalog)

These are the standard objects of blueprint 9.4, from SNMPv2-MIB (RFC 3418), IF-MIB (RFC 2863), and IP-MIB (RFC 4293). "Fixture" names the interfaces of the simulated fleet (`tests/simulators/snmp/ports.py`) that exercise each case.

| Object · OID · Type and units · Stage · Fallback and notes · Fixture |
|---|
| **`sysDescr.0`** · **OID:** 1.3.6.1.2.1.1.1.0 · **Type and units:** DisplayString · **Stage:** Discovery · **Fixture:** all devices<br>Multi-line on IOS XE; the first line is shown |
| **`sysObjectID.0`** · **OID:** 1.3.6.1.2.1.1.2.0 · **Type and units:** OID · **Stage:** Discovery · **Fixture:** routers, switches<br>Platform hint |
| **`sysUpTime.0`** · **OID:** 1.3.6.1.2.1.1.3.0 · **Type and units:** TimeTicks (0.01 s) · **Stage:** Discovery, Stage 1 · **Fixture:** all devices; agent restart<br>Agent uptime; wraps at 2^32 (497 days); continuity per E.5 |
| **`sysContact.0`, `sysName.0`, `sysLocation.0`** · **OID:** 1.3.6.1.2.1.1.4.0, .5.0, .6.0 · **Type and units:** DisplayString · **Stage:** Discovery · **Fixture:** all devices<br>Display only |
| **`ifDescr`** · **OID:** 1.3.6.1.2.1.2.2.1.2 · **Type and units:** DisplayString · **Stage:** Discovery · **Fixture:** all<br>Identity evidence |
| **`ifType`** · **OID:** 1.3.6.1.2.1.2.2.1.3 · **Type and units:** IANAifType · **Stage:** Discovery · **Fixture:** `Null0` (unknown), `Gi0/0/0.100`<br>Decides "physical": ports yes; loopback, SVI, tunnel, subinterface, LAG no; others unknown |
| **`ifMtu`** · **OID:** 1.3.6.1.2.1.2.2.1.4 · **Type and units:** Integer (octets) · **Stage:** Discovery · **Fixture:** `Tunnel10` (9976) |
| **`ifSpeed`** · **OID:** 1.3.6.1.2.1.2.2.1.5 · **Type and units:** Gauge32 (b/s) · **Stage:** Discovery · **Fixture:** `Te0/1/0`; tunnels at 100 kb/s<br>4294967295 means saturated; used below 20 Mb/s |
| **`ifPhysAddress`** · **OID:** 1.3.6.1.2.1.2.2.1.6 · **Type and units:** octets · **Stage:** Discovery · **Fixture:** switch `VlanN`<br>Empty on logical interfaces; SVIs share the chassis MAC |
| **`ifAdminStatus`, `ifOperStatus`** · **OID:** 1.3.6.1.2.1.2.2.1.7, .8 · **Type and units:** enum · **Stage:** Discovery, Stage 1 · **Fixture:** `Gi0/0/3` (down/down), `Te0/1/2` (notPresent)<br>Only up/up interfaces go to Stage 2; unknown is not up |
| **`ifLastChange`** · **OID:** 1.3.6.1.2.1.2.2.1.9 · **Type and units:** TimeTicks · **Stage:** Discovery · **Fixture:** all<br>State context |
| **`ifInOctets`, `ifOutOctets`** · **OID:** 1.3.6.1.2.1.2.2.1.10, .16 · **Type and units:** Counter32 (octets) · **Stage:** Stage 2 · **Fixture:** `Tunnel20`<br>Used only where HC counters are missing; wraps per E.4 |
| **`ifInUcastPkts`, `ifOutUcastPkts`** · **OID:** 1.3.6.1.2.1.2.2.1.11, .17 · **Type and units:** Counter32 · **Stage:** Stage 2 · **Fixture:** `Tunnel20`<br>32-bit packet component |
| **`ifInErrors`, `ifOutErrors`** · **OID:** 1.3.6.1.2.1.2.2.1.14, .20 · **Type and units:** Counter32 · **Stage:** Stage 2 · **Fixture:** router `Gi0/0/0` (rising)<br>32-bit only, even on HC interfaces |
| **`ifInDiscards`, `ifOutDiscards`** · **OID:** 1.3.6.1.2.1.2.2.1.13, .19 · **Type and units:** Counter32 · **Stage:** Stage 2 · **Fixture:** router `Gi0/0/0` (output drops rising)<br>Dropped packets, 32-bit only. Each counter that a device lacks is learned by itself and reads "not supported", never 0 (E.57) |
| **`ifName`** · **OID:** 1.3.6.1.2.1.31.1.1.1.1 · **Type and units:** DisplayString · **Stage:** Discovery · **Fixture:** all<br>Display and identity |
| **`ifIn/OutMulticastPkts`, `ifIn/OutBroadcastPkts`** · **OID:** 1.3.6.1.2.1.31.1.1.1.2 to .5 · **Type and units:** Counter32 · **Stage:** Stage 2 · **Fixture:** `Tunnel20`<br>32-bit packet components |
| **`ifHCInOctets`, `ifHCOutOctets`** · **OID:** 1.3.6.1.2.1.31.1.1.1.6, .10 · **Type and units:** Counter64 (octets) · **Stage:** Discovery probe, Stage 2 · **Fixture:** all but `Tunnel20`<br>Preferred; absence is learned and 32-bit is used |
| **`ifHCIn/Out{Ucast,Multicast,Broadcast}Pkts`** · **OID:** 1.3.6.1.2.1.31.1.1.1.7 to .9, .11 to .13 · **Type and units:** Counter64 · **Stage:** Stage 2 · **Fixture:** all HC interfaces<br>Summed into one total per direction and not stored separately (ADR-006); a missing component leaves the total missing |
| **`ifHighSpeed`** · **OID:** 1.3.6.1.2.1.31.1.1.1.15 · **Type and units:** Gauge32 (Mb/s) · **Stage:** Discovery · **Fixture:** `Te0/1/0` (10000)<br>Preferred speed source |
| **`ifAlias`** · **OID:** 1.3.6.1.2.1.31.1.1.1.18 · **Type and units:** DisplayString · **Stage:** Discovery · **Fixture:** router `Gi0/0/0` (ISP), `Gi0/0/1` (UPLINK)<br>Description keywords (META-012); see `ifalias long` above |
| **`ifCounterDiscontinuityTime`** · **OID:** 1.3.6.1.2.1.31.1.1.1.19 · **Type and units:** TimeTicks · **Stage:** Discovery probe, Stage 2 · **Fixture:** router `Gi0/0/1` only<br>A change invalidates that interface's rate baseline |
| **`ipAddressIfIndex`, `ipAddressType`, `ipAddressPrefix`** · **OID:** 1.3.6.1.2.1.4.34.1.3, .4, .5 · **Type and units:** Integer, enum, OID · **Stage:** Discovery · **Fixture:** router `Gi0/0/0` (one IPv4, two IPv6)<br>IPv4 and IPv6; prefix length from the pointer into `ipAddressPrefixTable` (1.3.6.1.2.1.4.32); broadcast rows ignored |
| **`ipAdEntIfIndex`, `ipAdEntNetMask`** · **OID:** 1.3.6.1.2.1.4.20.1.2, .3 · **Type and units:** Integer, IpAddress · **Stage:** Discovery · **Fixture:** `rtr-sim-009` (legacy variant)<br>IPv4 fallback when `ipAddressTable` has no IPv4 |

## Object sets

Each discovery on the primary also reads the device's object sets (ADR-038, Appendix E.46), in the same session:

- **`system`**: the system group that discovery reads already. A blank value is kept as the device gave it, and shown as missing.
- **`entity-physical`**: ENTITY-MIB's `entPhysicalTable` (RFC 6933), for every device. vakr walks the class column, keeps the chassis(3) and stack(11) rows, and reads the other columns of those rows by GET: name, description, model, serial number, maker, the maker's own code for the part (`entPhysicalVendorType`), hardware and software revisions.
- **`cisco-stackwise`**: CISCO-STACKWISE-MIB, for a Cisco device (`enterprise_number` 9) whose form, declared or seen, is `stack`. vakr walks the switch numbers, reads each switch's role, state and MAC address by GET, and walks the stack ports' states. Nothing else is read unless the switch table answers.

The files are in `/opt/vakr/share/defaults/objects/`, read-only. [The policy guide](policies.md#object-sets-what-vakr-reads-of-a-devices-hardware) shows how to leave a set out.

**Limits** (Appendix E.46): 32 objects in a set, 16 sets a device, 256 rows kept of each table object, 1,024 characters a value. A longer value is cut, and the read is marked partial. A walk stops at `snmp.max_walk_rows` (10,000 by default); that object then keeps the values it had, and the read is marked partial. A timeout does the same. If the walk that stops is of the class column or the switch numbers, which find the rows, vakr reads nothing more of the set. It keeps every value it had and marks the read failed. It does the same when the device doesn't answer a GET of those rows' other columns, so a switch never shows its new serial number beside its old model.

**Capability memory** (DISC-009): when a device does not answer a set at all, such as a router with no stack table or a device with no ENTITY-MIB, vakr does not ask again until `snmp.capability_reprobe_interval` (7 days by default) has passed.

## The simulator, for development

The repository includes a synthetic fleet shaped like the MVP reference workload: 80 IOS XE-like routers and 20 Catalyst-like switches, 1,600 up/up interfaces. It uses only documentation addresses (RFC 5737, RFC 3849) and `example.net` names. Communities are generated for every run and never stored in the repository.

- **Serve it** and try the commands against it:

  ```console
  $ uv run python -m tests.simulators.snmp.serve --routers 2 --switches 1
  snmpsim serves 3 devices on 127.0.0.1:41161. Try:
    VAKR_ROOT=/tmp/vakr-snmpsim-x uv run vakr snmp discover 127.0.0.1 --port 41161 --credential rtr-sim-001 --dev
  ```

- **Tests** run against two servers. Real [snmpsim](https://pypi.org/project/snmpsim/) checks vakr against an independent agent. An in-process fault agent (`tests/simulators/snmp/agent.py`) misbehaves on cue: tooBig, timeouts, error statuses, restarts, and changed counters. Both run with `uv run pytest tests/simulators/snmp`. ADR-034 explains the split.
- **Load check**: `make snmp-load` discovers and polls the full 100-device fleet. It needs about 30 s and must finish within one 60 s interval.
- **Field captures** become simulator data with [walk2rec](../../tools/snmpsim/README.md). The [field kit](field-data.md) collects `snmpbulkwalk` output from production devices, and `walk2rec` turns it into a `.snmprec` file that snmpsim serves.
