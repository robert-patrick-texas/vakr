# Updates, proxies, and enterprise TLS inspection

This guide is for operators who run vakr on monitoring hosts. It covers:

- updating vakr from signed GitHub releases, by hand or with the daily timer;
- reaching GitHub through an enterprise proxy;
- trusting an enterprise TLS-inspection CA;
- installing on hosts without GitHub access;
- rolling back.

The requirements behind this behavior are in the blueprint, sections [28.3 Self-update](../../tool-blueprint.md#283-self-update) and [28.3.1 Outbound HTTPS](../../tool-blueprint.md#2831-outbound-https-proxies-and-enterprise-tls-inspection).

## How an update works

`vakr self-update` runs as root and makes no change to the host until the release passes verification. It runs these steps in order:

1. **Lock.** It takes `/var/lib/vakr-update/self-update.lock`, so a second update (for example, the timer firing while you update by hand) fails immediately with "another update is already running".
2. **Discover.** It lists the 30 most recent releases of `update.repository` from the GitHub API and selects the newest release on `update.channel`, at or below `update.hold_version`.
3. **Check the installation and the files.** If the last installation isn't finished, the update stops and names the command that finishes it. For the services that run, the installed release makes [the check that the services make at their start](#when-a-configuration-file-is-refused), `vakr config validate`. If it fails, the update stops here with nothing changed, because any restart would stop collection.
4. **Download.** It saves `vakr_<version>_amd64.deb`, `SHA256SUMS`, and `SHA256SUMS.sig` into `/var/cache/vakr/updates/<version>/`. Each file gets 30 minutes as a whole.
5. **Verify.** It runs `ssh-keygen -Y verify` to check the signature on `SHA256SUMS` against the release signers in the installed package (`/opt/vakr/share/release-signers`, identity and namespace `vakr-release`). It then checks that the package's SHA-256 matches its line in `SHA256SUMS`. If either check fails, the update stops with nothing changed.
6. **Back up.** It writes `/var/lib/vakr-update/backups/pre-update-<time>.tar.gz` (mode 0600), with the time in the master time zone and its offset, such as `20261112T210000-0500`. The archive holds `/etc/vakr`, which includes `secrets/` and the trusted-CA directory, plus a consistent snapshot of the metadata database, `/var/lib/vakr/metadata.db`. The five newest archives are kept. The telemetry database, `telemetry.db`, is not copied: at the MVP workload it grows to about 40 GB, too large to copy before every update. A rollback therefore keeps the telemetry collected so far, and releases never make a change to it that the previous release cannot read.
7. **Prepare rollback.** It makes sure a verified package of the version that is running now is cached. If that package isn't cached, it downloads it by tag.
8. **Install.** It runs `apt-get install -y --reinstall --allow-downgrades <package>` with `DEBIAN_FRONTEND=noninteractive`, so apt resolves dependencies. `--reinstall` matters only when you install the version that is already installed, to repair it: without it apt would report "already the newest version" and change nothing. The package's install script applies the configuration and database migrations, then restarts the services that were running. A service that you stopped by hand stays stopped, also while `vakr.target` is active. A service that systemd gave up on (`failed`) is started again when `vakr.target` is active and wants it ([Appendix E.50](../../tool-blueprint.md#e50-the-traceability-record-smaller-fixes-and-test-races) decision 1). If vakr [refuses a configuration file](#when-a-configuration-file-is-refused), the script migrates and restarts nothing. It is the update's only restart, so collection pauses once. The installed version's self-update runs the update, and versions before this change also restarted from a post-install hook, so an update started on one of them restarts twice ([Appendix E.36](../../tool-blueprint.md#e36-resilience-system-tests-mvp-acc-06-mvp-acc-07-m6) decision 6).
9. **Post-install hooks.** These run through the **new** binary, `/opt/vakr/venv/bin/vakr`:
   1. `config validate`, the check of step 3, now by the new release.
   2. `config upgrade`, which migrates `config.toml`, its drop-ins, the [inventory file](inventory.md#the-file-and-new-releases), and `policies.toml`, or changes none of them. It leaves a file outside `/etc/vakr` as it is, because a rollback could not restore it; vakr still [reads the older file](inventory.md#the-file-and-new-releases). Exit status 3 means the command is not available yet; this is logged and skipped.
   3. `check health`. A CRITICAL result counts as a failure, except from a check of something that no release changes, the ICMP permission (`ping_group_range`) and the credentials file: that counts as a warning, because rolling the release back cannot fix it. Monitoring still sees it as CRITICAL.
10. **Check the services.** Each service that ran before the update must run again, as a new process: active for 5 seconds in a row. One that is still down after `update.health_settle_seconds` is a failure, but a slow start may take up to 180 seconds. A service that was stopped before the update is not checked.
11. **Record.** It writes the outcome to `/var/lib/vakr-update/update-state.json`. On success it prunes the package cache to the installed version plus the two most recent older versions.

If the install, a hook, or the service check fails, self-update rolls back automatically. See [Rollback](#rollback).

The command ends with a short summary, and for an update it includes an excerpt of the release notes:

```text
vakr self-update: updated: updated 7.3.0 -> 7.4.0
release notes (7.4.0):
  ## Changes
  - ...

3 new configuration options since 7.3.0 (packaged defaults apply):
  snmp (2): bulk_walks, max_walk_rows
  tui (1): refresh_interval
  descriptions: vakr config new-options --since 7.3.0 --describe
To add them to your files as commented examples: vakr config new-options --annotate
```

New options are listed by section, names only, because every one of them has a packaged default that applies without an edit. `vakr config new-options --since VERSION --describe` shows each option's type, reload behaviour, and description.

## Checking for updates

```console
$ sudo vakr self-update --check
egress https://api.github.com/: ok
  [ok  ] dns: api.github.com -> 140.82.114.5
  [ok  ] tcp: connected to api.github.com:443 in 27 ms
  [ok  ] tls: TLSv1.3 verified; issuer 'CN=...'
  [ok  ] http: HTTP 200 from api.github.com
vakr self-update: available: 7.4.0 is available (installed 7.3.0)
```

`--check` changes nothing. It first tests the path to the GitHub API step by step (DNS, TCP or proxy CONNECT, TLS, HTTP), then reports `available`, `up-to-date`, or `skipped` with the reason. It exits 0 when the check completed, whatever the answer, and exits 1 when GitHub cannot be reached or the API refuses the request.

`--check` doesn't need root.

## Updating by hand

| Command | Effect |
|---|---|
| `sudo vakr self-update` | Installs the newest release on the channel, if it is newer than the installed version. It asks for confirmation first. |
| `sudo vakr self-update --yes` | Same, without asking. Without a terminal and without `--yes`, nothing is installed. |
| `sudo vakr self-update --version 1.4.0` | Installs that release, even if it is older or the same (a downgrade or reinstall). It accepts `1.4.0-rc.1`, `1.4.0rc1`, `1.4.0~rc.1`, and `v1.4.0-rc.1`. |
| `sudo vakr self-update --version 1.4.0 --if-newer` | Installs that release only if it is newer than the installed version. |
| `sudo vakr self-update --channel stable` | Overrides `update.channel` for this run only. |

Automatic selection never downgrades. To go back a version, use `--version` or `--rollback`.

### Editing a configuration file

```console
$ sudo vakr config edit inventory.toml
/etc/vakr/inventory.toml:9: interface_annotations[0].down_mbps: must be from 0.01 to 10,000,000 Mb/s
not saved: no service would start with this inventory.toml: 1 problem(s)
Edit it again? No drops your changes. [Y/n]: y
saved /etc/vakr/inventory.toml; the old file is in /var/lib/vakr/config-backups/20261215T091500-0600
configuration valid: 2 operator file(s), config_version 5
next: run `sudo vakr inventory plan`, then `sudo vakr inventory apply`
```

**Use this command in place of a text editor for the files in `/etc/vakr`.** It opens a copy in your editor. When you close the editor, it makes the check that the services make at their start, and saves only a file that passes. So a mistake can't wait in a file until the next reboot.

- **Files:** `config.toml`, a drop-in (`conf.d/NAME.toml`), `inventory.toml`, `policies.toml`, and `credentials.toml`. A file that doesn't exist yet is made, with mode `0640` and owner `root:vakr`.
- **A refusal changes nothing.** Answer `y` to go on with your text, or `n` to drop it. There is no way to save a refused file here.
- **A mistake in another file doesn't stop you.** vakr saves your file and then names the other mistake. Correct it before you restart vakr. While that file is wrong, vakr can't be certain of every rule between the files. It lists such problems under `may be wrong too`.
- **Two files that disagree:** vakr refuses a change that makes them disagree, such as a list of networks that leaves out a device of the inventory. Change either file so that they agree.
- **It restarts nothing.** The last line gives the next step. If a service is down, for example because it refused the old file, that step starts it.
- **If somebody else saved the file meanwhile,** their version stays. vakr prints your changes, so that you can make them again. It doesn't print those of `credentials.toml`.
- **The editor** is the one in `SUDO_EDITOR`, `VISUAL`, or `EDITOR`, or else Ubuntu's `editor`. `sudo` usually drops these variables. To choose one, run `sudo env EDITOR=nano vakr config edit FILE`, or set it for the whole host with `sudo update-alternatives --config editor`.

| Exit status | Meaning |
|---|---|
| 0 | Both services would take the files as they are now, also if you haven't enabled them yet. |
| 78 | One of them would not, or your change was refused. |
| 1 | The editor, the save, or the check after it failed. The message says which. |
| 2 | vakr has no such file. |

### When a configuration file is refused

The services read their files only when they start. So a running service doesn't notice a mistake that somebody saved later, and a new release may refuse a value that the old one took. **The next restart would then stop collection.** So the package, self-update, `vakr db migrate`, and `vakr node promote` and `demote` restart nothing and migrate nothing before this check has passed:

```console
$ sudo vakr config validate
```

It checks what the services read in `/etc/vakr` at their start: the options, the inventory, the credentials file, and `policies.toml`. [`vakr config edit`](#editing-a-configuration-file) runs it for you. After a change with another editor or a deployment tool, run it before you restart anything. It exits 0, or 78 when a service that runs or is enabled would refuse to start. `vakr check health` makes the same check each time and [warns of a mistake](install.md#monitoring-vakr-with-checkmk-or-nagios) (`next_start`), so your monitoring finds one that nobody looked for.

It refuses an inventory under `/home`, `/root`, or `/run/user`, and a link to one, because the services' units hide these folders (`ProtectHome=yes`). With `ProtectHome=no` in a drop-in it is only a note.

**What the files alone can't decide is only a note:** an inventory under `/tmp` or `/var/tmp`, which the services don't see but start without. A drop-in for the unit, or the host, may make it right.

**Whether the API can serve** is checked when systemd says that `vakr-api` runs or is enabled (blueprint E.49). The address must be one of this host's. The port must be free, or held by the running `vakr-api`: vakr reads the owner of a listening socket from the kernel's table, and never binds over it. A port below the host's first unprivileged port (1024 unless `net.ipv4.ip_unprivileged_port_start` says otherwise) needs `CAP_NET_BIND_SERVICE` in a drop-in for the unit. The socket folder must exist, and the `vakr` account must be able to make the socket in it, as its owner and mode say, whoever runs the check; `/run/vakr` is made by systemd-tmpfiles. The unit must let the service write it: the packaged unit sets `ProtectSystem=strict` with `ReadWritePaths=/var/lib/vakr /run/vakr`, so a socket folder elsewhere needs a drop-in that adds it, and the message names that drop-in ([Appendix E.50](../../tool-blueprint.md#e50-the-traceability-record-smaller-fixes-and-test-races) decision 6). A problem here exits with 78 ("the API could not serve"), and `vakr check health` warns (`next_start`). Without an answer from systemd, or for a `vakr-api` that neither runs nor is enabled, these stay notes. It doesn't check the databases or the ICMP permission: `vakr check health` does.

What happens next depends on how you update:

- **With `vakr self-update`,** by hand or by the timer, the installed release makes the check first, for the services that run. If it fails, nothing is downloaded or changed. If only the new release refuses a file, the update fails and the previous release comes back by itself. In both cases, correct the file and update again.
- **With `apt`,** the new release's files stay installed. `apt` reports success, and the package says what to do:

```text
vakr: NOT FINISHED: vakr refuses a configuration file:
  /etc/vakr/inventory.toml:9: interface_annotations[0].down_mbps: must be from 0.01 to 10,000,000 Mb/s; its old name is contracted_bps
  config upgrade refused, operator files unchanged: 1 problem(s)
vakr: No database was migrated and no service was restarted.
vakr: Still running as before the installation: vakr-collector.service vakr-api.service.
vakr: DO NOT RESTART vakr or reboot now: COLLECTION WOULD STOP.
vakr: Correct the cause, then run:
  sudo dpkg-reconfigure vakr
```

**Collection goes on, but only until the next restart.** The running processes are still the previous release, and can't start again. So:

1. Correct the file at once. Until then, don't restart vakr and don't reboot.
2. Run `sudo dpkg-reconfigure vakr`. It runs the package's script again, which upgrades the configuration and the databases, and restarts the services.

Until that is done:

- `vakr check health` is WARNING: `the installation is not finished`, with the command that finishes it.
- `vakr self-update` doesn't start, and `vakr db migrate` refuses to run, because the previous release still needs the old database.
- needrestart, which restarts services after each `apt` run, leaves vakr alone. It lists vakr's services under "Service restarts being deferred": don't run those commands. The package writes `/etc/needrestart/conf.d/vakr-unfinished.conf` for this, and removes it when the installation is finished.

**If a migration failed,** the message names `vakr db migrate`, and `apt` fails too. Correct the cause, such as a full disk, then run the command in the message, `sudo dpkg --configure vakr`.

**To go back instead,** install the previous release's package. This works as long as no database has been migrated:

```console
$ sudo apt install --allow-downgrades ./vakr_<old version>_amd64.deb
```

If a migration failed, the configuration files are already in the new format, which the previous release refuses. So first put the old ones back, from the newest folder in `/var/lib/vakr/config-backups/`:

```console
$ sudo cp -a /var/lib/vakr/config-backups/<newest>/. /etc/vakr/
```

### An update without the service check

The installed release runs the update. So the first update to a release that checks the services (step 10) runs without that step, and its output has no `update.services.ok` line. Step 9 still runs the new release's `check health`, which is CRITICAL when systemd gave up on a service. So the older self-update takes the update back then. Three cases are left:

- **It says `updated` when the package refused a file that only the new check finds,** such as an inventory that the services can't read. The services go on until the next restart, and `vakr check health` is WARNING: `the installation is not finished`.
- **It doesn't notice a service that starts and dies again and again.** systemd is still trying, so the check is no alarm yet.
- **It can't tell a service that had already failed before the update.** If that service fails again, the update is taken back. Put the service right first, or disable it.

**Before such an update,** check the files as the services read them, and correct what is reported. The older self-update doesn't do it, and the older `vakr config validate` doesn't read `policies.toml`:

```console
$ sudo -u vakr vakr config validate
$ sudo -u vakr vakr policy validate /etc/vakr/policies.toml    # if you have this file
```

**After such an update,** look once:

```console
$ sudo vakr check health
$ systemctl is-active vakr-collector vakr-api
active
active
```

If the health check says `the installation is not finished`, run `sudo vakr config validate`, correct what it names, and run `sudo dpkg-reconfigure vakr`.

If a service that you use isn't `active`, `journalctl -u vakr-collector` or `journalctl -u vakr-api` says why. Once the cause is gone, or if the journal says `Start request repeated too quickly`, start it again:

```console
$ sudo systemctl reset-failed vakr-collector.service vakr-api.service
$ sudo systemctl restart vakr.target
```

## Configuration

Set these keys in `/etc/vakr/config.toml` or in a file under `/etc/vakr/conf.d/`.

| Key | Default | Meaning |
|---|---|---|
| `update.repository` | `robert-patrick-texas/vakr` | GitHub `owner/name` that releases come from. |
| `update.channel` | `prerelease` | `prerelease` accepts release candidates. `stable` accepts only final releases (neither marked pre-release on GitHub nor `-rc.N`). The default becomes `stable` at MVP acceptance (Appendix E.14). |
| `update.hold_version` | empty | Pins the deployment. Automatic selection never goes past this version. Timer runs refuse anything newer, even with `--version`. An operator at the console may still install a newer release explicitly with `--version`. |
| `update.health_settle_seconds` | `30` | After installing, keep re-running the health check for up to this many seconds while it reports CRITICAL, so services that are still restarting don't trigger a rollback. The services that ran before the update may take as long again to run. `0` checks once. |
| `network.https_proxy` | empty | HTTPS proxy, for example `http://proxy.corp.example:3128`. |
| `network.no_proxy` | `[]` | Destinations reached without the proxy. |
| `network.tls_strict_x509` | `true` | Enforce the strict X.509 profile. Set `false` only as a fallback for an inspection CA that can't be reissued; see [The strict X.509 profile](#the-strict-x509-profile). |

```toml
[update]
channel = "stable"
hold_version = "1.4.0"

[network]
https_proxy = "http://proxy.corp.example:3128"
no_proxy = ["corp.example", "10.0.0.0/8"]
```

## The daily update timer

The timer is disabled by default. To enable it:

```console
$ sudo systemctl enable --now vakr-update.timer
$ systemctl list-timers vakr-update.timer
```

The timer runs once a day, with a random delay of up to 4 hours so that a fleet doesn't update all at once. Its service runs:

```text
/opt/vakr/venv/bin/vakr self-update --yes --if-newer --unattended
```

In unattended mode the rules are stricter than at the console:

- It installs only a release newer than the installed version, at or below `update.hold_version`.
- A version whose install failed is **not retried** until a newer release appears. You can retry it by hand with `sudo vakr self-update --version X`.
- A release whose notes contain the marker `manual-update-required` is skipped. The release tool adds this marker when a release needs an operator, for example when rollback would also need a telemetry restore (UPD-005).
- A newer release is skipped too while a marked release lies between it and the installed one, because installing it would apply the marked release's changes as well. Run `sudo vakr self-update` once by hand; the timer takes over again after that. 0.2.x releases lack this rule and check only the newest release's notes, so update a node still on 0.2.x by hand.
- Every step is sent to journald with a stable `EVENT_ID`.

```console
$ journalctl -t vakr-update --since today
$ journalctl EVENT_ID=update.failed
```

| Event ID | Meaning |
|---|---|
| `update.download.start` | Download of a release started. |
| `update.verify.ok`, `update.verify.failed` | Signature and checksum result. |
| `update.backup.done`, `update.install.start` | Backup written; package install started. |
| `update.hook.ok`, `update.hook.skipped` | Result of each post-install hook. |
| `update.refused` | The update stopped before the download, because a restart would stop the running services. |
| `update.services.ok` | The services that ran before run again. |
| `update.services.unknown` | systemd did not say which services run, so they are not checked after the update. |
| `update.done`, `update.failed` | Final outcome. |
| `update.rollback.start`, `update.rollback.done`, `update.rollback.incomplete` | Rollback progress. |
| `update.rollback.unavailable` | No verified previous package could be cached, so a rollback could restore only configuration and data. |
| `tls.ca.trusted`, `tls.ca.system`, `tls.ca.removed`, `tls.ca.system.removed` | Audit trail of trust changes (`journalctl -t vakr-tls`). |

`vakr check health` and CheckMK report the outcome of the last update. The `update` check is WARNING after a failed or refused update. While the timer is on, it is also WARNING after a daily run that failed, such as when GitHub could not be reached, until a run succeeds. It reads only the local state file and asks systemd, never the network. The state file keeps the time of the attempt in UTC; the check shows it in the master time zone.

## Proxies

vakr reaches GitHub (`api.github.com`, `github.com`, and the release-asset host `release-assets.githubusercontent.com`) either directly or through an HTTP proxy that supports `CONNECT`. TLS runs end to end through the tunnel, and the certificate is verified against the GitHub host name.

Each setting is resolved on its own, in this order:

1. `network.https_proxy` (or `network.no_proxy`) when it is set and not empty;
2. otherwise the environment: `HTTPS_PROXY`, then `https_proxy` (or `NO_PROXY`, then `no_proxy`);
3. otherwise no proxy (or no bypass entries).

`no_proxy` entries can take these forms:

| Entry | Matches |
|---|---|
| `*` | Every destination. |
| `corp.example` or `.corp.example` | `corp.example` and every name under it. `*.corp.example` is accepted too. |
| `10.1.2.3`, `::1` | That IP literal. |
| `10.0.0.0/8` | IP-literal destinations inside the network. Host names are not resolved for this match. |
| `host.example:8443`, `[::1]:443` | That host on that port only. |

The proxy URL must be `http://HOST:PORT`, with an explicit port. TLS to the proxy itself (`https://`) is not supported. **Credentials in the proxy URL are refused**, because plain configuration and environment variables end up in logs and support bundles. Proxy authentication will come from the credential provider in a later release.

## Enterprise TLS inspection

Some networks decrypt outbound HTTPS and re-sign it with an enterprise CA. vakr never turns certificate verification off: no option, flag, or environment variable does that. Instead, you add the enterprise CA to vakr's trust store. The CA must also meet the [strict X.509 profile](#the-strict-x509-profile), or you must explicitly relax that profile.

### Symptoms and diagnosis

```console
$ sudo vakr doctor --network
[CRITICAL] egress api.github.com tls: certificate verify failed: unable to get local issuer
certificate; server presented subject 'CN=api.github.com' issued by 'CN=Corp Inspection CA,O=Example
Corp' (SHA-256 4A:...); verify its fingerprint out of band, then run: vakr tls trust-ca FILE
```

`vakr doctor --network` and `vakr self-update --check` test each step to the GitHub hosts: DNS, TCP or proxy CONNECT, TLS handshake, and HTTP status. When the certificate chain ends at an issuer that this host doesn't trust, the output names the subject and issuer of the certificate the server presented. To read that certificate, vakr makes one extra handshake that doesn't verify it. That handshake sends no application data, and the certificate it returns is only displayed, never trusted.

If the issuer is your organization's inspection CA, get the CA certificate from your security team. If the issuer is something else, stop: someone may be intercepting the traffic.

### Trusting the CA

```console
$ sudo vakr tls trust-ca corp-inspection-ca.pem --name corp-inspection
subject:  CN=Corp Inspection CA,O=Example Corp
issuer:   CN=Corp Inspection CA,O=Example Corp
SHA-256:  4A:1F:...:9C
expires:  2029-03-31 23:59Z
Trust this CA as 'corp-inspection' for vakr outbound HTTPS? [y/N] y
installed /etc/vakr/tls/ca.d/corp-inspection.pem
```

Before you answer, compare the SHA-256 fingerprint with the value your security team publishes.

`trust-ca` accepts only a single PEM X.509 certificate that has `basicConstraints CA:TRUE` and is within its validity period. It refuses a leaf (server) certificate, an expired or not-yet-valid certificate, a DER or other non-PEM file, and a file that holds several certificates. By default it also refuses a CA that doesn't meet the [strict X.509 profile](#the-strict-x509-profile). A refused file installs nothing.

| Command | Effect |
|---|---|
| `vakr tls trust-ca FILE [--name NAME] [--yes]` | Installs into `/etc/vakr/tls/ca.d/NAME.pem` (mode 0644). The name defaults to the file name. It affects vakr only. |
| `vakr tls trust-ca FILE --system` | Also copies the certificate to `/usr/local/share/ca-certificates/NAME.crt` and runs `update-ca-certificates`. On the RHEL family it uses `/etc/pki/ca-trust/source/anchors/` and `update-ca-trust extract` instead. **This changes trust for every program on the host.** |
| `vakr tls list` | Shows each trusted CA with its expiry state, subject, and fingerprint. |
| `vakr tls remove NAME` | Removes the CA. If `--system` added identical bytes to the OS store, that copy is removed and the OS bundle is rebuilt. |

vakr's trust store is the OS bundle (`/etc/ssl/certs/ca-certificates.crt` on Ubuntu, `/etc/pki/tls/certs/ca-bundle.crt` on the RHEL family) plus every `*.pem` or `*.crt` file in `/etc/vakr/tls/ca.d/`. The bundled Python interpreter's compiled-in CA paths are never used. A malformed file in `ca.d` is an error that names the file. It is never silently skipped.

`vakr check health` reports WARNING when a trusted CA expires within 30 days, and CRITICAL once one has expired (the `trusted_cas` check). Install the replacement CA before the old one expires, then remove the old one.

### The strict X.509 profile

vakr runs on Python 3.13 or later, which checks certificates against OpenSSL's strict X.509 profile. vakr applies that profile to all outbound HTTPS. Many enterprise inspection CAs were issued before clients enforced it, and they fail it even after you trust them. To pass, a CA must:

- be an X.509 version 3 certificate;
- have `basicConstraints` with `CA:TRUE`, marked critical;
- have a `keyUsage` extension that includes `keyCertSign`;
- have a subject key identifier;
- have an authority key identifier, unless it is self-signed (a root CA).

The certificates that the inspection proxy issues for each site must also carry an authority key identifier.

**By default, `trust-ca` refuses a CA that fails the profile.** It lists each missing item:

```console
$ sudo vakr tls trust-ca corp-inspection-ca.pem
vakr: refusing corp-inspection-ca.pem: this CA does not meet the strict X.509 profile that Python
3.13+ enforces (VERIFY_X509_STRICT), so every handshake through it would fail. It lacks:
  - keyUsage extension (with keyCertSign)
  - subject key identifier (subjectKeyIdentifier extension)
Ask the team that runs this CA to reissue it with these items.
If a reissue is not possible, set network.tls_strict_x509 = false in the [network] table of the
vakr configuration (EGRESS-007). That relaxes only the strict-profile rules;
chain signatures, validity, purpose, and host names are still verified.
Then run trust-ca again; nothing was installed
```

Ask your security team to reissue the CA with the missing items. That is the right fix, because every other client on Python 3.13 or later fails the same way.

**If the CA can't be reissued**, add this to `/etc/vakr/config.toml`:

```toml
[network]
tls_strict_x509 = false
```

This clears only OpenSSL's strict-profile flag for vakr's outbound HTTPS. Certificate verification stays on. The chain must still end at a trusted CA with valid signatures, every certificate must be within its validity period and allowed for its purpose, and the host name must match. No vakr setting turns verification off. The change applies from the next command, with no restart.

While `tls_strict_x509` is `false`:

- `trust-ca` installs a CA that fails the profile, after a warning that lists what it lacks. The audit event records the missing items too.
- `vakr check health` reports WARNING. The `tls_policy` check says `strict X.509 checks relaxed for outbound HTTPS`.
- `vakr doctor --network` names the setting on each TLS step. `vakr self-update --check` prints a note.

Once the reissued CA arrives, trust it, remove the old one with `vakr tls remove NAME`, and delete the setting.

A CA whose `keyUsage` leaves out `keyCertSign` is refused in both modes. OpenSSL rejects such a CA whatever the setting, so it could never work.

**Diagnosing a strict-profile failure.** If the CA is trusted but the handshake still fails with a reason such as `Missing Authority Key Identifier` or `CA cert does not include key usage extension`, `vakr doctor --network` and `vakr self-update --check` make one more handshake with only the strict profile relaxed. That handshake still verifies the chain and the host name. It sends no application data, and its result only chooses the message. vakr never retries a real request with the profile relaxed.

```console
$ sudo vakr doctor --network
[CRITICAL] egress api.github.com tls: certificate verify failed: Missing Authority Key Identifier;
only the strict X.509 profile rejects it (it verifies with just that relaxed); server presented
subject 'CN=api.github.com' issued by 'CN=Corp Inspection CA,O=Example Corp' (SHA-256 4A:...); ask
for certificates that meet the strict X.509 profile; if that is not possible, set
network.tls_strict_x509 = false (EGRESS-007), which relaxes only those rules
```

If the relaxed handshake fails too, the output shows the reason that remains (for example a host-name mismatch) and doesn't suggest the setting, because changing it wouldn't help.

## Hosts without GitHub access

On a machine that can reach GitHub, download the three release files from the release page, `https://github.com/robert-patrick-texas/vakr/releases/tag/v<version>`:

- `vakr_<debian-version>_amd64.deb`; a release candidate is named `vakr_0.5.0~rc.1_amd64.deb`, though GitHub may show the `~` as `.`;
- `SHA256SUMS`;
- `SHA256SUMS.sig`.

Copy them to the host (for example with `scp`) and install:

```console
$ sudo vakr self-update --file vakr_0.5.0_amd64.deb --sums SHA256SUMS --sig SHA256SUMS.sig
```

The package's file name must be `vakr_<version>_amd64.deb`. Both the Debian spelling `1.4.0~rc.1` and GitHub's `1.4.0.rc.1` are accepted. The three files are first copied into the root-owned package cache and verified there, and the verified copy is what gets installed, so nobody with write access to the directory you copied them to can swap the package after verification. Verification, backup, hooks, and rollback work exactly as for an online update, with no network access. Because the files stay in the cache, the version can later serve as a rollback target.

To verify by hand before copying, run:

```console
$ ssh-keygen -Y verify -f /opt/vakr/share/release-signers -I vakr-release -n vakr-release \
    -s SHA256SUMS.sig < SHA256SUMS
$ sha256sum --check --ignore-missing SHA256SUMS
```

## Rollback

### Automatic

If `apt-get` fails, a post-install hook fails (including a CRITICAL `check health`), or a service that ran before does not run again, self-update rolls back:

1. It reinstalls the cached, re-verified package of the previous version.
2. It restores `/etc/vakr` and the metadata database from the pre-update backup. Databases are replaced atomically, and stale `-wal` and `-shm` files are removed.
3. It checks the files with the previous release, migrates the restored database if that release needs it, restarts the services, and checks that those that ran before the update run again. The summary names one that does not. If the check or the migration fails, it restarts nothing, and the summary says what to correct.
4. It records the failed version, so the timer doesn't retry it, and exits with status 1.

If no previous package could be cached, the output says so (`update.rollback.unavailable`). That can happen on the very first update of a host that was installed by hand while offline. In that case only configuration and data are restored.

### By hand

```console
$ sudo vakr self-update --rollback
```

This reinstalls the version that the last successful update came from (or, if there is no such record, the newest older cached version) and restores the newest pre-update backup. Configuration changes you made since the update are replaced, so the current configuration is first saved as `/var/lib/vakr-update/backups/pre-rollback-<time>.tar.gz`.

During the MVP, telemetry migrations are additive, so a rollback doesn't need a telemetry restore.

## Files

| Path | Contents |
|---|---|
| `/opt/vakr/share/release-signers` | Trusted release signing keys (`allowed_signers` format), shipped in the package. |
| `/var/cache/vakr/updates/<version>/` | Downloaded package, `SHA256SUMS`, and signature. The installed version and two older versions are kept. |
| `/var/lib/vakr-update/backups/` | `pre-update-*` and `pre-rollback-*` archives (mode 0600, five of each kept), in a directory only root can open (0700). |
| `/var/lib/vakr-update/update-state.json` | Last result, versions, message, and versions that failed to install (0644, so health checks run by other accounts can read it). |
| `/etc/vakr/tls/ca.d/` | Extra trusted CAs for vakr's outbound HTTPS. |
| `/var/lib/vakr-update/self-update.lock` | Update lock, opened without following links. |

**Why a separate directory.** Rollback runs as root and restores a pre-update archive into `/etc/vakr` and the metadata database. So the archives, the record that names versions, and the update lock live in `/var/lib/vakr-update`, which only root may write, and not in `/var/lib/vakr`, which the `vakr` service account owns. Before this change they were there, and a compromised service account could have planted an archive for root to restore. Self-update refuses to use `/var/lib/vakr-update` or its `backups/` if anyone but root owns them or may write them, and rollback restores only a regular archive that root owns, with one link, that nobody else may write. The package's tmpfiles entry creates both directories.

**Moving in from an older release.** A release before this one kept its archives in `/var/lib/vakr/backups/` and its record in `/var/lib/vakr/update-state.json`. The first `vakr self-update` of this release, run as root, moves the root-owned ones into `/var/lib/vakr-update` and logs `update.storage.adopted`. A file there that root does not own, or that others may change, stays where it is and is never restored. The move happens then and not at package installation, because during that installation the older release's updater is still running and may need its archive to roll back. Until the move, `vakr check health` shows the older record. `vakr db` backups (`metadata-*.db`, `telemetry-*.db`) stay in `/var/lib/vakr/backups/`; they belong to the service, which writes them.

## Exit status

| Status | Meaning |
|---|---|
| 0 | Updated, rolled back, already up to date, skipped by a rule, or (with `--check`) the check completed. |
| 1 | The update failed and was rolled back, verification refused the release, the operator declined, the lock is held, or GitHub could not be reached. |
| 2 | Usage or configuration error, for example `--file` without `--sums` and `--sig`, or an invalid `hold_version`. |

## Troubleshooting

| Message | What to do |
|---|---|
| `GitHub API rate limit exhausted ... resets at HH:MM EST` (the master time zone) | Unauthenticated API calls are limited per source address, and every host behind one NAT shares that limit. Wait until the reset time, or use `--file`. |
| `signature verification failed` | Treat this as possible tampering. Don't install by other means. Compare the release files with the GitHub release and report it. |
| `release signers file missing` | The installed package is damaged. Reinstall the current version with `--file`. |
| `nothing was changed: a restart would stop the services that run now` | A configuration file holds a mistake that the running services haven't read yet. Correct what the message names, check with `sudo vakr config validate`, and update again. Don't restart vakr before that. |
| `not running after the update: vakr-collector.service (failed, ...)` | The new release installed, but that service didn't run on it, so the previous release is back. `journalctl -u vakr-collector` says why. Report it if your configuration isn't the cause. |
| `not running after the rollback: ...` | The previous release is installed, but that service doesn't run. Correct what `journalctl -u` names, then run `sudo systemctl restart vakr.target`. |
| `Start request repeated too quickly` or `start-limit-hit`, in the journal | systemd allows five starts in ten minutes. Updates and rollbacks clear the count; restarts by hand add to it. Run `sudo systemctl reset-failed vakr-collector.service vakr-api.service`, then `sudo systemctl restart vakr.target`. |
| `another update is already running` | Wait for the other run (the timer or another operator) to finish. |
| `certificate verify failed ... issued by '...'` | See [Enterprise TLS inspection](#enterprise-tls-inspection). |
| `refusing ...: this CA does not meet the strict X.509 profile` or `only the strict X.509 profile rejects it` | Get the CA reissued. If that isn't possible, see [The strict X.509 profile](#the-strict-x509-profile). |
| `the answer's header took longer than 10 s` | The server, or the proxy for a `CONNECT`, sent its status line and headers too slowly. vakr waits 10 seconds for them (Appendix E.48). Try again later. If it keeps happening, check the proxy. |
| `the TLS handshake took longer than 10 s` | The server, or a TLS-inspection proxy, did not finish the TLS handshake in time. vakr gives the whole handshake 10 seconds (Appendix E.49). Try again later. If it keeps happening, check the proxy and the server. |
| `the answer took longer than 60 s` | The server sent the release list too slowly. vakr waits 60 seconds for the whole list (Appendix E.48). Try again later. If it keeps happening, check the proxy. |
| `the download took longer than 1800 s` | The server sent a release file too slowly. vakr gives each download 30 minutes as a whole ([Appendix E.50](../../tool-blueprint.md#e50-the-traceability-record-smaller-fixes-and-test-races) decision 9). Try again later. On a slow link, copy the files and use `vakr self-update --file`, as [Hosts without GitHub access](#hosts-without-github-access) says. |
| `proxy refused CONNECT ...: HTTP/1.1 407` | The proxy requires authentication, which vakr doesn't support yet. Ask for an exception for the GitHub hosts, or use `--file`. |
