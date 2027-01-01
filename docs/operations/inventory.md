# Inventory: devices, sites, annotations, and interface identity

vakr keeps the list of devices it polls in its metadata database. You can manage that list from a file under version control, `/etc/vakr/inventory.toml`, and apply it with a plan you review first. This page covers the file format, `vakr inventory validate|plan|apply|list`, how interface annotations in the file take effect (`vakr interface claim`), adding sites and devices and classifying interfaces by hand (the web UI, the API, `vakr device`, and `vakr interface annotate|tag`), CSV and TOML bulk import and export (`vakr inventory import|export`), taking the inventory from hirdir (`vakr inventory pull`), and what happens to interface identities when devices are rediscovered, including the cases vakr leaves for you to decide (`vakr interface review`).

The rules are in the blueprint, sections [11.1–11.4](../../tool-blueprint.md#11-configuration-model), [8.2](../../tool-blueprint.md#82-metadata-sites-interface-annotations-and-ownership), [8.10](../../tool-blueprint.md#810-persistent-interface-identity-requirements), and Appendices [E.26](../../tool-blueprint.md#e26-inventory-and-reconciliation) and [E.38](../../tool-blueprint.md#e38-inventory-import-and-export-m6).

## The file

`/etc/vakr/inventory.toml` (moved by `VAKR_ROOT`, or set `inventory.file` to another absolute path) has four kinds of table. Every key is optional except where noted. Edit it with `sudo vakr config edit inventory.toml`, which [saves no mistake that would stop a service](updates.md#editing-a-configuration-file), and which also finds the file that `inventory.file` names.

```toml
config_version = 5            # the format of this file; `vakr config upgrade` maintains it

# Regions group sites. One may be inside another, at most 16 deep.
[[regions]]
name = "Americas"             # required, unique in its parent; capitals don't count
code = "AM"                   # optional; may repeat
# uuid = "..."                # keep this region's identity if you rename it

[[regions]]
name = "US-South"
parent = "Americas"           # a region, declared anywhere in this file or stored already

# Sites are optional. A device may also name a site created in the UI.
[[sites]]
name = "dal1"                 # required, unique in its region
code = "DAL1"                 # optional. Unique; capitals don't count
region = "US-South"           # a region: its name, code, path or UUID
time_zone = "America/Chicago" # IANA name
description = "Dallas primary data center"
# uuid = "..."                # keep this site's identity if you rename it

[[devices]]
name = "edge1.example.net"    # required, unique; the display name
address = "192.0.2.10"        # required, unique: an IP address or a DNS name
site = "dal1"                 # a site: its name, code, path or UUID
credential = "network-v2c"    # a NAME in /etc/vakr/secrets/credentials.toml, never the community
tags = ["edge", "wan"]
groups = ["routers"]
comment = "Primary WAN router"
# admin_state = "enabled"     # enabled | maintenance | ping | disabled | retired
# interval = "60s"            # poll interval override, 30s to 1h
# discovery_interval = "24h"  # rediscovery override, 30s to 30d
# reachability = "icmp_gated" # icmp_gated | snmp_fallback | icmp_only | snmp_only
# address_family = "ipv4"     # for a DNS name that resolves to both families
# collectors_off = ["west"]   # with two collectors: these send it nothing
# collectors_ping_only = []   # and these only ping it; every other one is On
# collectors_on = []          # for a collector that starts Off or Ping only: On here
# uuid = "..."                # keep this device's identity if you rename it

[[devices]]
name = "sw1.example.net"
address = "192.0.2.20"
site = "dal1"
credential = "network-v2c"
interval = "120s"

# Annotations describe what an interface is for (META-007, META-011).
[[interface_annotations]]
device = "edge1.example.net"  # required: a [[devices]] entry in this file
ifname = "Gi0/0/0"            # required: ifName as the device reports it
interest = "high"             # high | primary | secondary | ignored; leave it out for "not marked"
wan_circuit = true
sticky = true                 # list it first in its group
carrier = "Example Carrier"
carrier_circuit_id = "CKT-0001"
enterprise_circuit_id = "ENT-0001" # your own ID; both ends of a circuit may have the same one
circuit_type = "internet"     # internet | mpls | point_to_point | dark_fiber | wavelength | voice | other
down_mbps = 100               # Mb/s into the interface, at most two decimals
up_mbps = 20                  # Mb/s out of it
# port_mbps = 1000            # the circuit's port speed: a blank rate takes it
# capacity_override_bps = 1000000000 # bit/s; used before every rate above
# display_rank = 10           # 0 to 1,000,000: lower first inside its tier
# tags = ["transit"]
# comment = "Handed off on port 3 of the carrier NID"
# public_dashboard_eligible = false
# uuid = "..."                # the interface's UUID: the annotation follows it even if renamed
```

Names and values are trimmed, so a stray trailing space does not create a different device or credential. IP addresses are compared in canonical form. The file may hold up to 1,000 regions, 1,000 sites, 5,000 devices, and 20,000 annotations, and at most 4 MiB.

### Naming a region or a site

A site names its region, a region its parent, and a device its site. Write any one of these:

- **the name**, such as `dal1`;
- **the code**, such as `DAL1`;
- **the path** from the top region down, such as `Americas > US-South > dal1`;
- **the UUID**.

If the text fits two records, vakr refuses it and lists both. Then write the path, or a code that fits only one. A site's name must match exactly; for a region's name and for every code, capitals don't count. `>` separates the names in a path, so a new name can't hold it.

**Moving and renaming.** vakr finds a region by its name in its parent, and a site by its name in its region. If you move one in the file, vakr keeps the same record, as long as the file and the records it manages have that name only once. To rename one, or when the name repeats, give its `uuid`: `vakr inventory export` writes it. Two sites may swap names or codes in one apply.

**A code or a name that another site has.** `vakr inventory validate` names the other site. If it is the same site under a new name, give the entry its `uuid`. If it left the file, put it back without the code.

Credentials stay in the protected credentials file ([credentials guide](credentials.md)). The inventory names them; vakr checks that each name exists without reading any secret.

### The file and new releases

`config_version` says which release's format the file uses. It is the same number as in `config.toml` and `policies.toml` ([CFGM-007](../../tool-blueprint.md#284-configuration-layering-and-upgrade-merge)). Write it in a new file: a file without it counts as version 1, the oldest format.

Version 3 made regions records. In an older file, each region text of a site becomes a `[[regions]]` table, and a site code that is also another site's code or name is removed. Before version 3, vakr filled in a blank code with the site's name in capitals. It no longer does: the next `vakr inventory apply` clears such a code, and `vakr inventory plan` shows it first. To keep one, write it in the file. State `config_version = 3` in a new file: without it, vakr reads `region = "EMEA"` as the old free text and declares that region, even if it was created in the web UI.

When a release changes the format, you do not edit the file yourself:

- **Every command still reads an older file.** `vakr inventory validate`, `plan`, `apply`, and `import` (TOML), and `vakr config validate`, convert it in memory and write nothing. A CSV file has no version and is not converted.
- **`vakr config upgrade` rewrites the file**, and `vakr self-update` and the package's install script run that command. It changes only the lines it must, so your comments, their places, and the order of the tables stay; a comment at the end of a line that it removes goes with the line. It shows the change as a diff, and first copies the old file to `/var/lib/vakr/config-backups/<time>/`. `--dry-run` only shows the diff. If `config.toml`, a drop-in, `inventory.toml`, or `policies.toml` cannot be upgraded, none of them is changed.
- **A file from a newer release is refused.** The message names its version and the newest one that this release reads.

Version 5 gives a blank rate the circuit's port speed. In an older file, one rate alone counted in both directions, so the upgrade copies it into the blank direction: an entry with only `down_mbps = 100` gets `up_mbps = 100` too. State `config_version = 5` in a new file: without it, vakr copies one rate in the same way.

Version 4 made three tiers of interfaces ([the three tiers](policies.md#the-three-tiers)). In an older file, `primary` was the High priority mark, so `interest = "primary"` of an annotation becomes `interest = "high"`. State `config_version = 4` in a new file: without it, vakr reads `interest = "primary"` as `high`. `interest = "secondary"` had no effect before; now it marks the interface Other, and a keyword in its description no longer counts.

Version 3 renamed three keys: a site's `timezone` is `time_zone`, and an annotation's `provider` and `circuit_id` are `carrier` and `carrier_circuit_id`. A file that states version 3 and still uses an old name is refused, and the message gives the new one.

If you keep the file in version control, commit the rewritten file. If a deployment tool puts the older file back, vakr still reads it.

**A file outside `/etc/vakr` is left as it is.** If `inventory.file` names one, the upgrade does not open it. It prints one note, and vakr reads the older file as before. The reason is the [rollback](updates.md#rollback) of an update: it restores `/etc/vakr` only, and the collector and `vakr-api` of an older release do not start on a newer inventory file. To rewrite the file, run `vakr config upgrade --include-outside` once you are sure that you will not go back to the older release. `vakr config validate` notes a file that is still at an older version.

**A link stays a link.** If `inventory.toml`, `policies.toml`, or `config.toml` is a link, the upgrade rewrites the file it names when that file is inside `/etc/vakr`, and leaves it as above when it is outside.

## Checking and applying the file

| Command | What it does | Changes anything? |
|---|---|---|
| `vakr inventory validate` | Checks the file, and its conflicts with what is already stored | No |
| `vakr inventory plan` | Shows exactly what `apply` would do | No |
| `vakr inventory apply` | Makes those changes in one transaction and records who did it | Yes |
| `vakr inventory list` | Lists stored devices, their state, and who manages them | No |

`validate`, `plan`, and `apply` accept `--config-dir DIR`, `--file FILE`, and `--json`. Exit status: **0** success, **1** the file has problems or conflicts with stored records, **2** usage error, **4** the metadata database is unavailable (`apply` and `list` need it; run `vakr db migrate` on a new install, and see `vakr db status` otherwise). `validate` and `plan` check against nothing when the database doesn't exist yet. When your account can't search its folder (`/var/lib/vakr`), they exit 4 too, name the folder, and say to run them with `sudo`. The import's dry run does the same.

A plan lists each change on one line, in a fixed order, so you can review it like a diff:

```text
$ sudo vakr inventory plan
inventory.toml: 1 create, 1 update, 1 disable, 3 unchanged
  create device core2.example.net: 192.0.2.30 at site dal1
  update device sw1.example.net: interval_s: 60 -> 120
  disable device old-sw.example.net: no longer in inventory.toml; polling stops, history is kept
waiting (1 annotation not applied yet):
  edge1.example.net Gi0/0/0: API-managed; run `vakr interface claim edge1.example.net Gi0/0/0` to let inventory.toml govern it (E.19)
```

Applying the same file twice changes nothing the second time.

### Problems are reported where they are

Every problem names the file and the place in it, and one run lists them all:

```text
inventory.toml: devices[1].address: 169.254.169.254 is denied by security.denied_target_addresses (169.254.169.254/32) (15.5)
inventory.toml: devices[2].name: device name already used by devices[0]
inventory.toml: devices[3].credential: no SNMP credential named 'netwrok-v2c' in the credentials file
inventory.toml: devices[4].name: device 0190c2… is api:api; remove the entry from the file, which can't take this record over (CONF-008)
```

`vakr config validate` also checks the inventory file when it exists (everything except regions, sites, and conflicts with stored records, which `vakr inventory validate` checks, because it reads the database). With `--config-dir DIR` it checks the inventory of `DIR`: `inventory.toml` there, or the file that `inventory.file` in `DIR` names. Each problem names the file, the line and the key, such as `/etc/vakr/inventory.toml:9: interface_annotations[0].down_mbps: ...` ([Appendix E.50](../../tool-blueprint.md#e50-the-traceability-record-smaller-fixes-and-test-races) decision 5). A name may not hold a character that can't be seen, such as U+200B or U+202E, because two names would then look the same, or a name would show in another order than the one stored ([Appendix E.41](../../tool-blueprint.md#e41-shared-names-regions-site-codes-and-circuit-rates-adr-037-part-1) decision 19). Nor may it hold a space other than the plain one, U+0020, such as the no-break space U+00A0. vakr keeps each name in Unicode's NFC form, so `Zürich` typed in either form is one name; a name already stored stays as it is ([Appendix E.49](../../tool-blueprint.md#e49-the-recognized-model-the-display-order-by-number-and-smaller-fixes) decisions 29 to 36). The collector and `vakr-api` run the same check when they start, so a mistake about a region or a site never stops them.

### Who owns a record

Every device and site the file creates is marked `file:inventory.toml`. The web UI, the API, `vakr device`, and `vakr inventory import` cannot change those records; edit the file instead. Records created in the UI, with `vakr device`, or by `vakr inventory import` (`api:import`, see [bulk import and export](#bulk-import-and-export)) stay UI-managed, and the file cannot take them over: an entry with the same name, UUID, or address as a UI-managed device is an error, never a silent overwrite (CONF-008). Remove the entry from the file. The record stays as it is, and you go on managing it where you added it. Retiring the record doesn't help, because a retired device, site or region keeps its name. Only a device's address becomes free when you retire it.

**Removing a device from the file disables it.** It stops being polled and keeps all of its history; nothing is deleted. Put it back and it is enabled again. `apply` refuses to run when the file does not exist, so a mistyped path cannot disable everything; to disable every file-managed device on purpose, apply an empty file.

**Renaming.** A device is matched by name. To rename one and keep its graphs, give it a `uuid` (shown by `vakr inventory list --json`) before you change the name.

### Target guardrails

Polling sends packets wherever the inventory says, so every IP address is checked when you validate ([15.5](../../tool-blueprint.md#155-network-target-guardrails)):

- multicast, unspecified (`0.0.0.0`, `::`), and broadcast addresses are always refused;
- loopback addresses (`127.0.0.0/8`, `::1`) are refused unless `security.allow_loopback_targets = true`, for a lab or a test. The lists below still apply;
- addresses in `security.denied_target_addresses` are refused. The default denies the cloud metadata services `169.254.169.254`, `fd00:ec2::254`, and `100.100.100.200`;
- if `security.allowed_target_cidrs` lists networks, every target must be in one of them. Empty, the default, allows any unicast address but loopback.

The collector checks again at each poll, with the same rules, the address it sends to. So a DNS name is checked once it resolves, because its address can change, and a narrower list counts at the next poll. A refused target gets no packet. Its device shows **Unknown**, never **Down**, and the message names the address and the setting ([E.51](../../tool-blueprint.md#e51-snmpv3-collection-and-acceptance)). `vakr snmp` and `vakr icmp probe`, which you run by hand, apply only the fixed rules.

## Taking the inventory from hirdir

[hirdir](https://github.com/robert-patrick-texas/hirdir) keeps a team's list of equipment, sites and circuits. vakr can take its regions, sites, devices and circuits from there, so that you enter each of them once ([E.43](../../tool-blueprint.md#e43-inventory-from-hirdir-adr-037-part-2), [ADR-037](../adr/ADR-037-inventory-from-hirdir.md)). This is off until you set it up. hirdir writes its inventory as one file, a *bundle*, and vakr reads it.

**Set it up.** In hirdir, tick vakr's box on each device that vakr should watch, and make a token for an account that has View-only. Put the token in `[secrets]` of [`credentials.toml`](credentials.md), and name it in `/etc/vakr/config.toml`:

```toml
[inventory.source]
kind = "hirdir"
bundle = "https://hirdir.example.net/api/v1/exports/netops?audience=vakr"
token = "hirdir"                    # its name in [secrets], never the token itself
default_credential = "network-v2c"  # what a new device gets; empty: vakr only pings it
address = "https://hirdir.example.net"  # hirdir's own address, for links to its records
```

Then run `sudo systemctl restart vakr-api`, because the web UI and the API read `kind` and `address` when `vakr-api` starts.

If hirdir uses a certificate of your own CA, trust that CA with `sudo vakr tls trust-ca FILE` ([how](updates.md#trusting-the-ca)). If vakr can't reach hirdir, `bundle` can be the absolute path of a file that you copy to the host. The `vakr` user must be able to read it, and the timer can't see a file under `/tmp` or `/var/tmp`. `vakr config validate` checks these settings, and [the configuration reference](configuration.md) lists them.

**If vakr holds devices already,** read [Joining a vakr that runs already](#joining-a-vakr-that-runs-already) before the first apply.

**Use it.** These commands run on the primary. A peer refuses them and names its primary.

| Command | What it does | Changes the inventory? |
|---|---|---|
| `vakr inventory pull` | Gets the bundle, checks it, and keeps it in `/var/lib/vakr/inventory/` | No |
| `vakr inventory plan` | Shows what the kept bundle would change, after the plan of `inventory.toml` | No |
| `vakr inventory apply` | Applies `inventory.toml`, then the bundle, each in a transaction of its own. It asks first when the bundle would stop many devices | Yes |
| `vakr inventory report` | [Tells hirdir](#telling-hirdir-what-vakr-sees) what vakr sees of its devices | No |
| `vakr inventory sync` | What the [timer](#every-hour-by-itself) runs: the pull, where you allow it the apply of the bundle, and the report | Only with `apply = "auto"` |

```text
$ sudo vakr inventory pull
hirdir 0.9.23, bundle of 2026-12-13 07:00:00 EST: 2 regions, 2 sites, 3 devices, 2 circuits
see what it would change: vakr inventory plan
$ sudo vakr inventory plan
hirdir (bundle of 2026-12-13 07:00:00 EST): 2 add, 1 waiting
  add site Example Alpha: code exa; region Americas > Central
  add device exa-wan-01: 192.0.2.10; at site Example Alpha
waiting (1 not applied yet):
  circuit EXC-000123: exa-wan-01 has no interface Gi0/0/1 yet
```

A problem in `inventory.toml` doesn't hold the bundle back, nor the other way round; the exit status is then 1. If `inventory.toml` has changes too, `apply` takes them first, and the plan says that hirdir's part may come out otherwise. With `--file` or `--config-dir`, `plan` and `apply` take that file alone. You need no `inventory.toml` at all, unless vakr holds records that came from it.

**From now on, hirdir adds the devices, sites and regions.** To add a device, tick vakr's box on it in hirdir. A site or a region comes with its first device. vakr refuses a new record from anywhere else: the web UI, the API, `vakr device add`, an import and `inventory.toml`.

You can still change what vakr has already. A record from hirdir keeps some fields that are yours, such as the credential, the tags and the comment. The web UI shows only those, and links to the record in hirdir for the rest.

**When many devices would stop,** `apply` asks first:

```text
$ sudo vakr inventory apply
vakr: hirdir: it would stop 3 of the 12 devices from hirdir that vakr polls: exa-rtr-01, exa-rtr-02, exa-sw-01
Apply it? [y/N]:
```

It asks when a plan would stop more than one device, and more than 10% of hirdir's devices that vakr polls (`auto_stop_percent`). Answer no and look in hirdir if you did not expect it. In a script there is nobody to ask, so such a plan is refused. `--yes` answers the question. It does not count for a bundle that came after your last `vakr inventory plan`: read the plan again first.

**What waits.** A record that can't be applied waits. The plan lists it with the reason, and the rest is applied. Pull and apply again when the reason is gone. A record that waits stays in vakr as it was. A device goes on being polled, unless hirdir itself stops it.

| The plan says | What to do |
|---|---|
| the device has no interface of that name yet | Nothing, if the device is new: the circuit lands at the first apply after its discovery. Otherwise correct the interface in hirdir |
| vakr may have it already | vakr has a record of its own with the same name, code or address. It stays as it is and is still polled. [Confirm the match](#joining-a-vakr-that-runs-already) |
| another device in hirdir has the same name or address too | Correct one of them in hirdir; both wait until then |
| vakr still polls a device that hirdir doesn't give it any more, and that one has the name or the address | Disable that one in vakr |
| vakr can't store a text, such as a carrier with a space at its end | Correct the text in hirdir |
| its site, its region or its device waits | Settle that one first |
| the address is outside the allowed networks | Change the address in hirdir, or the [target guardrails](#target-guardrails) |

### Every hour, by itself

`vakr-inventory.timer` runs `vakr inventory sync` every hour. It is off until you turn it on. On a pair, turn it on on both nodes: it does nothing on the peer, nor on an [old primary that came back](two-positions.md#when-the-old-primary-comes-back).

```bash
sudo systemctl enable --now vakr-inventory.timer
journalctl -u vakr-inventory.service      # what it did
```

By default it only pulls, so that `vakr inventory plan` always shows the newest bundle, and you apply it. To let it apply the bundle too, set this in `/etc/vakr/config.toml`:

```toml
[inventory.source]
apply = "auto"            # the default is "review"
auto_stop_percent = 10    # from 1 to 100
```

- **You apply the first plan.** The timer starts to apply only after somebody ran `vakr inventory apply` on that node. After a promotion, and after you left hirdir and came back, somebody does it once more.
- **It stops few devices.** A plan that would stop more than one device, and more than `auto_stop_percent` of them, waits for you as a whole.
- **It needs a list of networks.** vakr sends SNMP credentials to each address that hirdir names. So `vakr config validate` refuses `auto` until `security.allowed_target_cidrs` lists the networks that vakr may poll.
- **It never applies `inventory.toml`.** That stays with you.

When the timer applied nothing, `vakr check health` warns and says why. It also warns when the timer is off although `apply` is `auto` or a report is set up. Read `vakr inventory plan`, then run `vakr inventory apply`. If the timer brought a newer bundle since your last `plan`, `apply` says so.

### Telling hirdir what vakr sees

vakr can report to hirdir, so that a device's page there shows whether vakr reaches it, and when it last did. The report also confirms to hirdir that vakr watches the device. It is off until you set it up.

1. In hirdir, make a token for an account that has the Inventory role. The account that reads the bundle has only View-only, so use a second one.
2. Put the token in `[secrets]` of [`credentials.toml`](credentials.md), and name it in `/etc/vakr/config.toml`. The report goes to `address`:

```toml
[inventory.source]
address = "https://hirdir.example.net"
report_token = "hirdir-report"    # its name in [secrets], never the token itself
```

3. Look at the report, then send it:

```text
$ sudo vakr inventory report --dry-run
the report would have 3 devices; nothing was sent
  exa-rtr-01: online, seen 2026-12-14 07:00:12 EST
  exa-rtr-02: unreachable, seen 2026-12-14 07:00:09 EST
  exa-sw-01: no status
$ sudo vakr inventory report
reported 3 devices to hirdir: 1 online, 1 unreachable, 1 no status
```

4. Turn on [the timer](#every-hour-by-itself), which sends the report every hour.

| vakr sees | hirdir shows |
|---|---|
| The device answers. SNMP may fail, or the device may have restarted | online |
| Only some positions reach it, packets are lost or slow, or it answers SNMP but no ping | degraded |
| No position reaches it, and the readings are fresh | unreachable |
| No fresh reading, or the device is stopped or in maintenance | what it showed before, with its time |

**vakr's own state goes too:** Active, Maintenance, Ping, Disabled or Retired, as set in vakr, so hirdir can show it beside its own. vakr sends it only when hirdir's last bundle is format 1.1.0 or later, because an older hirdir refuses the whole file. Until then `--dry-run` ends with "vakr's own states are left out: hirdir takes them from format 1.1.0".

**The hardware that vakr saw goes too** (ADR-038). For a device, it sends the maker, the model (PID) and the serial number of the chassis, from ENTITY-MIB. The maker is the device's own word: a name that vakr works out from the maker's number is not sent. For a stack, it sends each member by its switch number, with its serial number, its model and its role (master, standby or member). hirdir shows them beside its record, and marks the record when they differ. A person then decides what to change.

- vakr sends only what it saw. A blank or a missing value is left out, never sent as a blank. A Cisco stack leaves the maker blank, so hirdir compares the model alone.
- A switch that is only provisioned in the stack is left out. hirdir then shows that member as not seen.
- Two switches that give the same number are both left out, because hirdir would refuse the list.
- A cluster sends no hardware yet: hirdir takes members on a stack alone.
- What a discovery saw counts while the device keeps the address and the hirdir key that it had when the discovery began. A rename, a change of state or a pull that changes other fields doesn't hide it.
- New hardware, or a new address, holds it back until the device's next discovery, which starts within a minute. Until then hirdir keeps what it had.
- A value that hirdir would refuse is left out: one that is too long, or holds a character that can't be printed or can't be seen.
- `--dry-run` shows it in short: `seen C9300-48P FOC0000A101`, or `seen 3 members`. `--json` shows each row whole.
- `--dry-run` then names each device where hirdir's model or vendor is not the one that vakr finds in the catalog, such as `core1: model differs: hirdir Catalyst 9300, vakr Catalyst 9300 (C9300-48P)`. These are the differences that the device page marks. `--json` gives them as `differences`. The report to hirdir doesn't carry them (E.49).

**Missing data is never reported as down.** When vakr has no fresh reading, it says only that it still watches the device. The same holds for the first two minutes after a change of the device in vakr, such as a new address or new hardware: what vakr saw before was the old one.

**Which devices are in it.** Every device that the last bundle gives vakr and that vakr has. A device whose box you cleared in hirdir is not in it.

**When hirdir does not take a device,** the others are still taken. The command names it with hirdir's reason, and `vakr check health` warns until it is put right. While hirdir refuses a device, it marks no other one as no longer reported.

| The reason | What to do |
|---|---|
| The record is retired in hirdir | Run `vakr inventory pull` and `apply`: vakr then retires it too |
| Another item is registered under this ID | The device was replaced in hirdir. Run `vakr inventory pull` and `apply` |
| hirdir has no such record | Run `vakr inventory pull`. If hirdir took no device at all, `address` names another hirdir than `bundle` |
| hirdir knows the device under another ID | Correct vakr's ID on the device's page in hirdir |

### Joining a vakr that runs already

A vakr that has run alone holds the same devices and sites as hirdir, and neither knows it. Until you confirm which is which, vakr changes nothing of its own and polls on.

1. In hirdir, tick vakr's box on each device that vakr watches. Then run `vakr inventory pull`.
2. Run `vakr inventory match`. It shows each record of hirdir's beside the one of vakr's that it may be, and what hirdir would change:

```text
$ sudo vakr inventory match
to confirm (3):
  site Example Alpha is vakr's 'Alpha'? The same code
      name: Alpha -> Example Alpha
      vakr inventory match 0193a8e2-…
  device exa-rtr-01 is vakr's 'edge1'? The same address
      name: edge1 -> exa-rtr-01
      vakr inventory match 0193a8e2-…
  device exa-rtr-02 is vakr's 'edge2'? The same name
      address: 192.0.2.2 -> 192.0.2.9
      vakr inventory match 0193a8e2-…
  if the two are not the same: vakr inventory match --new HID
`vakr inventory match --all` confirms 2 of 3: those where only the name differs, or where vakr has no value
```

3. Confirm them. A match changes nothing yet but the owner of the record.

| Command | What it does |
|---|---|
| `vakr inventory match --all` | Confirms every match where only the name differs, or where vakr has no value. It leaves out a device that would stop or start |
| `vakr inventory match HID` | Confirms one. Look twice where the address or the site differs: the match may be wrong |
| `vakr inventory match HID NAME` | Pairs two records that vakr did not propose. For a site or a region, `NAME` can be the code or the path |
| `vakr inventory match --new HID` | Says that vakr doesn't have this one. The next apply adds it |
| `vakr inventory match --undo HID` | Takes a match back. The record is vakr's own again, as it is now, and both can be matched again. After an apply, a circuit passes to hirdir again unless you change a value of it first |

4. Run `vakr inventory plan` and read what hirdir would change. Is a match wrong? Take it back with `--undo` now: after an apply, the name, address and site that hirdir gave stay until you change them. Then run `vakr inventory apply`.
5. Run `vakr inventory match` once more. A circuit that you typed in vakr, and that hirdir has with other values, is listed now. Confirm each one by its key, and hirdir's values replace yours at the next apply.

- **A matched device keeps** its graphs, credential, tags, groups, comment and intervals, and misses no poll. Its name, address, site and circuits come from hirdir from then on.
- **A device that you had retired** in vakr is compared too. If you confirm it, the next apply takes it up again.
- **vakr compares the name that a device reports, its `sysName`,** where discovery read one. Its first label is compared with hirdir's host name, and the whole name with hirdir's FQDN. Capitals don't count. The proposal says "The same sysName". Confirm it as you confirm a match on a name: look twice when the address differs.
- **A device with no match stays yours.** It is polled as before, and the plan lists it. Look through that list before the first apply: if hirdir has the device under another name, address and `sysName`, pair the two by hand, or vakr adds it a second time.
- **A device from `inventory.toml`** passes to hirdir too. Take its entry out of the file afterwards, with its `[[interface_annotations]]`, or vakr refuses the file. The command names each one. Where the devices that stay in the file name a site, write its code (`site = "DAL1"`): hirdir may give the site another name, and the file is refused once its name is gone.

### Leaving hirdir

Take `[inventory.source]` out of `config.toml`, on both nodes of a pair, then restart `vakr-api`, and run `vakr inventory adopt` on the primary. vakr manages the regions, sites, devices and circuits again, and an admin can change them. A device's host name, FQDN, operator and form stay as hirdir gave them last; vakr has no edit for those. Each device keeps the state it had, so nothing starts or stops. Until you run it, the fields that hirdir decided stay closed.

If you set hirdir up again later, no match is needed: the next plan shows each record that goes back to hirdir, and what you changed meanwhile that hirdir would set back. A record that hirdir ended in the meantime stays yours. A device that hirdir had stopped before you left stays stopped, and the plan says so: start it in vakr.

### Day to day

**What hirdir says of the hardware.** vakr keeps a copy of what hirdir has on record for each device: its maker, model, model name, catalog entry, kind, type, function and serial number. For a stack, it also keeps the number of members expected and each member on record. Nobody changes the copy in vakr. A policy rule or an object set may match on it, such as `type` or `form`. When hirdir changes it, the plan shows the change, as `hirdir's pid: C9300-24P -> C9300-48P`, and the apply takes it. After `vakr inventory adopt`, the copy stays as hirdir gave it last.

**hirdir's catalog.** A bundle of contract 1.2.0 holds hirdir's catalog of vendors and models. Each pull keeps it on the node, and the standby node copies it. A bundle without it leaves the copy as it was. vakr finds each device's model in it: by the PID that the device reports, then by another spelling of that PID, then by its `sysObjectID`. The device page, the API and `vakr device hardware` show that model, and mark it where hirdir names another model or another vendor. The device list shows it in its **Model** column and filters by it (`model=`), and policy rules and object sets match on it (`observed_catalog_entry_hid`). When a service can't read the catalog and has no copy yet, the Model column shows "—" with **catalog not read**, and the `model=` filter fails with 503: a fault of storage is never shown as a fact about a device. vakr sends nothing new to hirdir (E.47, E.49).

**A catalog over the limit.** A bundle may hold at most 20,000 models and 2,000 vendors. With more, the pull still takes the devices, keeps the last copy of the catalog, and says so: "Catalog over 20,000 models: kept the last copy." The journal gets one warning with the counts (E.49).

**What a device's end does.** Clear vakr's box in hirdir, and the next pull and apply disable the device. Retire or delete it there, and vakr retires it. Its history is kept in both cases. A site that hirdir closed is retired in vakr as soon as no other device is at it. When one device replaces another in hirdir, vakr goes on with the same record, so its graphs go on too. A device that the bundle doesn't mention is left alone and listed.

**A change is refused?** The message names hirdir, and the record's page there if `address` is set.

**When a pull fails,** the last good bundle and the inventory stay as they are, and polling goes on. The command says why, and so does `vakr check health`, until a pull works. vakr refuses a bundle that is cut off, damaged, written for another system, or older than the one applied last. It also refuses one that is more than 5 minutes in the future: then compare the clocks of hirdir and of the node. It follows no redirect, so that the token stays with one host.

**When a report fails,** hirdir keeps what it had, with its time, and the next report has everything again. `vakr inventory report` and `vakr check health` say why. After a failed pull, the report is still sent, for the devices of the last good bundle.

**On a pair,** each node has settings and a kept bundle of its own, but only the primary pulls and applies. The peer gets the result with the rest of the [metadata](two-positions.md). After a promotion, pull again on the new primary.

## Interface annotations and `vakr interface claim`

Interfaces come from discovery, so they exist only after a device has been polled for the first time, and they start out managed by the UI. An annotation in the file takes effect once you **claim** the interface for the file:

```text
$ sudo vakr interface claim edge1.example.net Gi0/0/0
claimed edge1.example.net Gi0/0/0 (0190c2…) for inventory.toml
  interest: none -> high
  is_wan_circuit: False -> True
  carrier: none -> Example Carrier
```

**You can write an interface's name in its short or its long form.** `Gi0/0/0`, `gi0/0/0` and `GigabitEthernet0/0/0` name the same interface. This holds in `inventory.toml`, in an import, and in the `vakr interface` commands. The Ethernet types, Port-channel, Loopback, Vlan, Tunnel and Null have two forms. Write every other name as the device reports it, Serial and Cellular among them. vakr keeps the name that the device reports. If a file lists one interface in two forms, vakr refuses the file and names both entries. A few rare Ethernet forms, such as `Et1/1` or `HundredGigabitEthernet1/0/49`, are not known yet either.

The claim moves the interface to `file:inventory.toml`, writes the annotation, and records an audit event naming you. From then on `vakr inventory apply` keeps it in line with the file. Until you claim it, `vakr inventory plan` lists the annotation under "waiting" with the command to run. Other reasons an annotation waits:

- **not discovered yet**: the device has not been polled since it was added;
- **two interfaces are named …**: vakr is not sure which interface is which (see below); resolve the review first.

If you remove an annotation from the file, the next apply resets that interface's annotation and hands it back to the UI.

## Adding devices by hand: the web UI, the API, and `vakr device`

You do not need the file to add a device. An admin can add, change, and retire devices on the **Devices** page of the web UI, through the API, or with `vakr device` ([27.4](../../tool-blueprint.md#274-scope), [E.37](../../tool-blueprint.md#e37-manual-inventory-entry-m6)). All three use the same fields as a `[[devices]]` table and the same checks as `vakr inventory apply`: the field bounds, the [target guardrails](#target-guardrails), the site, and the credential name (names only; vakr never shows a secret).

```text
$ sudo vakr device add edge9.example.net 192.0.2.9 --credential network-v2c --tags wan,edge --site dal1
edge9.example.net (0199…): enabled, API-managed, version 1
  address: 192.0.2.9
  …
changed: created
$ sudo vakr device set edge9.example.net --interval 120s --comment "Lab router"
$ sudo vakr device set edge9.example.net --interval ""      # an empty value clears a field
$ sudo vakr device show edge9.example.net --json
$ vakr device hardware edge9.example.net                    # what it reports of its hardware
$ vakr device hardware edge9.example.net --history          # its changes, newest first
$ sudo vakr device remove edge9.example.net                 # retire: polling stops, history stays
$ sudo vakr device set edge9.example.net --admin-state enabled   # and back
```

| Field | Option | Notes |
|---|---|---|
| `name` | `NAME` (add), `--name` (set) | Unique, retired devices included |
| `address` | `ADDRESS` (add), `--address` (set) | IP literal or DNS name; not one another device already polls |
| `site` | `--site` | A site in use: its name, code, path, or UUID ([naming a site](#naming-a-region-or-a-site), [sites by hand](#adding-and-changing-sites-by-hand)) |
| `credential` | `--credential` | A name in the credentials file; without one, SNMP fails unless `reachability = "icmp_only"` (a warning, not an error) |
| `tags`, `groups` | `--tags`, `--groups` | Comma-separated; missing ones are created. Policies select devices by these and by site |
| `admin_state` | `--admin-state` | `enabled`, `maintenance`, `ping`, or `disabled`; retiring is `remove` ([device states](#device-states)) |
| `interval`, `discovery_interval` | `--interval`, `--discovery-interval` | Per-device overrides, such as `120s` or `6h` (30 s to 1 h; 30 s to 30 d) |
| `reachability`, `address_family` | `--reachability`, `--address-family` | As in the file |
| `comment` | `--comment` | Up to 4,096 characters |

**Ownership.** A device added this way is API-managed (`api:api`): `vakr inventory apply` never changes it, and an entry in the file with its name or address is an error (CONF-008). A device the file manages cannot be changed this way; the answer names `inventory.toml` and each field you tried to change, and the web UI shows the form read-only with the same message. Change the file and apply it instead.

**Retiring is a soft delete** (META-009). The device stops being polled within seconds; its graphs, interfaces, and identity history stay, and it keeps its name. Set the admin state back to `enabled` to restore it.

**Collectors pick a change up by themselves.** Every change moves the metadata change counter, which each collector reads every 5 s, exactly as after an apply: a new device is discovered within a minute and then polled, and a retired or disabled one leaves the schedule (E.27).

**Every change is audited** with who made it (`cli:<login>`, the web user, or `local:<account>` on the socket) and what changed (`device.create`, `device.update`, `device.retire`). A change based on an out-of-date copy is refused (DB-003): the web form says someone else changed the device and offers to reload it.

**On a peer** (two positions), every change is refused, naming the primary; make it on the primary, and the peer copies it within a minute (MPOS-003).

### Adding many devices at once

On **Devices** → **Add a device**, choose **Several devices** ([E.45](../../tool-blueprint.md#e45-device-state-interfaces-bulk-add-and-the-health-page)). Type or paste the devices into the **Devices** box, one per line: a name, then a poll address. A tab, a comma or spaces may separate them, so a copy of two columns from a spreadsheet works, and so does a CSV file with a `name,address` header. The fields beside the box (site, SNMP credential, tags, groups, state, poll interval, reachability and comment) go to every device.

```text
core-1.example.net	192.0.2.1
edge-2.example.net, 2001:db8::2
"lab switch 3" 192.0.2.3
```

1. **Check** lists each line with "Ready" or its problem, and adds nothing. The checks are those of an [import](#bulk-import-and-export): a name already in use (retired devices too), a name or an address twice in the box, an address that is not an address or that the [target guardrails](#target-guardrails) refuse, a site or a credential that does not exist. A problem with a shared field shows once, beside that field.
2. **Add N devices** shows once a check finds no problem. It adds every device or none. If something changed since the check, such as a name that someone took, nothing is added and the table shows why.

At most 500 devices go in one list. The devices are API-managed (`api:import`), as after an import, and each gets its own audit event. The state you choose is vakr's own state for each device ([device states](#device-states)). With hirdir as the source, hirdir adds the devices, and the page says so. The API is `POST /api/v1/devices/batch` ([API](api.md#adding-many-devices-at-once)).

## Device states

Each device has one state. A person sets it, and a person changes it back: no state ends by itself (META-025, [E.44](../../tool-blueprint.md#e44-device-states-and-trouble-details)). The state is a running status: an operator or an admin sets it on any device, whatever its source, and it stays across restarts and reboots (META-026, [ADR-040](../adr/ADR-040-device-state-runtime.md), [E.45](../../tool-blueprint.md#e45-device-state-interfaces-bulk-add-and-the-health-page)).

| State | Stored as | What vakr polls | Shown as |
|---|---|---|---|
| Active | `enabled` | ICMP and SNMP, by its reachability strategy | its status |
| Maintenance | `maintenance` | the same; each poll is marked `MAINTENANCE` | "Maintenance (collection continues)", gray |
| Ping | `ping` | ICMP alone: no SNMP and no discovery | "Ping: " and its ICMP result, such as "Ping: OK" or "Ping: Down" |
| Disabled | `disabled` | nothing | "Disabled", gray |
| Retired | `retired` | nothing; its history stays | "Retired", hidden unless you ask for it |

- **Ping** polls a device as `icmp_only`, whatever its own strategy. Its SNMP data is missing on purpose: the SNMP column says "ICMP only: SNMP not polled", never zero and never down. vakr refuses a rediscovery.
- **Two layers.** vakr's own state is the one a person sets. The device's source gives a second one: `admin_state` in `inventory.toml`, or hirdir's state. Neither undoes the other: `vakr inventory apply` and a hirdir pull write only the source's layer.
- **What counts has two parts.** What is polled: the layer that stops more wins (all, then ICMP only, then nothing). And a Maintenance mark: it holds when either layer says Maintenance. So a Ping device that hirdir puts in Maintenance gets ICMP alone, its polls are marked `MAINTENANCE`, and it shows "Ping: Maintenance (collection continues)". Retired, in either layer, ends the device.
- **You can't make a device less strict than its source.** If `inventory.toml` says Disabled, Active in vakr changes nothing: change the file. The device's page shows both layers and which one counts, such as "Disabled (by hirdir)". vakr saves your state, and it counts again when the source lets go.
- **Ping in the file.** `inventory.toml` may say `admin_state = "ping"`. hirdir can give Ping too, from its release with contract 1.1.0.
- **No lost data.** The gaps report counts Maintenance, Ping (for SNMP) and Disabled as explained, never as a loss (MVP-ACC-10).

**Many devices at once.** Select them on **Devices** and use **Set state**, or run `vakr device state`:

```console
$ sudo vakr device state ping edge1.example.net edge2.example.net
ping: 2 changed, 0 had it already
$ sudo vakr device state enabled edge1.example.net edge2.example.net   # back to Active
```

`POST /api/v1/devices/state` does the same ([API](api.md)). One change covers up to 500 devices, and is all or nothing. Each device that changes gets its own audit event, with who made it. It works on every device, also one that `inventory.toml` or hirdir manages. On one device, use **Set state** on its page.

**Who may set it.** An operator or an admin ([users](users.md)). A viewer and a kiosk display only look. Only an admin retires a device or takes a retired one up again.

## Which collector polls a device

With [two collectors](two-positions.md), both poll every device at first. On many networks only one of them can reach a device, and that is no fault. So you can say for each device and each collector (MPOS-009, [ADR-042](../adr/ADR-042-which-collector-polls.md), [E.88](../../tool-blueprint.md#e88-the-choice-of-a-collector-where-a-person-sets-it)):

| Choice | In a command | What the collector sends |
|---|---|---|
| On | `on` | Ping and SNMP. This holds until you choose something else |
| Ping only | `ping` | Ping, and no SNMP |
| Off | `off` | Nothing |

The [state of the device](#device-states) goes first: a disabled device is polled by no collector. vakr refuses Off at every collector: use Disabled for that.

**Find the devices that need a choice.** On **Devices**, open **More filters** and tick **Reached by one collector only**. The list has each device that one collector reaches now while another one gets no answer. A device leaves the list when you turn the silent collector off. A device that answers the ping of both but SNMP of only one is not in this list. Filter by the state **Degraded** to find it: it says SNMP failing. Set that collector to Ping only. **Not On everywhere** lists the devices for which somebody made a choice.

**Set it** in one of these ways. Each one changes the collector that you name, and leaves the other one as it is:

- On the page of a device, open **Collectors**. Each collector has what it sees now, and its choice. Look that West answers before you turn East off.
- On **Devices**, tick up to 500 devices and use **Collector** in the panel.
- On the primary, run `vakr device collector`. A collector goes by its name or its position:

```console
$ sudo vakr device collector west off edge1.example.net edge2.example.net
west off: 2 changed, 0 had it already
$ sudo vakr device show edge1.example.net | grep collectors
  collectors_off: west
  collectors_ping_only: -
```

- With the API: `POST /api/v1/devices/collector` ([API](api.md)).
- In a CSV or TOML import, and in `inventory.toml`: `collectors_off` and `collectors_ping_only`, two lists of collectors, and `collectors_on` (below). Give the name of a collector, as `vakr collector list` shows it. Its position works too, but a position can change, and then the entry names nobody: the stored choice stays, and the apply says so.

**Who may set it:** an operator or an admin. Only an admin changes a retired device. **For a device of `inventory.toml` the file decides.** The page shows the choice and names the file, and every other way is refused. A file without the lists means On everywhere, or what the collector starts with. For a device of hirdir you choose in vakr.

**A collector can start with Ping only or Off** ([adding a collector](two-positions.md#setting-up-the-primary), MPOS-013). Each device that you add gets that, in every way that adds one. For a device of `inventory.toml` that holds at each apply: a collector that no list of the device names has its start mode. Name it in `collectors_on` to turn it on. `sudo vakr collector start west on` changes the start mode, and says how many devices of the file the next apply can change. An export writes `collectors_on` only where a collector starts otherwise, so an old export stays as it is.

**A file may name a collector that vakr doesn't know yet.** `vakr inventory apply` then applies the rest of the device and lists the choice as waiting. Until then the device keeps the choices that it has. Turn a collector off in the file only when the other one is known. Before that vakr refuses the file, because the device would be Off at every collector. A collector is known as soon as `vakr collector add` added it, before its node runs. Without that command it is known after its node's first copy of observations: apply the file again then. An import refuses such a name.

**A choice belongs to the collector, not to its role.** It stays right when you [swap the roles](two-positions.md#swapping-the-roles-on-purpose). After you build a node again, see [Building a node again](two-positions.md#building-a-node-again).

## Adding and changing sites by hand

An admin can add, change, retire, and restore sites on the **Sites** page of the web UI, through the API, or with `vakr site` on the node ([E.37](../../tool-blueprint.md#e37-manual-inventory-entry-m6), [E.50](../../tool-blueprint.md#e50-the-traceability-record-smaller-fixes-and-test-races)). The fields are those of a `[[sites]]` table, with the file's checks: `name` (unique in its region, retired sites included), `code` (optional; unique among all sites without regard to case), `region` (an existing region, by its name, code, path, or UUID), `time_zone` (an IANA name), and `description`.

- **Ownership.** A site added this way is API-managed. A site the file manages cannot be changed this way: change the file and apply it.
- **Retiring a site is a soft delete** (META-009). The site keeps its name, leaves the choice of a device's site and `vakr inventory export`, and no device may name it: a device edit, `vakr inventory apply`, and `vakr inventory import` refuse it. Restore it on its **Edit** page, with `"retired": false` in the API, or with `vakr site restore`.
- **An import restores no site.** A `[[sites]]` row of a TOML import that names a retired site, by its name or by its UUID, is refused and says how to restore it. Restore the site first, then import again. So an old export can't undo a retirement by itself.
- **A site that still holds devices cannot be retired.** Retired devices count, because they keep their site and can be restored. Move them first: select them on **Devices** (tick **Include retired**) and use **Move to site**, or `POST /api/v1/devices/move`.
- **A device the file manages moves only in the file.** This holds for a device you removed from `inventory.toml` too: apply disabled it, but it stays the file's and keeps its site. To free the site, put the device back in the file with another site, or with no `site`, and run `vakr inventory apply`. Remove it from the file again afterwards if you want it disabled.
- **Renaming and moving.** Devices are tied to a site's UUID, so a rename or another region keeps them. But `inventory.toml` names sites in text: when the text for this site changes and devices in the file name it, vakr saves the change with a warning, and you change the file before the next `vakr inventory apply`.
- **Two sites of one name** are allowed in different regions. vakr warns, because a policy rule by that name then matches both, and a device must name one by its path or code.

**From the command line.** `vakr site` works like `vakr device`: the same checks as the web UI, an audit event that names you (`cli:<login>`), exit status 0, 1 (refused or invalid), 2 (usage) or 4 (no database), and `--json` for the API's record. It writes the database as the service user, so run it with `sudo` on the node. A peer refuses every change and names the primary. `SITE` is a name, a code, a path such as `US > South > dal1`, or a UUID; give the path or the UUID when two sites share a name.

```console
$ sudo vakr site add dal1 --code DAL1 --region US-South --time-zone America/Chicago
$ sudo vakr site list --retired
$ sudo vakr site show dal1
$ sudo vakr site set dal1 --description "Second floor" --code ""
$ sudo vakr site rename dal1 dal2
$ sudo vakr site retire dal2
$ sudo vakr site restore dal2
```

`retire` says how many devices still hold the site. A site that `inventory.toml` or hirdir manages is refused, and the message names its source.

**Moving and retiring many devices.** On **Devices**, or with `POST /api/v1/devices/move` and `/devices/retire`, an admin moves up to 500 devices to one site (or to no site), or retires them, in one change that is all or nothing. Each device meets the checks its own edit would; a device the file manages refuses the whole change. Every changed device gets its own audit event.

## Classifying interfaces in vakr: annotations and tags

Interface descriptions are the first source of classification ([policies](policies.md)). For the interfaces whose descriptions carry no keyword, classify them in vakr itself (META-013). An admin can do this on the interface page and the **Interfaces** list in the web UI, through the API, or from the shell. An operator may set the order too (`vakr interface order`):

```text
$ sudo vakr interface annotate edge1.example.net Gi0/0/0 --high-priority --wan-circuit \
    --carrier "Example Carrier" --carrier-circuit-id CKT-0001 --down-mbps 100 --up-mbps 20
$ sudo vakr interface annotate edge1.example.net Gi0/0/0 --carrier ""     # clear it
$ sudo vakr interface tag edge1.example.net Gi0/0/4 Gi0/0/5 --add uplink --remove legacy
$ sudo vakr interface tier edge1.example.net Gi1/0/7 Gi1/0/8 --tier ignored
$ sudo vakr interface tier edge1.example.net Gi1/0/7 --unignore
tagged 2 interfaces, 0 already so
$ sudo vakr interface order edge1.example.net Gi0/0/1=10 Gi0/0/2=20 Gi0/0/3=
set 3 interfaces, 0 already so
```

The annotation fields are the file's: `interest` (below), `sticky`, `wan_circuit`, `not_wan_circuit` (off the WAN page, whatever a [keyword](policies.md#keywords-on-the-keywords-page) says; `--not-wan-circuit` on the command line), `carrier`, `carrier_circuit_id`, `enterprise_circuit_id`, `circuit_type`, `port_mbps`, `down_mbps`, `up_mbps`, `capacity_override_bps`, `comment`, and vakr `tags`. **vakr tags are kept apart from description tags**: a later description change never removes them, and removing a vakr tag never touches a description tag.

**The tier** is `interest`: `high`, `primary`, `secondary` or `ignored`, which the pages call High priority, Primary, Other and Ignored ([the three tiers](policies.md#the-three-tiers), [Ignored interfaces](policies.md#ignored-interfaces)).

- `--high-priority` is the same as `--interest high`. `--no-high-priority` moves a High priority interface to Primary and leaves any other as it is.
- `--interest ""` removes the mark. Then the description's keyword decides, and without one the interface is Other.
- `--interest ignored` stops all polling of the interface. vakr refuses it for an interface that carries a circuit: one marked a WAN circuit, or with a carrier, a circuit ID, a circuit type or a rate. The same holds in `inventory.toml`, in an import, in the API and in the web UI.
- `vakr interface tier DEVICE IFNAME... --tier TIER` sets one tier on several interfaces of one device, all or nothing, and `--unignore` takes Ignore away from them. Each interface that changes gets its own audit event.
- In `inventory.toml`, leave `interest` out for "not marked". `high_priority = true` means `interest = "high"`, and `false` alone means not marked.

**The order inside a tier** is `display_rank`, a number from 0 to 1,000,000: a lower number comes first. Sticky interfaces and WAN circuits still lead their tier, ordered among themselves by number. Set it in `inventory.toml` or a CSV, or, as an operator or an admin, on the device page ([**Arrange**](web-ui.md#arranging-a-list) moves the rows and stores the numbers), with `POST /api/v1/devices/{device_uuid}/interfaces/order`, or with `vakr interface order DEVICE IFNAME=N...` (`IFNAME=` clears it). An interface that `inventory.toml` governs takes its number from the file only. Every way in takes the same range ([E.49](../../tool-blueprint.md#e49-the-recognized-model-the-display-order-by-number-and-smaller-fixes)).

**Our order of a site's devices** is one order for everybody. A device has a number, lower first, and a mark that makes it a key device of its site. Key devices stand first, then the numbers, then the names. Operators and admins set both on the page of the site ([**Arrange**](web-ui.md#arranging-a-list)), or with `POST /api/v1/sites/{site_uuid}/devices/order` ([API](api.md#endpoints)), on any device, whoever manages its record. The order is not part of that record: `inventory.toml`, an export and hirdir don't have it, and it changes nothing that is collected. A device that moves to another site has no number and no mark there ([E.60](../../tool-blueprint.md#e60-latency-against-usual-sites-at-a-glance-and-our-order-of-devices)).

**A circuit's rates** are in Mb/s, as the interface sees them: traffic downloads into an interface and uploads out of it. vakr measures inbound traffic against `down_mbps` and outbound against `up_mbps`.

- **A blank rate takes the port speed.** A circuit runs at its port speed in both directions unless you set a rate. Example: `port_mbps = 1000` and `up_mbps = 40` measure inbound against 1000 Mb/s and outbound against 40. Setting `down_mbps = 1000` too gives the same.
- **One rate needs the port speed, or the other rate.** Without either, the blank direction has nothing to take, so vakr refuses the entry and names what to add.
- **Rates take 0.01 to 10,000,000 Mb/s with at most two decimals.** vakr refuses a third decimal and never rounds what you type. For an exact rate, such as a T1's 1,544,000 bit/s, use `capacity_override_bps`.
- **With no rate and no port speed,** the interface's own speed counts ([which capacity is used](../architecture/quality-states.md#utilization)).
- **To find a circuit,** search for either ID, or filter the API's lists by `enterprise_circuit_id`.

In older releases, one rate alone counted in both directions. The update copies it into the blank direction, in storage and in `inventory.toml`, so the numbers stay. A CSV file has no version: add `port_mbps` or the other rate to a row with one rate.

`contracted_bps`, in bit/s, was the only rate before. The update sets both rates from it, rounded to 0.01 Mb/s: 1544000 becomes 1.54. `vakr config upgrade` does the same in `inventory.toml`. A contracted rate above 10,000,000 Mb/s stops the upgrade of the file, because it can only be a typing error: correct it and run the command again.

An interface is **not yet classified** when it is not marked with a tier, sticky, or as a WAN circuit, and has no vakr tag and no description tag. One marked Other is classified. The interface list and each device page filter for these, so you can work through them, select several, and tag them at once (up to 500 per change, all or nothing). An interface `inventory.toml` governs (claimed, above) is refused, naming the file.

## Interface identity after rediscovery

Every interface has a permanent identity (a UUID), and its graphs and history belong to that identity, not to its `ifIndex`. A router reload can renumber every `ifIndex`; vakr follows the interface by name. When a device is rediscovered (every 24 hours by default), each interface the device reports is matched to a known identity:

| What vakr sees | What it does |
|---|---|
| Same `ifIndex`, same name | Same identity (**exact**). A changed description never splits an identity. |
| A name that exists once on the device moved to an `ifIndex` nothing else had | Same identity, new `ifIndex` (**confident renumber**); the old index is kept in its history. An interface that went missing and came back is reconnected the same way. |
| Nothing known shares its name, `ifIndex`, MAC, or addresses | A **new** identity |
| A known interface is gone (and the device's interface table was read completely) | That identity becomes inactive and keeps its history (**missing**). After ten days inactive it is **stale** and is checked only at rediscovery. |
| Anything less certain: a different name at the same `ifIndex`, two ports that traded numbers, a name reported twice | **Waits for you** (probable or ambiguous) |

vakr never guesses in the last case, because merging the wrong histories would put one circuit's traffic on another circuit's graph. Until you decide, the interface is still polled for status but **neither the old nor the new identity receives data**, and samples are marked as having no resolved identity. MAC addresses only count as evidence when they are unique on the device; IOS XE gives SVIs, subinterfaces, and port-channels the same MAC.

### Deciding: `vakr interface review`

```text
$ sudo vakr interface review list
review 0190c3…: edge1.example.net ifIndex 5 'Te0/0/5' [probable] since 2026-10-21 03:00Z
  candidate Gi0/0/5 (ifIndex 5, active) 0190c2…
```

- `vakr interface review map REVIEW INTERFACE` says the row **is** that interface: it keeps its UUID and history and takes the new name and `ifIndex`.
- `vakr interface review new REVIEW` says the row is a **different** interface: it gets a new identity, and the old one becomes inactive with its history kept.

Each decision is recorded in the interface's identity history with your login and in the audit log. The next rediscovery matches the interface exactly. If a device shows several cases at once (for example after a line-card swap), resolve them all: an identity that is a candidate in any open case receives no data.

The rules are deliberately cautious for the MVP. Their weights will be tuned from field captures of IOS XE devices (ADR-015), which should reduce how often you are asked.

## Rediscovering a device now

Rediscovery runs every 24 hours by default (`discovery_interval` per device). To walk a device at once, for example after a line card swap or a description change you want to see now, an operator or an admin asks for a manual rediscovery: **Discover now** on the device's page in the web UI, or among the device list's actions for the selected devices; `POST /api/v1/devices/{device_uuid}/rediscovery` or `POST /api/v1/devices/rediscovery` ([API](api.md)); or on the node:

```console
$ sudo vakr inventory rediscover core1 --wait
queued manual rediscovery of core1 (operation 0190a3c4-...)
core1: queued
core1: running
core1: succeeded: 48 interfaces, 1 new, 0 renumbered, 2 missing, 1 identity reviews opened in 2.4 s
```

`vakr device rediscover DEVICE...` does the same for 1 to 500 devices at once, by name or UUID, with `--wait`, `--timeout` and `--json` (`{"operations": [...]}`). It is all or none: when any device is unknown or would not be discovered, nothing is queued, and the command prints each refused device with its reason (exit 1). With `--wait` it follows every operation; it exits 0 when all succeeded, 1 when any failed, and 3 when any expired, was cancelled, or the timeout passed.

**Cancel a queued rediscovery.** Until a collector picks it up, an operator or an admin may take a rediscovery back: **Cancel** beside it on the device page, `POST /api/v1/operations/{uuid}/cancel`, or `sudo vakr device rediscover --cancel DEVICE...`. The operation ends `cancelled`, with who cancelled it, and the audit log records `device.rediscover.cancel`. A rediscovery that already runs is never stopped: the request is refused with its state (409, or exit 1). The command cancels each named device's own operation and names each device that had none queued (exit 1). After a cancel, the device may be asked for again at once.

```console
$ sudo vakr device rediscover edge1.example.net edge2.example.net
queued manual rediscovery of edge1.example.net (operation 0190a3c4-...)
queued manual rediscovery of edge2.example.net (operation 0190a3c5-...)
```

The request answers at once; `vakr-collector` picks it up within about 5 seconds when a discovery slot is free, and runs the same discovery as a scheduled rediscovery, with the same identity rules as above. The device's next scheduled rediscovery is then a whole interval later. A second request while one is queued or running follows the first instead of queueing another. A device that only the other collector reads is discovered there, and this node then takes what it found.

| Situation | What you see |
|---|---|
| The device is disabled, retired or in the Ping state, has no SNMP credential, is `icmp_only`, or is On at no collector | Refused with the reason (exit 1); nothing is queued |
| No collector has reported lately | The command says so; the request waits and expires after 1 hour in which no collector claimed any request: "no collector picked this up within 1 h; is vakr-collector running?" (`--wait` exits 3 at once). Many devices wait their turn: the collector walks `discovery_concurrency` (2) at once, and nothing expires while it claims requests (Appendix E.48) |
| The agent does not answer | `failed: the agent did not answer` (exit 1) |
| `--timeout` (default 300 s, at most 3600 s) passes | `--wait` exits 3; the operation goes on |
| The collector restarts during the walk | `failed: the collector restarted during the rediscovery` |

`vakr inventory operations [DEVICE]` lists recent requests, newest first (`--json`, `--limit`, 1 to 500). Finished operations are kept for 30 days. Every request is audited with who asked (Appendix E.32).

## Checking a device now

A check shows what each collector gets from a device now: one ping, and one SNMP read of the name, the description, the uptime and the maker's number. Use it before you let a collector poll a device, or move a device from Ping to SNMP. It works for every device but a retired one, also where nothing polls it. It changes nothing.

Operators and admins have **Check now** on the page of a device, and on the list of devices for the ticked rows (100 at most). With two collectors you can check from both or from one. On the node:

```console
$ sudo vakr device check edge1.example.net
queued check of edge1.example.net (operation 0190a3c4-...)
edge1.example.net: queued
edge1.example.net: succeeded:
  east: ping 0.90 ms; SNMP 12.0 ms: edge1, up 14 d 6 h, Cisco IOS Software, 1.3.6.1.4.1.9.1.2435
  west: no ping (no answer to 3 pings); no SNMP (no answer from 192.0.2.1:161 within 2 s on any of 2 attempts)
```

`--from west` asks one collector, by its name or its position. The command waits for the answers, about 5 to 15 s. It exits 0 when every collector that was asked got a ping and an SNMP answer, 1 when any part has no answer, and 3 when no collector took the check.

| What you see | What it means |
|---|---|
| `ping ... at ping 2` | The first ping had no answer. Routers often drop the first packet to a new neighbour |
| `no ping (not sent: ...)` | This collector could not or may not ping the address. It says nothing of the device |
| `no SNMP (... credential ...)` | The device has no credential, the collector's node does not have it, or the device refused it |
| `no answer of this collector: the other node ...` | The other node could not be asked, or its collector is stopped. It says nothing of the device. Look at [two positions](two-positions.md#troubleshooting) |
| `no answer of this collector: the other node does not know this device yet; ...` | You added the device a moment ago. The peer copies the inventory each minute: check again after that |
| `no answer of this collector: this node has no other node to ask` | vakr knows a second collector, but this node has no address for its node. Set `node.peer_url`, or check from this collector alone with `--from` |

You can ask on either node, also on a peer, and while the nodes can't reach each other. Each request is in the audit log as `device.check`, and the answers stay for 30 days in `vakr inventory operations` (Appendix E.85).

## Bulk import and export

`inventory.toml` is one way to manage the inventory; the web UI is the other. To load or change many records at once without moving them into the file, for example a device list from a spreadsheet, or interest classes and tags for every uplink, use an **import**. To get what is stored back out, with every UUID and owner, use an **export**. The rules are in Appendix [E.38](../../tool-blueprint.md#e38-inventory-import-and-export-m6) of the blueprint.

| Command | What it does | Changes anything? |
|---|---|---|
| `vakr inventory import FILE` | Shows what importing the file would do (dry run) | No |
| `vakr inventory import FILE --apply` | Makes those changes in one transaction and records who did it | Yes |
| `vakr inventory export` | Writes stored sites, devices, and annotations to standard output | No |

`FILE` is a device CSV, an interface-annotation CSV, or a TOML file in the same format as `inventory.toml`. The format comes from the file name (`.csv`, `.toml`) or `--format csv|toml`; what a CSV holds comes from its header (an `ifname` column means annotations, an `address` column devices) or `--kind devices|annotations`. `import` also takes `--config-dir`, `--dev`, and `--json`. The exit statuses are those of `vakr inventory plan` and `apply`.

### What an import may change

An import writes the same records the web UI writes. It never changes what `inventory.toml` manages, and it never moves a record from one owner to the other:

- a row that matches no stored record **creates** it, managed by `api:import`; the web UI can edit it afterwards like any record created there;
- a row that matches a record created in the UI or by an earlier import **updates** it;
- a row for a record that `inventory.toml` manages, or an interface you claimed for the file, is fine if it matches what is stored, and a **conflict** if it would change anything: change that record in `inventory.toml` instead;
- anything the file leaves out stays as it is. An import never disables, retires, or deletes a record;
- a row that names a retired region or site, by its name or by its `uuid`, is refused. The message says how to restore it: `vakr site restore` or the site's page for a site, the region's page in the web UI for a region. A record that hirdir retired is restored in hirdir. An import never restores a record, so an old export can't undo a retirement by itself.

Rows are matched like file entries: by `uuid` when the row has one, else by name. With a `uuid`, a row can rename a device and keep its graphs. An interface row may also give the interface's `uuid`, and then still finds the interface after it was renamed.

```text
$ sudo vakr inventory import devices.csv
note: an import writes API-managed records; new ones are api:import (E.38)
devices.csv: 2 create, 1 update, 97 unchanged
  create device core2.example.net: 192.0.2.30 at site dal1
  create device core3.example.net: 192.0.2.31 at site dal1
  update device sw7.example.net: credential: none -> network-v2c
devices.csv: dry run; nothing changed (apply with --apply)
$ sudo vakr inventory import devices.csv --apply
```

Problems are listed all at once, by row and column, and any one of them stops the whole import; nothing is written:

```text
devices.csv: row 4, column address: already polled as file:inventory.toml device 'edge1.example.net' (CONF-008)
devices.csv: row 9, column comment: device 0190c2… is file:inventory.toml; change it in inventory.toml, not by import (CONF-008)
devices.csv: row 12, column credential: no SNMP credential named 'netwrok-v2c' in the credentials file
devices.csv: invalid
```

Annotations for interfaces that are not discovered yet, or whose name two interfaces share, wait and are listed with the reason, as in `vakr inventory plan`. Import the file again after discovery. Importing the same file twice changes nothing the second time.

### CSV files

A device CSV:

```text
name,address,site,credential,tags,interval,comment
core2.example.net,192.0.2.30,dal1,network-v2c,core;dc,,Spine
core3.example.net,192.0.2.31,dal1,network-v2c,core;dc,2m,
```

An annotation CSV:

```text
device,ifname,interest,wan_circuit,carrier,carrier_circuit_id,down_mbps,up_mbps,tags
edge1.example.net,Gi0/0/1,primary,true,Example Carrier,CKT-0002,100,20,isp;transit
edge1.example.net,Gi0/0/2,high,false,,,,,
```

- Save the file as **CSV UTF-8**. The first row names the columns; the order and the case of the names do not matter, but an unknown or repeated column is refused. The old names `provider`, `circuit_id` and `contracted_bps` are refused too, and the message gives the new ones. `contracted_bps` was in bit/s; `down_mbps` and `up_mbps` are in Mb/s.
- The columns are the keys of `inventory.toml` (above), plus `uuid` and `managed_by`. `high_priority` may stand in for `interest`: `true` means `high`, and `false` means not marked.
- **Don't import a CSV with an `interest` column from a release without the three tiers** (its `inventory.toml` was version 3 or older). There `primary` meant High priority, and `secondary` stood for every interface that nobody marked. A CSV has no version, so vakr can't tell. Export again, or delete the `interest` column.
- **A column you leave out keeps what is stored.** A CSV with only `name` and `comment` changes comments and nothing else (name the kind: `--kind devices`).
- **Collectors.** `collectors_off`, `collectors_ping_only` and `collectors_on` name [collectors](#which-collector-polls-a-device). A row with one of these columns also takes its collectors out of the other lists. A collector that no list of the device names after that has its start mode, which is On unless somebody set another. An unknown collector is refused.
- **An empty cell clears the field**: no site or credential, no tags, the default interval, `false`, no mark. Every device needs an address, so `address` cannot be empty.
- Separate tags, groups and collectors with `;`. Write booleans as `true` or `false`, and rates as plain digits, such as `100` or `1.54`. A spreadsheet may show a large number such as a `capacity_override_bps` of 100 Gb/s in scientific notation (`1E+11`), which is refused: format the column as text.
- A cell that starts with `'` followed by `=`, `+`, `-`, or `@` is read without the `'`. Exports add it so a spreadsheet does not run such a cell as a formula.

### Exporting

```console
$ sudo vakr inventory export > inventory-export.toml
$ sudo vakr inventory export --format csv --kind devices > devices.csv
$ sudo vakr inventory export --format csv --kind annotations --unannotated > interfaces.csv
```

- `--owner file` lists only what `inventory.toml` manages. In TOML and without `--kind`, that output is a valid `inventory.toml`: `vakr inventory plan --file` on it shows no changes. Use it to rebuild a lost file or to start from what is stored. With `--kind devices` it lacks the annotations, and applying it as `inventory.toml` would hand every claimed interface back to the UI.
- `--owner api` lists only what the UI and imports manage, and `--owner all` (the default) everything. Only `all` lists what comes from hirdir, because `inventory.toml` can't hold it. Each record shows its owner: a `managed_by` column in CSV, a comment above each entry in TOML.
- Without `--unannotated`, the annotation export lists interfaces that have an annotation, a tag, or a comment. With it, it lists every interface, with its description in the `alias` column: fill in `interest` and `tags` in a spreadsheet and import the file to classify what the description keywords did not (META-013). The import does not read `alias`.
- A device export ends with five columns that the import does not read either: `observed_vendor`, the maker's one name ([Appendix E.76](../../tool-blueprint.md#e76-one-name-for-one-maker-and-the-software-version)); `observed_pid` and `observed_serial_number`, what the device reports of its hardware (ADR-038); then `observed_catalog_entry_hid` and `observed_model`, the model that vakr finds in hirdir's catalog (E.49). A cell is empty where there is none.
- Disabled and retired devices, and retired interfaces, are left out, except a device whose interfaces `inventory.toml` still governs.
- A TOML export states its `config_version`, so a later release can still import it.
- The same stored records always export to the same bytes, and importing an export unchanged plans as no changes. An export holds at most 5,000 devices and 20,000 interfaces, what one import file may hold.
- **An export is a file that vakr takes back.** vakr reads each export as `vakr config validate` would before it writes it. A stored name that vakr would refuse from a person, such as one with a character that can't be seen or a look-alike space (from hirdir, or stored before the rule), stops the export with exit status 1. The message names up to five records, each with its UUID, the field and the character's code. Rename each one first, with `vakr device set --name`, `vakr site rename` or the web UI, or in hirdir for a record that it manages. A name in another Unicode form (NFD) is written as it is stored; reading the file puts it in NFC, so the file names the same records, and an import or an apply renames it once to NFC.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `metadata database unavailable … does not exist` | New install: run `sudo vakr db migrate`. |
| `credential names not checked: …` | The credentials file is missing or unreadable for the user running the command; run it with `sudo`, or see the [credentials guide](credentials.md). |
| An annotation stays under "waiting" | Read the reason on that line; usually the device has not been discovered yet, or the interface needs `vakr interface claim`. |
| An interface has no graphs after a reload | Look for an open case with `vakr interface review list`. |
| An import says `... is file:inventory.toml; change it in inventory.toml, not by import` | The row would change a record the file manages. Edit `inventory.toml`, or drop the row (or the column) from the import. |
| An import says `cannot tell devices from annotations by the header` | Add `--kind devices` or `--kind annotations`; the header has neither `address` nor `ifname`. |
| The web UI or `vakr device set` says a device is "managed by inventory.toml" | The file owns it: change its `[[devices]]` entry and run `vakr inventory apply` (META-008). |
| `… is already polled by device …` when adding a device | Another device that is not retired has that address; change or retire that one, or use its record. |
| `… is already the name of device … (API-managed, retired)` | A retired device keeps its name; restore it (`--admin-state enabled`) or pick another name. |
