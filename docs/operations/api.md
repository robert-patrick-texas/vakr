# The API service

`vakr-api.service` serves vakr's JSON API, version 1. The [web UI](web-ui.md), `vakr tui`, the CLI, and your own integrations all read monitoring state through it. The same service serves the web UI's pages at every path outside `/api/`. It reads telemetry, which only the [collector](collector.md) writes, and it writes metadata: sign-in sessions, audit records, and administrator decisions.

It listens in two places:

| Listener | Default | Who uses it | How callers are identified |
|---|---|---|---|
| TCP, plain HTTP | `127.0.0.1:8080` | A reverse proxy on the same host, which terminates TLS ([web access](web-access.md)) | Session cookie from a sign-in, or a kiosk token |
| Unix socket | `/run/vakr/api.sock` | `vakr status`, `vakr tui`, `vakr check health`, and scripts on the node | The connecting account (`SO_PEERCRED`) |

- [Starting and stopping](#starting-and-stopping)
- [Startup checks](#startup-checks)
- [Who may do what](#who-may-do-what)
- [The local socket](#the-local-socket)
- [Signing in over HTTP](#signing-in-over-http)
- [Conventions every endpoint follows](#conventions-every-endpoint-follows)
- [Endpoints](#endpoints)
- [Not in this release](#not-in-this-release)
- [OpenAPI document](#openapi-document)
- [Health and monitoring the API](#health-and-monitoring-the-api)
- [Limits](#limits)
- [Examples](#examples)

## Starting and stopping

The package installs the unit but does not enable it (PKG-003). To start the API now and at every boot:

```console
$ sudo systemctl enable --now vakr-api.service vakr.target
```

| Task | Command | What happens |
|---|---|---|
| Start | `sudo systemctl start vakr-api` | The startup checks run, both listeners open, and only then does the unit count as started. |
| Stop | `sudo systemctl stop vakr-api` | New connections are refused, requests in progress get 10 seconds to finish, the databases are closed, and the socket file is removed. |
| Restart | `sudo systemctl restart vakr-api` | Every `[api]` and `[auth]` option takes effect on restart. There is no reload: `SIGHUP` is logged and ignored. |
| Status | `systemctl status vakr-api` | Running or not, and the last status line. |
| Log | `journalctl -u vakr-api` | One line per event, with a stable event ID such as `[api.ready]`. |

The API runs as the `vakr` user with no capabilities. The file system is read-only to it except `/var/lib/vakr` (the metadata database and the installation key) and `/run/vakr` (the socket). It can run while the collector runs: both open the SQLite databases in WAL mode, and the API only reads telemetry. Its view of the telemetry database refuses every write in code, too.

Log lines worth knowing:

| Event ID | Meaning |
|---|---|
| `api.ready` | Both listeners are open. |
| `api.preflight_failed` | A startup check failed; the line names it and the fix. |
| `api.request` | One request: method, path, status, duration, client, request ID. Failures and changes are logged at info level; successful reads only with `--debug`. Query strings, headers, cookies, and bodies are never logged. |
| `api.request_failed` | A request failed inside vakr; the line names the request ID the client saw, and the exception type. |
| `api.untrusted_forwarding` | A client sent `X-Forwarded-*` headers but is not in `api.trusted_proxies`; the headers were ignored. Logged once. |
| `api.purge_failed` | Expired sessions could not be deleted this time; the next pass retries. |
| `api.stopped` | A clean stop. |

## Startup checks

If a check fails, the API logs one sentence naming the check and the fix, exits with status 78, and systemd does not restart it.

| Check | Fails when | Fix |
|---|---|---|
| `config` | A configuration file is invalid, or `[api]` holds a bad address, a relative socket path, or a malformed proxy network | `vakr config validate` |
| `state_dir` | `/var/lib/vakr` is missing or not writable by `vakr` | Reinstall, or `sudo systemd-tmpfiles --create vakr.conf` |
| `metadata_db` | `metadata.db` is missing, older, or newer than this release | `sudo vakr db migrate`, or the [database guide](database.md) |
| `auth_key` | `/var/lib/vakr/auth.key` is readable by anyone but `vakr`, or damaged | The message says how; see [users](users.md#where-the-secrets-live) |
| `listen` | `api.listen_address`:`api.port` is taken or not on this host | Free the port, or change `api.port` |
| `socket` | `/run/vakr` is missing, or another `vakr-api` answers on the socket | `sudo systemd-tmpfiles --create vakr.conf`, or stop the other instance |

A missing or unreadable telemetry database is not a startup failure. The API serves inventory and current state, and every telemetry view says "telemetry unavailable" instead of showing data. Storage trouble never reads as a device being down.

The installation key `/var/lib/vakr/auth.key` is created on the first start if `vakr setup` has not made it already.

## Who may do what

There are three roles: viewer, operator and admin ([users](users.md), [ADR-040](../adr/ADR-040-device-state-runtime.md)). Every endpoint checks the caller's role itself (blueprint 3.1); hiding a button is never the only control. In the tables below, *viewer* means every role, and *operator* means operator or admin.

| Caller | How it authenticates | Role |
|---|---|---|
| Anyone | nothing | Only `health/live`, `health/ready`, and `auth/login` |
| A signed-in user | the session cookie from `POST /api/v1/auth/login` | The account's role |
| A kiosk display | the kiosk cookie from `POST /api/v1/auth/kiosk`, or `Authorization: Bearer vkk_...` | viewer, always |
| A process on the node | the Unix socket | By account: root and members of `vakr-admin` are admin, members of `vakr` are operator, members of `vakr-view` are viewer, anyone else is refused on every endpoint |
| The partner node of a two-position pair | `Authorization: Bearer vkr_...`, a replication token this node issued (`sudo vakr replication token create`) | none: only `/api/v1/replication/*`, and 403 `replication_only` everywhere else ([two positions](two-positions.md)) |

Viewers read everything the API offers. **For another tool,** make a viewer account of its own (`sudo vakr user add NAME --role viewer`): it reads everything and changes nothing. Operators also set a device's state: `POST /api/v1/devices/state`, and a `PATCH` of a device that changes `admin_state` alone, on any device; a body that changes more gets 403. They also say how a collector polls devices: `POST /api/v1/devices/collector`. Operators also ask for a rediscovery (**Discover now**): it reads the device and changes no record (Appendix E.48). Operators also set the number that orders a device's interfaces: `POST /api/v1/devices/{device_uuid}/interfaces/order`, and no other annotation field (Appendix E.49). They set our order of a site's devices too: `POST /api/v1/sites/{site_uuid}/devices/order` (Appendix E.60). Operators also make, change and delete custom pages (`/api/v1/dashboards`, Appendix E.61). Admins can also change everything else: sites, devices and interface annotations, identity-review decisions, and kiosk tokens. On a peer node every change but sign-in and kiosk tokens is refused with 409 `peer_read_only`, naming the primary ([two positions](two-positions.md#what-a-peer-refuses)). An anonymous request to a protected endpoint gets 401, and a role that lacks the permission gets 403. Both use the error envelope below.

## The local socket

Programs on the monitoring node talk to `/run/vakr/api.sock` without a password. The kernel reports which account connected, and the role follows from it (Appendix E.12). Group membership is the connecting process's own, the same rule the kernel uses for files: after `sudo usermod -aG vakr-admin alice`, Alice must log in again before it counts.

The socket file is mode 0666 inside `/run/vakr` (mode 0751), so any account on the node can reach it by name. That is deliberate: members of `vakr-admin` and `vakr-view` need not also be in `vakr`, which can also read the SNMP credentials. The API itself refuses every account that is neither root nor in one of the three groups, with 403 `peer_refused`, before it reads any data. This is how PostgreSQL's peer authentication works too.

No cookie, token, or CSRF header is used on the socket, and the sign-in endpoints answer 400 `local_socket` there.

`vakr status` and `vakr tui` read through the socket whenever it exists, and say so (`data: vakr-api socket`). With no socket file they read the databases directly; with a socket nothing answers on, they stop with exit status 3 rather than fall back ([status and TUI](status-and-tui.md#where-the-data-comes-from)). While `vakr-api` is stopped, `--local` reads the databases on purpose.

```console
$ sudo curl -s --unix-socket /run/vakr/api.sock http://localhost/api/v1/auth/session
{"kind":"local","name":"local:root","role":"admin","timezone":"America/New_York","csrf_token":null,...}
```

## Signing in over HTTP

`POST /api/v1/auth/login` takes a JSON body `{"username": "...", "password": "..."}` (only `application/json`; anything else is 415). On success it answers the session and sets the session cookie:

| Cookie property | Value | Why |
|---|---|---|
| Name | `__Host-vakr_session` over HTTPS; `vakr_session` over plain HTTP from loopback | The `__Host-` prefix makes browsers refuse the cookie over HTTP and from other subdomains |
| `HttpOnly` | always | Page scripts can never read the token |
| `Secure` | over HTTPS | The cookie never travels unencrypted |
| `SameSite` | `Lax` | Links into vakr from tickets and chat keep the session; cross-site posts, frames, and fetches never carry it |
| `Path` / `Max-Age` | `/` and the session's remaining absolute lifetime (12 h) | The browser never keeps it longer than the server accepts it |

Which scheme counts is the one the client used to reach the reverse proxy, as the proxy reports it in `X-Forwarded-Proto` or `Forwarded`. Those headers are believed only from addresses listed in `api.trusted_proxies` ([web access](web-access.md)).

- **Plain HTTP is refused beyond loopback.** A sign-in over plain HTTP from any address other than loopback is refused with 403 `insecure_transport`, and no cookie is set. Passwords and session cookies cross the network only inside TLS.
- **Local testing.** Over plain HTTP from loopback, for example `http://127.0.0.1:8080` on the node itself, sign-in works and the cookie is `vakr_session` without `Secure`, because browsers drop secure cookies on `http://` URLs. Use this for testing only; real users come through the proxy.
- **Every sign-in starts a new session** and ends the one the browser presented. A failed sign-in is answered 401 `login_failed`, the same for a wrong password, an unknown account, and a disabled account. From the fifth failure in a row, for that account from that address, the answer is delayed (1, 2, 4, ... up to 30 s), and an attempt made before the wait is over is answered 429 with `Retry-After` (Appendix E.12). At most 8 sign-ins are checked at once and 32 more may wait; beyond that the answer is 429 at once.
- **CSRF.** Every state-changing request (`POST`, and later `PATCH` and `DELETE`) that a session cookie authenticates must send the session's token in the `X-CSRF-Token` header. Read it from `GET /api/v1/auth/session` or the sign-in answer. A missing or wrong token is 403 `csrf_failed`. A browser request that reports itself cross-site (`Sec-Fetch-Site`) or names another `Origin` than the `Host` it was sent to is 403 `cross_site`, token or not. Reads never change anything, so they need no token.
- **Sign out** with `POST /api/v1/auth/logout` (CSRF token required). It ends the session and clears the cookie.
- **CORS is off.** No answer carries `Access-Control-Allow-*`, so pages on other origins cannot read the API.

Sign-ins, failed sign-ins, and sign-outs are audited with the client address and the request ID, never the password ([users](users.md#audit-records)).

## Conventions every endpoint follows

- **Prefix** `/api/v1`. An incompatible change gets a new major version (API-004).
- **JSON** answers; times are UTC in ISO 8601 with `Z`. Identifiers are UUIDs, never database row numbers (API-002).
- **Missing is `null`, never 0** (invariant 1). Graph points without data are `null`, and stretches without data are `gap` markers.
- **Positions are never merged.** Each series in a graph is one collector's evidence (`collector_id`, `position`); latency answers list each position separately (MPOS-008).
- **Whose values a row has.** Without `collector`, a list or a ranking has the values of this node's collector. A row of a device that only another one reads has that one's, and names it in `position`; the field is `null` in every other row. With `collector`, each row comes from that one. A graph over the time at which another collector took over has a series of each, the newer one first, and their times do not overlap ([E.87](../../tool-blueprint.md#e87-graphs-lists-and-sums-of-devices-that-one-collector-reads)).
- **Telemetry trouble is a state, not an error.** A view that cannot read telemetry answers 200 with `available: false` and a `reason`; device lists say "Unknown — telemetry unavailable" and never "Down". While the database refuses the collector's writes, a device whose data has grown old reads "Unknown — telemetry refusing writes" (E.50).
- **Errors** use one envelope:

  ```json
  {"code": "invalid_request", "message": "the request is not valid",
   "request_id": "5f2c0d9e8a7b4c1d9e0f1a2b3c4d5e6f",
   "fields": [{"field": "limit", "message": "Input should be less than or equal to 500"}]}
  ```

  | Status | `code` | When |
  |---|---|---|
  | 400 | `local_socket` | Sign-in or sign-out on the socket |
  | 401 | `unauthenticated`, `login_failed` | No or invalid credentials; failed sign-in |
  | 403 | `forbidden`, `csrf_failed`, `cross_site`, `insecure_transport`, `peer_refused` | Role, CSRF, browser origin, plain HTTP, socket account |
  | 404 | `not_found` | Unknown endpoint or UUID |
  | 405 | `method_not_allowed` | Wrong method |
  | 409 | `conflict` | The decision is not possible (the review is closed, or the interface is on another device) |
  | 413 | `body_too_large` | Body over `api.max_body_bytes` |
  | 415 | `unsupported_media_type` | A sign-in that is not JSON |
  | 422 | `invalid_request` | A parameter out of bounds, or a query parameter the endpoint does not take; `fields` names it |
  | 429 | `throttled`, `too_many_requests` | Sign-in throttling; see `Retry-After` |
  | 500 | `internal_error` | A failure inside vakr; the log names the request ID |
  | 503 | `storage_unavailable`, `busy`, `unavailable` | The metadata database cannot be read; password checks are saturated |

  Every answer, error or not, carries `X-Request-ID`. A trusted proxy may send its own `X-Request-ID` (1 to 64 letters, digits, `.`, `_`, `-`), and vakr then uses it.
- **Query parameters.** An endpoint refuses a query parameter it does not take, and the answer names that parameter and the ones it does take (API-004). So a misspelled filter, or one a release renamed, never answers with everything. Sign-in and role come first: without them the answer is 401 or 403.
- **Lists** take `limit` (1 to 500, default 100) and `cursor`, and answer `page`: `{"limit", "total", "next_cursor"}`. Pass `next_cursor` back as `cursor` and change nothing else; it is `null` on the last page (API-005). Cursors are opaque and at most 1,024 characters. Sites, tags, groups, collectors, identity history, and reviews use the store's keyset cursors, so a record added while you page never repeats or skips a row. Device and interface lists are ordered by live status or traffic, so their cursor is a position in a freshly computed order: a device whose status changes between two page requests can move across the page boundary.
- **Headers** on every answer: `Content-Security-Policy` (same origin only, `frame-ancestors 'none'`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cross-Origin-Opener-Policy` and `Cross-Origin-Resource-Policy: same-origin`, a restrictive `Permissions-Policy`, and, under `/api/`, `Cache-Control: no-store`. The web UI's pages add the SHA-256 hash of their bootstrap script to `script-src` and are `Cache-Control: no-cache`; its hashed files are cacheable for a year ([web UI](web-ui.md), Appendix E.31).

## Endpoints

"Viewer" means every role, and "operator" means operator or admin. The OpenAPI document has every parameter and answer shape.

| Method and path · Role · Answer |
|---|
| **`GET /api/v1/health/live`** · **Role:** anyone<br>`{"status": "ok"}`; touches no database |
| **`GET /api/v1/health/ready`** · **Role:** anyone<br>`ready`, `degraded` (telemetry unavailable), or 503 `not_ready`; component names and states only |
| **`GET /api/v1/health/detail`** · **Role:** viewer<br>Components with reasons, the release, the start time, every collector's self-report |
| **`GET /api/v1/health/checks`** · **Role:** admin<br>Every check of `vakr check health` but `api`, with its status and sentence, run as the API's account |
| **`GET /api/v1/health/performance?range=1h\|24h\|7d`** · **Role:** viewer<br>The Health page's Performance part (E.45): graph views of the collectors' CPU and memory against the host's, event-loop lag, polls late and missed, and spool use (at most 720 points a series); the 20 slowest devices by their latest poll; this API's 20 slowest requests of the last 24 hours (route group, method, status, time, duration; never a path or query string) |
| **`GET /api/v1/trouble`** · **Role:** viewer<br>Each collector on this node with a report at most 180 s old: its state and the reasons for it. Then the recent problems (device, what failed, when), newest first |
| **`GET /api/v1/version`** · **Role:** viewer<br>`{"version": "<release>", "api": "v1"}` |
| **`GET /api/v1/metrics`** · **Role:** viewer<br>vakr's self-metrics in Prometheus text format (`text/plain; version=0.0.4`): the API, the collector, the inventory, and the databases. See [self-metrics](metrics.md) |
| **`POST /api/v1/auth/login`** · **Role:** anyone<br>The session (`kind`, `name`, `role`, `timezone`, `csrf_token`, `expires_at`, `idle_timeout_s`); sets the cookie |
| **`POST /api/v1/auth/logout`** · **Role:** a session<br>204; clears the cookie |
| **`GET /api/v1/auth/session`** · **Role:** any caller<br>Who you are, your role, the master time zone (`timezone`, ADR-039), and for users the CSRF token and expiry; for a kiosk display the token's expiry |
| **`POST /api/v1/auth/kiosk`** · **Role:** anyone<br>Sets a kiosk display up: `{"token": "vkk_..."}` as JSON, exchanged for an `HttpOnly`, `SameSite=Strict` kiosk cookie (`__Host-vakr_kiosk` over HTTPS). HTTPS only beyond loopback; a refused token is 401 `kiosk_refused` after 1 s. A session cookie in the same browser wins over the kiosk cookie |
| **`POST /api/v1/auth/kiosk/forget`** · **Role:** anyone<br>204; clears this browser's kiosk cookie (the token stays valid elsewhere) |
| **`GET /api/v1/kiosk-tokens`** · **Role:** admin<br>Kiosk token records by label (label, creator, expiry, last use, `live`), never the tokens; paged |
| **`POST /api/v1/kiosk-tokens`** · **Role:** admin<br>`{"label": "noc-wall", "lifetime": "90d"}` (lifetime optional, 1 to 365 days): 201 with the record and the token, which no other answer ever holds; 409 for a taken label |
| **`DELETE /api/v1/kiosk-tokens/{kiosk_uuid}`** · **Role:** admin<br>204; revokes the token, and every display holding it is refused from its next request |
| **`GET /api/v1/overview`** · **Role:** viewer<br>The overview dashboard: device counts, health, high-priority and WAN rows, top utilization and errors, event feeds, filter choices (`window`). The WAN rows come down first, then the fullest, as `sort=attention_utilization` of `GET /api/v1/wan-circuits` ([E.62](../../tool-blueprint.md#e62-the-overview-one-site-and-values-changed-in-place)). The feeds `device_state` and `link_state` say which devices and watched ports went down or came back in the last 24 hours: `change` is `down` or `up` ([E.56](../../tool-blueprint.md#e56-states-of-ports-devices-that-went-down-and-the-operators-notes)) |
| **`GET /api/v1/devices`** · **Role:** viewer<br>The device list in Attention, Active, Offline order, with counts and health; `search`, `bucket` (repeatable), `state` (repeatable: `down`, `degraded`, `unknown`, `maintenance`, `ok`, `not_polled`; the counts of the overview, E.62 #7), `freshness` (repeatable: `fresh`, `stale`, `never`), `collector` (devices that position has evidence for), `reached_by_one=true` (devices that one collector reaches now and another one does not), `not_on_everywhere=true` (devices with a collector that is Off or only pings, MPOS-009), `sort` (`status`, `name`, `site`, `age`, `ours`), `include_retired`, and `site`, `region`, `tag`, `group`, `carrier`, `enterprise_circuit_id` and `operator` (both compared whole), `circuit_hid`, `admin_state` to browse by grouping; `hid` finds one device by its key in hirdir; paged. Each row gives `observed_vendor`, the maker's one name (E.76), and `observed_pid` and `observed_serial_number`: what the device reports, from its chassis or a stack's active member. Each has the reason where there is none (ADR-038). `status_since` says since when a device is Down; `null` is "not known", and the value for every other status (E.56). `place` and `key_device` are our order of the devices at a site: among devices that are equally bad, key devices come first, then the lower number; `sort=ours` goes by them alone (E.60). `kind` is the type of its model, such as `switch`, by the rule of `GET /api/v1/site-summaries`; `null` where nobody knows it (E.62) |
| **`GET /api/v1/devices/{device_uuid}`** · **Role:** viewer<br>The device screen: facts, every position's verdict, warnings, the interface table |
| **`GET /api/v1/device-lookup?key=`** · **Role:** viewer<br>The same device screen for an exact display name, else a device UUID, else a `hid`, as `vakr status DEVICE` takes it; `key` is 1 to 1,024 characters; 404 `not_found` when nothing matches |
| **`GET /api/v1/devices/{device_uuid}/interfaces`** · **Role:** viewer<br>The device's interfaces, High priority first, then Primary; `search`, `sort`, `interest` (`high`; `primary`, which finds `high` too; `secondary`; or `ignored`, the only way to list Ignored interfaces, E.45), `unclassified` (not yet classified, META-013), `collector`; paged. Each row gives the `if_index` of the last discovery, for display only. With `interest=ignored`, `ref.keyword` names the keyword that ignores a row, else `null` (E.48) |
| **`GET /api/v1/devices/{device_uuid}/hardware`** · **Role:** viewer<br>What the device reports of its hardware, beside what hirdir declares (ADR-038): the system group (`system`), ENTITY-MIB's chassis and stack `entries`, `observed_form` beside the declared `form`, a stack's `members` (switch number, role, state, model, serial number, `active`) and `stack_ports` (`if_index`, the `interface` that had it at the last discovery, for display only, its `member`, and its `state`), the observed `identity` in the device's own words (`vendor`, `pid`, `serial_number`, `software`, and the maker's number in `sysObjectID` and in the chassis' code: `enterprise_number`, `chassis_number`), the `maker` that vakr names from it (`name`, `source`, `confirmed`, and a `note` for people: E.76), the `model` that vakr recognizes from hirdir's catalog (`catalog_entry_hid`, `vendor`, `pid`, `model_name`, `matched_by`: E.47), hirdir's `declared` hardware, `differences`, and when each set was last read (`reads`). A missing value is `null`, and the `reasons` beside it say why: `not_read`, `unsupported`, `read_failed`, `blank`, `not_found`, or `conflict` where the two numbers of the maker disagree (DISC-008, E.46, E.76) |
| **`GET /api/v1/devices/{device_uuid}/hardware/history`** · **Role:** viewer<br>The changes of what the device reports, newest first, at most 200 (E.46 #63): each with `set_name`, `object_name`, `row_index`, `old_value`, `new_value`, `source` and `changed_at`. An `old_value` of `null` means the value appeared, and a `new_value` of `null` means it went. A blank answer is `""`, as the device gave it. A device that changed nothing has an empty `changes` |
| **`GET /api/v1/devices/{device_uuid}/record`** · **Role:** viewer<br>The device's editable record: the `[[devices]]` fields, `managed_by`, `managed_by_source`, `editable`, `closed_fields`, `version`, and what hirdir says of it (below) |
| **`POST /api/v1/devices`** · **Role:** admin<br>Add a device (below): 201 with the record and any `warnings`; 422 naming each field |
| **`PATCH /api/v1/devices/{device_uuid}`** · **Role:** admin; operator for `admin_state`, `comment` and `tags`<br>`{"version": N, ...}` with the fields that change, `null` to clear one. An operator's body with any other field is refused whole with 403, naming the field (E.56); 409 `managed_by_file` for a field that the file or hirdir decides (`admin_state` is open on every device, ADR-040), 409 `conflict` for a stale version; 422 when an operator names a retired device |
| **`DELETE /api/v1/devices/{device_uuid}`** · **Role:** admin<br>Retire the device (the soft delete): 200 with the retired record; optional `version` |
| **`POST /api/v1/devices/move`** · **Role:** admin<br>`{"devices": [...], "site": "dal1"}` (`null` for no site): give 1 to 500 devices one site, all or nothing; answers `changed` and `unchanged` |
| **`POST /api/v1/devices/state`** · **Role:** operator<br>`{"devices": [...], "admin_state": "ping"}`: give 1 to 500 devices of any source vakr's own state (`enabled`, `maintenance`, `ping` or `disabled`), all or nothing; answers `changed` and `unchanged`; only an admin names a retired device |
| **`POST /api/v1/devices/collector`** · **Role:** operator<br>`{"devices": [...], "collector": "west", "mode": "off"}`: say how one collector polls 1 to 500 devices: `on`, `ping` (ping only) or `off`, all or nothing; answers `changed` and `unchanged`. `collector` is a name, a position or a UUID. Every other collector's choice stays. 409 `managed_by_file` for a device of `inventory.toml`; 422 for an unknown collector, for a device that would be Off at every collector, and for a retired device unless an admin asks ([which collector polls a device](inventory.md#which-collector-polls-a-device)) |
| **`POST /api/v1/devices/retire`** · **Role:** admin<br>`{"devices": [...]}`: retire 1 to 500 devices, all or nothing; answers `changed` and `unchanged` |
| **`POST /api/v1/devices/batch`** · **Role:** admin<br>Add 1 to 500 devices from a list of names and addresses, with fields they share (below); `check_only` checks and adds nothing |
| **`GET /api/v1/credentials`** · **Role:** admin<br>The SNMP credentials a device may name: `name`, `version`, `security_level`, `port`, `context`, at most 1,000, never a secret ([E.51](../../tool-blueprint.md#e51-snmpv3-collection-and-acceptance)). An unreadable credentials file gives an empty list |
| **`GET /api/v1/devices/{device_uuid}/history/reachability`** · **Role:** viewer<br>Latency, loss, jitter, and the per-probe smoke, one set per position (graph parameters below). `polls` counts polls and not graph steps: `measured`, `with_loss`, `unanswered`, and `counted_from` when single polls are kept for a part of the window only (E.56) |
| **`GET /api/v1/devices/history/reachability`** · **Role:** viewer<br>The pings of 1 to 24 devices in one answer: `device` repeated, with the graph parameters below, but at most 300 points a series and a range of at most 7 days. Every series is on one time `grid` ([E.60](../../tool-blueprint.md#e60-latency-against-usual-sites-at-a-glance-and-our-order-of-devices)): `start`, `end` and `step_seconds`. `devices` has one graph for each device, as the row above, without single probes; `missing` names the unknown ones |
| **`GET /api/v1/latency`** · **Role:** viewer<br>Latency now against usual, for each collector apart (E.60). It takes the filters of `GET /api/v1/devices`, or `device` repeated (up to 100); `sort` is `unusual` (the worst first), `delay` (the highest first) or `name`; `stands_out=true` keeps only devices with no answer, a loss, far from usual, or high jitter; `per_site` is `one` (the first in our order that has a delay now, key devices first), `two` (the best and the worst two) or `all`; paged. Each position has `delay_ms`, `loss_percent` and `jitter_ms` of the newest poll, `judged_delay_ms` and `judged_jitter_ms` (the median of the last three polls, on which `far` and `shaky` rest), `low_ms` and `high_ms` of 24 hours, `usual_delay_ms`, `usual_jitter_ms`, `usual_computed_at`, `far`, `shaky`, `status`, `reason`, `path` (the last 5 hours) for a device that gets a shadow, and `spread` while the last 5 hours have a wide spread ([E.63](../../tool-blueprint.md#e63-custom-pages-the-drawing-the-editor-and-the-plots) #28). `counts` covers every device that the filters take, and `collectors` says which collectors give data now |
| **`GET /api/v1/settings/display`** · **Role:** viewer<br>`moves` (`large`, `10ms` or `5ms`: which moves from the usual latency count), `shadows` (`5`, `12` or `all`), and `version` |
| **`PATCH /api/v1/settings/display`** · **Role:** admin<br>`{"version": N, "moves": "5ms"}`: change the display settings; 409 on a stale version |
| **`GET /api/v1/site-summaries`** · **Role:** viewer<br>Every site in use in one answer (E.60): `devices`, `counts` by bucket, `states` by label, `kinds` (the model's type from the catalog, or `Kind not known`) with the devices in trouble of each, and `trouble`, at most 12 of those by name, with `trouble_total` |
| **`POST /api/v1/sites/{site_uuid}/devices/order`** · **Role:** operator<br>`{"devices": {"<uuid>": 10, "<uuid>": null}, "key": ["<uuid>"], "seen": {"<uuid>": null, "<uuid>": 20}, "seen_key": []}`: our order of a site's devices, one for everybody (E.60). `devices` gives each its number from 0 to 1,000,000, lower first, or `null` for none. `key` marks the key devices among them, which stand above the rest. 1 to 600 devices of the site, all or nothing. `seen` and `seen_key` are what the page showed, for each device named: where a stored value differs, or a device is at another site by then, nothing changes, and the answer is 409 `conflict` with `body.seen.<uuid>` for each. Answers `changed` and `unchanged` |
| **`GET /api/v1/interfaces`** · **Role:** viewer<br>Every interface; `search`, `site`, `region`, `tag`, `group`, `carrier`, `enterprise_circuit_id` and `operator` (both compared whole), `circuit_hid`, `wan`, `interest` (as above), `lifecycle`, `include_retired`, `unclassified`, `state` (a port's `link.word`: `Up`, `Down`, `Admin down`, `Unknown`; the answer's `unknown` then counts the ports in scope that nobody knows, else it is `null`), `sort` (`priority`, `name`, `traffic`, `utilization`, and the last two with `_in` or `_out` for one direction), `collector`; paged. Two more orders put the watched ports that are down first: `attention`, then as `priority`, and `attention_utilization`, then as `utilization` (E.59). `current.link` tells the state of each port: `word` (`Up`, `Down`, `Admin down`, `Unknown`), `level` (`good`, `error`, `warning`, `attention`, `neutral`, or `none` for a port that is down and that nobody watches), `since`, `last_traffic_at` and `reason`; a time that is not known is `null`. The pair stays in `current.state`. Every list of interfaces has it ([E.56](../../tool-blueprint.md#e56-states-of-ports-devices-that-went-down-and-the-operators-notes)) |
| **`GET /api/v1/interfaces/{interface_uuid}`** · **Role:** viewer<br>Identity and annotations (names, `ifIndex`, speeds, addresses, lifecycle, and the circuit: `circuit_hid`, `carrier`, `carrier_hid`, `carrier_circuit_id`, `enterprise_circuit_id`, `circuit_type`, `port_mbps`, `down_mbps`, `up_mbps`) plus current values from one position, and `links_lost`: how many times the port lost its link in the last 24 hours, or `null` when vakr can't read its telemetry |
| **`GET /api/v1/interfaces/{interface_uuid}/history/traffic`** · **Role:** viewer<br>Inbound and outbound bit/s per position. `references` has the level lines of the graph, and each has a `kind`, a `value` and a `label`. `capacity` is one line for both directions, or `capacity_in` and `capacity_out` when they differ. `p95_in` and `p95_out` are the 95th percentile of the whole window, one for each direction of each position. Read only the kinds that you know: a new kind may come. Each series has the same figure as `p95`: `value`, `text` (with a unit of its own, such as `2.34 Mbit/s`), `measured` of `quarter_hours` (how many 15-minute averages it rests on, of how many that were due), and `reason`, which says why `value` is `null` ([E.72](../../tool-blueprint.md#e72-peaks-and-the-95th-percentile-on-the-traffic-graphs)). A point of a step that holds several polls has their average as `value`, and the lowest and the highest poll as `low` and `high`. In this and every other graph, `newest_at` of a series is the time of the sample behind its last value, and `interval_seconds` is how often vakr polls: a value older than that is not the current one |
| **`GET /api/v1/interfaces/{interface_uuid}/history/packets`** · **Role:** viewer<br>Packets per second |
| **`GET /api/v1/interfaces/{interface_uuid}/history/errors`** · **Role:** viewer<br>Errors per second, and dropped packets per second as series of their own: `in_errors`, `out_errors`, `in_discards`, `out_discards`. A drop's series has `unit` `drop/s`; drops are never added to errors ([E.57](../../tool-blueprint.md#e57-dropped-packets)) |
| **`GET /api/v1/interfaces/{interface_uuid}/history/utilization`** · **Role:** viewer<br>Percent of capacity; `available: false` for tunnels and other interfaces without a capacity; `notes` name the capacity. `p95` and the lines `p95_in` and `p95_out` are as in the traffic graph, in percent |
| **`GET /api/v1/interfaces/{interface_uuid}/history/status`** · **Role:** viewer<br>Admin and oper state as segments, last 7 days of the range |
| **`GET /api/v1/interfaces/history/traffic`** · **Role:** viewer<br>The traffic graphs of 1 to 12 interfaces in one answer: `interface` repeated, with the graph parameters below, but at most 120 points a series (more is cut to 120) and a range of at most 7 days (longer is 422). The answer has no 95th percentile. `graphs` keeps the order asked, and `missing` names the interfaces that do not exist ([E.52](../../tool-blueprint.md#e52-operations-gates-pages-and-the-record)). `grid=true` puts every series on the time grid of `/devices/history/reachability`, with at most 300 points, so that the graphs line up (E.60). A series with `partial_steps` has steps (`t`) of which only a share (`measured`) was measured, because polls are missing there: count such a value for that share when you add up interfaces, because the answer does not say where in the step the polls are missing ([E.78](../../tool-blueprint.md#e78-a-sum-that-lacks-an-interface-at-least)). `interval_seconds` is the poll interval of now, and `longest_interval_seconds` the longest one in the window: a step of a sum is at least that long |
| **`GET /api/v1/interfaces/history/packets`** · **Role:** viewer<br>The packets graphs of 1 to 12 interfaces in one answer, with the parameters and the bounds of `/interfaces/history/traffic` |
| **`GET /api/v1/interfaces/history/errors`** · **Role:** viewer<br>The errors graphs of 1 to 12 interfaces in one answer, each with its dropped packets as series of their own, with the parameters and the bounds of `/interfaces/history/traffic` |
| **`GET /api/v1/interfaces/history/volume`** · **Role:** viewer<br>The octets of 1 to 12 interfaces over a range of at most 90 days (E.60): `interface` repeated, with `range` or `start` and `end`, and `collector`. Each position has `inbound` and `outbound`: `octets` (`null` when nothing was measured), `measured_minutes` and `unmeasured_minutes`. The octets come from the counters; before `exact_from` they come from 15-minute summaries. `start` and `end` say when that position counted: two whose times do not overlap add up, over a change of the collector, and no others do |
| **`GET /api/v1/interfaces/{interface_uuid}/identity-history`** · **Role:** viewer<br>Every identity decision, oldest first; paged |
| **`POST /api/v1/interfaces/{interface_uuid}/identity-resolution`** · **Role:** admin<br>Answers an identity review (below) |
| **`GET /api/v1/interfaces/{interface_uuid}/annotation`** · **Role:** viewer<br>The annotation: `interest` (the mark, or `null`), `keyword_interest` (what its description gives), `rule_interest` (what the policy rules give, as the collector last stored it, E.52), `effective_interest` (the tier that counts), `keyword` (the keyword of the Keywords page that gives the tier when no mark does, or `null`), sticky, WAN, `not_wan_circuit` (the mark "not a WAN circuit"), `on_wan_page`, the circuit (as above), `capacity_override_bps`, comment, vakr `tags` apart from `description_tags`, `classified`, owner, `version` |
| **`PATCH /api/v1/interfaces/{interface_uuid}/annotation`** · **Role:** admin; operator for `comment` and `tags`<br>`{"version": N, ...}` with the fields that change. An operator's body with any other field is refused whole with 403, naming the field (E.56); `interest` is `high`, `primary`, `secondary`, `ignored` (refused for an interface with a circuit), or `null` for not marked; `high_priority` `true` means `high`, and `false` moves `high` to `primary` (META-011). Circuit rates are numbers in Mb/s with at most two decimals, such as `1.54`; `null` clears a field |
| **`GET /api/v1/keywords`** · **Role:** admin<br>Every description keyword in force, in the order they apply: `source` (`packaged`, `config` or `database`), `text`, `match` (`word`, `contains`, `pattern`), `match_case`, `interest`, `tag`, `wan_circuit`, `sticky`, `matches` (interfaces it matches now), and for the database's an `id` and a `version` (E.48) |
| **`POST /api/v1/keywords`** · **Role:** admin<br>Add a keyword: `text`, `match`, `match_case` (word and contains), `interest` (`primary`, `secondary`, `ignored` or `null`), `tag`, `wan_circuit`, `sticky`; at least a tier, a tag or `wan_circuit`. 201 with the keyword and `changed`, the interfaces it moved at once; the keyword's `matches` is `null` there, so read the list for the counts. A bad or unsafe pattern is 422 at `text`; a taken text is 409 |
| **`PATCH /api/v1/keywords/{keyword_uuid}`** · **Role:** admin<br>Change a keyword of the database: the whole keyword and its `version` (409 on a stale one) |
| **`DELETE /api/v1/keywords/{keyword_uuid}`** · **Role:** admin<br>Remove a keyword of the database; the answer says how many interfaces moved |
| **`POST /api/v1/keywords/try`** · **Role:** admin<br>`{"keyword": {...}, "description": "..."}`: what the keyword matches in the description (512 characters at most), as `matched` and `found`; stores nothing |
| **`POST /api/v1/interfaces/tags`** · **Role:** admin<br>`{"interfaces": [...], "add": [...], "remove": [...]}`: vakr tags on 1 to 500 interfaces, all or nothing; answers `changed` and `unchanged` |
| **`POST /api/v1/devices/{device_uuid}/interfaces/order`** · **Role:** operator<br>`{"interfaces": {"<uuid>": 10, "<uuid>": null}}`: a number from 0 to 1,000,000 that orders each interface inside its tier, lower first, after sticky and WAN circuits; `null` clears it. 1 to 1,000 interfaces of the device, all or nothing. An interface that `inventory.toml` governs is refused with 409 `managed_by_file` by `interfaces[n]`, counting from 0 in the request's order. A request that names an interface twice is refused with 422, naming it, before anything is saved. Each row of a device's interface list carries its `display_rank`. `"seen": {"<uuid>": 10, "<uuid>": null}` names the numbers that your page showed: where a stored number differs, nothing changes, and the answer is 409 `conflict` naming each such interface (E.56). Answers `changed` and `unchanged` (E.49, E.50) |
| **`POST /api/v1/devices/{device_uuid}/interfaces/tier`** · **Role:** admin<br>`{"interfaces": [...], "tier": "ignored"}`: one tier (`high`, `primary`, `secondary` or `ignored`) on 1 to 1,000 interfaces of the device, all or nothing; `"tier": null` takes Ignore away, back to the tier a description's keyword gives, then a policy rule's, else Other. An interface that `inventory.toml` governs is refused with 409 `managed_by_file`, and one with a circuit that the change would ignore with 422, each by `interfaces[n]`. Answers `changed` and `unchanged` (E.45) |
| **`POST /api/v1/devices/{device_uuid}/rediscovery`** · **Role:** operator<br>A manual rediscovery (below): 202 with the queued operation and `Location`, or 200 with the one already queued or running; 409 `refused` with the reason |
| **`POST /api/v1/devices/rediscovery`** · **Role:** operator<br>**Discover now** for 1 to 500 devices, all or none (below): 202 with the new operations and those already waiting, 200 when every device already waited; 422 naming each refused device |
| **`GET /api/v1/operations`** · **Role:** viewer<br>Admin operations newest first; `device`, `state` (repeatable), `kind`; paged. With `id` (repeatable, at most 100): these operations alone, in that order on one page; the other parameters then do not count |
| **`GET /api/v1/operations/{operation_uuid}`** · **Role:** viewer<br>One operation: state, requester, times, collector, and the result or the reason |
| **`POST /api/v1/devices/check`** · **Role:** operator<br>**Check now** for 1 to 100 devices, all or none (below): one ping and one SNMP read from every collector, or from the one that `collector` names (its name, position or UUID); 202, 200 and 422 as for `/devices/rediscovery`. A peer takes it too |
| **`POST /api/v1/operations/{operation_uuid}/cancel`** · **Role:** operator<br>Cancels a rediscovery that is still queued (below): 200 with it, now `cancelled`; 409 naming its state when it runs or has ended |
| **`GET /api/v1/identity-reviews`** · **Role:** viewer<br>Open reviews with candidates, oldest first; `device`; paged |
| **`GET /api/v1/sites`, `/regions`, `/tags`, `/groups`** · **Role:** viewer<br>Name-ordered pages; their UUIDs are the `site`, `region`, `tag`, `group` filters. Every site and region is listed, with `retired`. `/sites` takes `region` |
| **`GET /api/v1/sites/{site_uuid}`** · **Role:** viewer<br>The site's editable record: the `[[sites]]` fields, `retired`, `devices` (how many devices name it, retired ones included), `managed_by`, `managed_by_source`, `editable`, `version` |
| **`POST /api/v1/sites`** · **Role:** admin<br>Add a site (below): 201 with the record; 422 naming each field |
| **`PATCH /api/v1/sites/{site_uuid}`** · **Role:** admin<br>`{"version": N, ...}` with the fields that change, `null` to clear one; `"retired": false` restores a retired site; 409 `managed_by_file`, `conflict`, or `refused` |
| **`DELETE /api/v1/sites/{site_uuid}`** · **Role:** admin<br>Retire the site (the soft delete): 200 with the retired record; optional `version`; 409 `refused` while any device names it |
| **`GET /api/v1/regions/{region_uuid}`** · **Role:** viewer<br>The region's editable record: the fields of the list, and `changes` and `warnings`, which are empty for a read |
| **`POST /api/v1/regions`, `PATCH` and `DELETE /api/v1/regions/{region_uuid}`** · **Role:** admin<br>Add, change, retire or restore a region (below) |
| **`GET /api/v1/collectors`** · **Role:** viewer<br>Each polling position in use with its latest health report and spool level; paged. A retired one is not in it |
| **`GET /api/v1/collectors/{collector_uuid}/health`** · **Role:** viewer<br>One collector |
| **`GET /api/v1/collectors/records`** · **Role:** admin<br>Every collector, the retired ones last: `name`, `position`, `version`, `own` (this node's), `standing` (`polls`, `silent`, `waits` for its first report, `late` when that did not come within a day, `retired`, `unknown`) with `since`, `reports` (it still runs), how many devices it polls: `devices_on`, `devices_ping`, `devices_off`, and `starts`, what a new device gets |
| **`POST /api/v1/collectors/{collector_uuid}/retire`, `/restore`** · **Role:** admin<br>[Retire](two-positions.md#retiring-a-collector) a collector that is gone for good, or bring it back. The body is `{"version": N}`. 200 with the new `name` and `version`, and `notes`: what the change did besides, and what is left to do. 409 `conflict` for a stale version, or `refused` with the reason and what to do first |
| **`POST /api/v1/collectors/{collector_uuid}/start`** · **Role:** admin<br>Set what a device gets from a collector when it is added later: `{"version": N, "mode": "on"}`, or `ping` or `off`. The devices of today keep what they have. Answers as `/retire`. No endpoint adds a collector, because that prints a token: [`vakr collector add`](two-positions.md#setting-up-the-primary) |
| **`GET /api/v1/rankings/utilization`** · **Role:** viewer<br>Top N by the higher directional p95 utilization: `window` (`15m`, `1h`, `6h`, `24h`), `limit` (1 to 100), `collector`, and the interface filters; with the capacity in each direction (`in_capacity_bps`, `in_capacity_source`, `out_capacity_bps`, `out_capacity_source`), coverage and excluded interfaces |
| **`GET /api/v1/rankings/errors`** · **Role:** viewer<br>Top N by valid error deltas, with errors per million packets when known. `in_discards` and `out_discards` are the packets dropped in the window, `null` without a count, and `discards_reason` says why (`not supported`, `not measured`); they never change the rank |
| **`GET /api/v1/high-priority`** · **Role:** viewer<br>The High priority interfaces in list order; paged |
| **`GET /api/v1/wan-circuits`** · **Role:** viewer<br>WAN circuits with carrier, circuit, capacity; `sort` as for the interfaces, `name` by default, `utilization` for the fullest first, and `attention_utilization` for the circuits that are down, then those whose device gives no answer, and then the fullest; interface filters; paged (500 per page by default) |
| **`GET /api/v1/search?q=`** · **Role:** viewer<br>Plain substring search over devices, interfaces, regions, sites, carriers, circuits (by the carrier's ID and your own), tags, groups; a device's or an interface's UUID matches only whole; `per_kind` (1 to 500, default 50). Interface hits carry `interface_id`. `retired` says that a hit's record is retired; `totals` counts every match of each kind. `partial` is true when vakr holds more records than a search reads: the totals then count only what was read |
| **`GET /api/v1/exports/interfaces/{interface_uuid}/history/{kind}`** · **Role:** viewer<br>The graph as a CSV or JSON file (`format`); same parameters as the graph |
| **`GET /api/v1/exports/devices/{device_uuid}/history/reachability`** · **Role:** viewer<br>Latency and loss as a file |
| **`GET /api/v1/exports/rankings/{utilization\|errors}`** · **Role:** viewer<br>A ranking as a file |
| **`GET /api/v1/replication/metadata/state`** · **Role:** replication token<br>The replicated metadata's schema version, digest, and row counts, and this node's role, position, and newest promotion (`{at, fork_at}` or `null`, E.39) (MPOS-003) |
| **`GET /api/v1/replication/metadata?kind=&cursor=&limit=`** · **Role:** replication token<br>One page (1 to 1,000 rows) of one replicated table, `kind`, in key order; pages carry password hashes, so nothing else may read them |
| **`GET /api/v1/replication/observations/state`** · **Role:** replication token<br>This node's role, position, and newest promotion, and each of its own collectors with the oldest and newest sequence number its replication log holds (MPOS-004). `walks` lists `[device, time]` for each discovery that this node keeps for the primary (MPOS-010) |
| **`POST /api/v1/replication/operations`** · **Role:** replication token<br>The other node asks for this node's part of a check: `kind`, 1 to 100 `devices`, `requested_by`, and the `collector` that is meant, if one is. 202 with `operations` and `refused`. A peer also takes `rediscovery`, for a device that the primary does not read |
| **`GET /api/v1/replication/operations?id=`** · **Role:** replication token<br>How those operations stand; `id` is repeatable |
| **`GET /api/v1/replication/observations?collector=&after=&limit=&discards=`** · **Role:** replication token<br>Up to 10,000 of a local collector's observations logged after `after`, oldest first, as checksummed envelopes, and at most 6 MiB; `next_after`, `has_more`, `oldest_seq`, `newest_seq`, and `missing` (observations retention removed before they were asked for). `discards=true` adds the dropped packets, which a partner on an older release cannot read; `observations/state` says `"discards": true` when a node takes it. Another node's collector is 404 |
| **`GET /api/v1/replication/walks/{device_uuid}`** · **Role:** replication token<br>This node's newest discovery of a device that the primary does not read, with its hardware and a checksum ([two positions](two-positions.md#a-device-that-one-collector-reads)). 404 when this node keeps none (MPOS-010) |
| **`GET /api/v1/dashboards`** · **Role:** viewer<br>Custom pages by name (name, description, section count, refresh, last change, version, `about`); paged. A page that this release can't read has the reason in `problem`, and no count |
| **`POST /api/v1/dashboards`** · **Role:** operator<br>`{"name", "description", "refresh_s", "about", "widgets": [...]}`: 201 with the definition; 409 for a taken name; 422 naming the field (such as `widgets[1].criteria.site_id`) for a bound or a record that does not exist |
| **`GET /api/v1/dashboards/templates/{page}`** · **Role:** viewer<br>A standard page (`overview`, `device`, or `site` with `site`) with every section, as the body to `POST` for a copy, under a name that is free ([E.61](../../tool-blueprint.md#e61-custom-pages)) |
| **`GET /api/v1/dashboards/choices`** · **Role:** viewer<br>The terms that fit the text `q` (devices, sites, regions, organizations, tags, groups, kinds, a pattern), each with the number of devices that it covers; `limit` 1 to 50. A whole name comes first, and the text as the start of a name last |
| **`GET /api/v1/dashboards/{dashboard_uuid}/sections/{number}`** · **Role:** viewer<br>One section of a page alone, from any row, graph, site or device on (`offset`): its next page. `number` counts from 0; `version` is the version of the page that you show, and a stale one is 409 |
| **`POST /api/v1/dashboards/preview`** · **Role:** viewer<br>The answer of `view` for a body that is not saved, after the checks of a save; it stores nothing |
| **`GET /api/v1/dashboards/{dashboard_uuid}`** · **Role:** viewer<br>The definition: widgets in the [dashboards](dashboards.md#the-widget-format) JSON, `version`, who changed it last |
| **`PATCH /api/v1/dashboards/{dashboard_uuid}`** · **Role:** operator<br>`{"version": N, ...}` with the fields that change; 409 `conflict` when someone saved since version N (reload and apply the change again) |
| **`DELETE /api/v1/dashboards/{dashboard_uuid}`** · **Role:** operator<br>204; kiosk displays showing it say so at their next refresh |
| **`GET /api/v1/dashboards/{dashboard_uuid}/view`** · **Role:** viewer<br>Every section worked out with current values from one position (`collector`), in one bounded answer. Tables carry their rows with `total` and `more`. Graphs and plots carry what to read: devices, interfaces, sites, and collectors. `device` opens a page for any device, and the answer names the `previous` and the `next` device. `collectors` says which positions give data. A section's `collector_id` is the one position that each interface is read from, and `null` when nobody chose one: ask for its graphs without `collector` then. A selection names its devices, and each term of its choice with today's name (`terms`). For the drawings `squares` and `strips`, each device has its `status`, merged over the positions. For `squares`, and for the kind `attention` drawn as `names`, `board` has the sites of these devices, as `GET /api/v1/site-summaries` has them. For `strips`, a device also has `status_since`, `kind`, `site_name` and `region`. `latency` counts what stands out, and `as_usual` the devices that were compared and are well; `latency_each` has the counts for each collector |

**Graph parameters.** `range` is a preset: `1h`, `6h`, `24h` (the default), `7d`, `30d`, `90d`, or `400d`. Or give `start` and `end` in ISO 8601 with a timezone; a custom range is 1 minute to 400 days and may end at most 5 minutes in the future. `source` is `auto` (the default: rollups beyond 30 days), `native`, or `rollup`. Rollups go as far as the newest one, and native samples follow to the end of the window in the same steps; `resolutions` of a series says where each begins. `max_points` is 1 to 1,200 per series. `collector` asks for one position. A range out of bounds is refused with 422; nothing is silently widened (API-006). Each series says what it rests on: `resolutions` (the source and bucket width of each part of the window), `gaps`, `markers` (restart, discontinuity, baseline, partial, collector, over capacity, gap), and `truncated`. `window.timezone` is the master time zone and `window.site_timezone` the subject's site zone. The [query services guide](../architecture/queries.md) explains the source choice and the markers.

**Exports** answer `Content-Disposition: attachment`. CSV has one row per point with `time_utc`, the position, the value, its unit, source, bucket width, the master time zone, and flags; a missing value is an empty cell. The file name carries the window in the master time zone with its offset, such as `20261019T230000-0400`. An export over 20,000 rows or 4 MiB is refused with 422 (API-012). Exports are synchronous within those bounds.

**Identity resolution.** When discovery cannot tell which existing interface a row is, it opens a review ([inventory](inventory.md)). An admin answers it with `POST /api/v1/interfaces/{interface_uuid}/identity-resolution` and `{"review_id": "...", "decision": "map"}` (the row is this interface; its history continues) or `"decision": "new"` (the row is a different interface and gets its own identity; the interface in the path must be on the review's device). It is the same decision as `vakr interface review map|new`: one transaction updates identities, closes the review, writes identity history and an audit record that name the admin. A closed review or an interface on another device is 409.

**Adding and changing devices.** `POST /api/v1/devices` takes the keys of a `[[devices]]` table ([inventory](inventory.md#adding-devices-by-hand-the-web-ui-the-api-and-vakr-device)): `name` and `address` (required), `site` (a site in use, by its name, code, path, or UUID), `credential` (a credential name, never a secret), `tags`, `groups`, `comment`, `admin_state` (`enabled`, `maintenance`, `disabled`), `interval` and `discovery_interval` (durations such as `"120s"`), `reachability`, and `address_family`. The checks are those of `vakr inventory apply`: bounds, target guardrails, the site, the credential name, and no name or polled address another device already has. A refusal is 422 with one entry per field, such as `body.address`; a device without a credential is created with a warning. The device is API-managed, and collectors discover it within a minute. A change to a device `inventory.toml` manages is 409 `managed_by_file`, naming the file in `message` and each field you tried to change in `fields`; a field sent with its current value is no change. `DELETE` retires the device; a `PATCH` with `"admin_state": "enabled"` restores it. Each change is audited with the admin's name and the request ID.

```console
$ curl -s --unix-socket /run/vakr/api.sock -X POST http://localhost/api/v1/devices \
    -H 'Content-Type: application/json' \
    -d '{"name": "edge9.example.net", "address": "192.0.2.9", "credential": "network-v2c", "tags": ["wan"]}'
```

**Regions and sites in answers.** A region is `id`, `name`, `code`, `path` (the names from the top region down, such as `Americas > Central`), `parent`, `description`, `retired`, `sites` and `regions` (how many in use are directly inside it), `managed_by`, `managed_by_source`, `editable`, and `version`. A site's `region` and a region's `parent` are `{"id", "name", "path"}`, or `null` for none. A request body names a region in text instead. Two sites in different regions may have one name. So a device row has `region` beside `site`, and an interface's `ref` has `region` (the path, or `null`) beside `site`. The ranking exports have a `region` column. A site with no code has `"code": null`.

**The region filter.** `region=<uuid>` takes in every region inside that region. An interface's region is that of its own site, else its device's. With `site` as well, both must match. An unknown UUID gives an empty list, as for a site. The lists of sites, devices, interfaces and WAN circuits take it, and both rankings with their export (META-014). The same lists, but for sites, and the rankings with their export take `operator` and `circuit_hid` (META-016). An operator's label is compared whole, and capitals don't count. The device list's answer has `operators`, the labels to choose from.

**Adding and changing sites.** `POST /api/v1/sites` takes the keys of a `[[sites]]` table ([inventory](inventory.md#adding-and-changing-sites-by-hand)): `name` (required, unique in its region, retired sites included), `code` (optional; unique among all sites without regard to case), `region` (an existing region, by its name, code, path, or UUID), `time_zone` (an IANA name), and `description` (at most 4,096 characters). A refusal is 422 with one entry per field. The site is API-managed. A change to a site `inventory.toml` manages is 409 `managed_by_file`. `DELETE` retires the site, the soft delete: it keeps its name, and no device may name it until a `PATCH` with `"retired": false` restores it. While any device names the site, retired devices included, `DELETE` answers 409 `refused` with the count; move them first with `POST /api/v1/devices/move`. A rename of a site that devices in `inventory.toml` name is saved with a warning, because the file names sites by name. Each change is audited (`site.create`, `site.update`, `site.retire`) with the admin's name and the request ID.

**Adding and changing regions.** `POST /api/v1/regions` takes `name` (required, unique in its parent without regard to case, retired regions included), `code` (optional, at most 40 characters), `parent` (the region it is inside, by name, code, path, or UUID), and `description`. A new name can't hold `>`, which separates the names in a path such as `Americas > Central`. `PATCH /api/v1/regions/{uuid}` changes or moves a region and carries its `version`. A move that would put a region inside itself, or nest regions more than 16 deep, is 422 at `parent`. `DELETE` retires the region, the soft delete. While it holds a site or a region in use, `DELETE` answers 409 `refused` with the counts. A `PATCH` with `"retired": false` restores it, once the region around it is in use. A region that `inventory.toml` manages is 409 `managed_by_file`. Each change is audited (`region.create`, `region.update`, `region.retire`). vakr holds at most 1,000 regions.

**Records from hirdir** ([E.43](../../tool-blueprint.md#e43-inventory-from-hirdir-adr-037-part-2)). They are empty in a vakr that works alone. [A pull from hirdir](inventory.md#taking-the-inventory-from-hirdir) fills them.

- Every answer gives vakr's own `id`. A device, a site and a region also have `hid`, their key in hirdir, and a circuit has `circuit_hid` and `carrier_hid`. Nobody can type a key.
- A device's record adds `hostname`, `fqdn`, `operator_hid`, `operator` and `form` from hirdir.
- `admin_state` is the state that counts: the stricter of `own_admin_state`, which an edit sets, and `source_admin_state`, which hirdir gives. An edit of `admin_state` that has no effect yet is saved, and the answer has a warning.
- `closed_fields` lists the fields that hirdir decides, such as a device's `name`. A change to one of them is 409 `managed_by_file`, and the message names hirdir. The other fields stay open. `editable` is false only when a file manages the whole record.
- With hirdir as the inventory source, a `POST` of a device, a site or a region is 409 `refused`, because hirdir adds them. `GET /api/v1/auth/session` then has `inventory_source`: its `name`, and `pages`, the address of each kind of record's page in hirdir, to which you add the record's `hid`. A device's kind is its `form`. A device in a list has `source`, which is `hirdir` when hirdir manages it, and `form`.
- `circuit_type` can be a type that your team added to hirdir's list. A type sent to vakr still comes from vakr's list.

**Moving, setting the state or a collector of, and retiring many devices.** `POST /api/v1/devices/move`, `POST /api/v1/devices/state`, `POST /api/v1/devices/collector` and `POST /api/v1/devices/retire` take 1 to 500 distinct device UUIDs and change all of them or none. A state change gives each device `admin_state`: `enabled` (Active), `maintenance`, `ping` (ICMP alone) or `disabled`; `retired` is refused with 422, because retiring has its own endpoint ([device states](inventory.md#device-states)). A move gives each device the site that `site` names by its name, code, path, or UUID, which must be in use, or no site with `null`; retired devices may be moved. Each device is checked as its own `PATCH` would be, and a problem is named by its position, such as `body.devices[2].credential`. In a move or a retirement, a device that `inventory.toml` or hirdir manages refuses the whole change with 409 `managed_by_file` and `body.devices[n]`. A state change takes every device: vakr's own state is a running status (ADR-040). A change of a collector gives one collector one mode, and leaves the others. Only a device of `inventory.toml` refuses it. None carries a version: a move, a state change or a change of a collector touches one field, and retiring is the same however often it is done. Each device that changes gets its own audit event (`device.update` or `device.retire`).

**Manual rediscovery.** `POST /api/v1/devices/{device_uuid}/rediscovery` (no body) answers at once and never waits for SNMP (DISC-010): 202 with an operation in state `queued` and `Location: /api/v1/operations/{id}`. Follow that address: `running` once a collector claimed it, then `succeeded` with `result` (`interfaces`, `new`, `renumbered`, `missing`, `reviews_opened`, `capability_changes`, `partial`, `duration_ms`), or `failed`, `expired` or `cancelled` with `error`. A request for a device that already has one queued or running answers 200 with that operation. A device no collector would discover (disabled, retired, in the Ping state, no SNMP credential, `icmp_only`) and a full queue (1,000 active operations) answer 409 `refused` with the reason. Each request is audited with the caller's name; the bounds are in Appendix E.32 of the blueprint. `vakr inventory rediscover` does the same on the node ([inventory](inventory.md#rediscovering-a-device-now)). `POST /api/v1/operations/{operation_uuid}/cancel` (operator or admin) takes back a rediscovery that is still `queued`: 200 with the operation, now `cancelled`, and `error` "by" the caller; 409 `refused`, naming the state, when it runs or has ended (a running discovery is never stopped); 404 for an unknown one. Each cancel is audited as `device.rediscover.cancel`.

**Discover now for many devices.** `POST /api/v1/devices/rediscovery` takes `{"devices": [UUID, ...]}`, 1 to 500 devices; a repeated device counts once. It is all or none. When any device is unknown or no collector would discover it, nothing is queued, and the answer is 422 `invalid_request` with one entry in `fields` for each refused device: `body.devices[n]`, where `n` is its place in the list, and the reason, as for `POST /api/v1/devices/state`. Otherwise the answer comes at once: 202 with `queued`, the new operations, and `waiting`, the operations that were already queued or running; 200 when every device already had one. Each device gets its own operation, so `GET /api/v1/operations` and the device page follow it. One audit event records the request, with the count. A full queue answers 409 `refused`. The collector still runs `discovery_concurrency` (2) at once; a queued operation expires only after an hour in which no collector claimed any operation (Appendix E.48).

**Check now.** `POST /api/v1/devices/check` takes `{"devices": [UUID, ...], "collector": null}`. Each collector, or the one that you name, sends one ping and one SNMP read. Where the first ping gets no answer, it sends up to two more. It works for every device but a retired one, whatever polls it, and it changes nothing. The answer comes at once, as for **Discover now**, and you follow each operation. A check ends `succeeded` with `answer`, a list with one entry for each collector that was asked:

- `collector_id`, `position`, and `asked_at`;
- `ping`: `sent`, and `rtt_us` or `error`;
- `snmp`: `rtt_us` with `name`, `description`, `uptime_ticks` and `object_id`, or `error`;
- `error`, in place of both, where the collector itself gave no answer, such as "the other node can't be reached". That says nothing of the device.

With both collectors it takes about 5 to 15 s. A check that no collector takes within 2 minutes ends `expired`. `GET /api/v1/operations?kind=check` lists checks alone. To follow the checks of one request, name them: `GET /api/v1/operations?id=...&id=...`. Among the newest ones they can be missing, because other people and the other node ask for checks too. `vakr device check` does the same on the node ([inventory](inventory.md#checking-a-device-now)).

### Adding many devices at once

`POST /api/v1/devices/batch` takes `devices`, a list of 1 to 500 `{"name": ..., "address": ...}`, and the fields every device gets: `site`, `credential`, `tags`, `groups`, `comment`, `admin_state` (vakr's own state), `interval` and `reachability`, as in `POST /api/v1/devices` ([E.45](../../tool-blueprint.md#e45-device-state-interfaces-bulk-add-and-the-health-page)). The checks are those of `vakr inventory import`, and a name in use is a problem, never an update.

- With `"check_only": true` it adds nothing and answers 200: `devices` (each line's `name`, `address`, and `id` `null`), `problems` and `warnings`. A line's problem is at `body.devices[n].<field>`; a shared field's is once at `body.<field>`, such as `body.site`.
- Without it, it adds every device in one change and answers 201 with `added` and each new `id` in line order, or adds none and answers 422 naming each problem the same way.

The devices are API-managed (`api:import`). Each gets an `inventory.import.device.create` audit event with the admin's name, and the list one `inventory.import` event. With hirdir as the source the answer is 409 `refused`. The body also stays within `api.max_body_bytes`.

```json
{"check_only": true, "site": "dal1", "credential": "network-v2c", "tags": ["lab"],
 "devices": [{"name": "core-1.example.net", "address": "192.0.2.1"},
             {"name": "edge-2.example.net", "address": "2001:db8::2"}]}
```

## Not in this release

These parts of the blueprint's API (section 14) come in later releases: inventory imports, policies, dashboard publication (`POST /dashboards/{uuid}/publish`), events, asynchronous exports (`/exports/{operation_uuid}`), the server-sent event stream, and public dashboards (`/public/v1`).

## OpenAPI document

The machine-readable description of every endpoint, parameter, and answer is checked in as [`docs/api/openapi.json`](../api/openapi.json) (OpenAPI 3.1, API-008). It is generated from the code; a test fails when it is out of date, so it always matches the release. The running API serves the same document at `GET /api/v1/openapi.json`. Interactive documentation pages are not served, because they would load scripts from a CDN (UI-012); open the file in any OpenAPI viewer instead.

```console
$ vakr api openapi > openapi.json                     # print it
$ make openapi                                       # developers: regenerate docs/api/openapi.json
```

`info.version` in the document is the API version, `1`, not the vakr release.

## Health and monitoring the API

- `GET /api/v1/health/live` says the process answers. Use it for liveness probes.
- `GET /api/v1/health/ready` says whether the API can serve: 200 `ready`, 200 `degraded` (telemetry unavailable, so graphs are empty but inventory works), or 503 `not_ready` (metadata unavailable).
- `vakr check health` and `vakr doctor` include an `api` check that asks `health/ready` over the socket. It is OK when the API is ready, and also when it is not installed or not running (the unit ships disabled). The [`services` check](install.md#monitoring-vakr-with-checkmk-or-nagios) reports an API that failed. The `api` check is CRITICAL when the socket exists but nothing answers within 2 seconds, or the API is not ready, and UNKNOWN when the caller may not use the socket. Run it as root or as a member of `vakr`. The API never runs this check itself.
- `GET /api/v1/metrics` answers the API's own figures (requests by route group, durations, connections, event-loop lag) beside the collector's and the databases', for Prometheus and compatible scrapers. See [self-metrics](metrics.md).

## Limits

| Limit | Value |
|---|---|
| Request body | `api.max_body_bytes` (64 KiB); 128 KiB for a change of the order of interfaces (E.56) |
| Request head (request line and headers) | 16 KiB |
| Time to send the request (head and body) | 10 s from the connection's start, or from the last answer on a kept-open connection; then the connection is closed with no answer. |
| Connections plus requests in progress | 100 on TCP, 32 on the socket; more get 503 |
| Idle keep-alive | 5 s |
| Page size | 1 to 500, default 100 |
| Points per series | 1 to 1,200 |
| Graph range | 1 minute to 400 days |
| Ranking window and rows | 15 minutes to 24 hours; 1 to 100 rows |
| Search text | 256 characters, plain text |
| Export | 20,000 rows and 4 MiB |
| Expired sessions purged | every 5 minutes, at most 5,000 rows per table per pass |

All of them are in [Appendix E.30](../../tool-blueprint.md#e30-api-service-m4) with their reasons, except the time to send the request head: it is in [Appendix E.48](../../tool-blueprint.md#e48-discover-now-keywords-on-a-page-and-header-time-limits). The options are in the [configuration reference](configuration.md) under `[api]`.

## Examples

On the node, as root or a member of `vakr-view` or `vakr`, over the socket:

```console
$ curl -s --unix-socket /run/vakr/api.sock http://localhost/api/v1/health/ready
{"status":"ready","checks":[{"name":"metadata","status":"ok",...}],...}
$ curl -s --unix-socket /run/vakr/api.sock 'http://localhost/api/v1/devices?bucket=attention&limit=20'
$ curl -s --unix-socket /run/vakr/api.sock \
    'http://localhost/api/v1/interfaces/0190a3c4-0000-7000-8000-00000000002a/history/traffic?range=7d'
$ curl -s --unix-socket /run/vakr/api.sock -o top.csv \
    'http://localhost/api/v1/exports/rankings/utilization?window=1h&limit=25'
```

Through the reverse proxy, signing in with a cookie jar and sending the CSRF token on a change (`jq` reads the token from the JSON answer):

```console
$ read -rs PW
$ curl -s -c jar -H 'Content-Type: application/json' \
    --data-binary @- https://vakr.example.net/api/v1/auth/login <<EOF
{"username": "alice", "password": "$PW"}
EOF
$ token=$(curl -s -b jar https://vakr.example.net/api/v1/auth/session | jq -r .csrf_token)
$ curl -s -b jar -H "X-CSRF-Token: $token" -H 'Content-Type: application/json' \
    -d '{"review_id": "0190a3c4-0000-7000-8000-000000000301", "decision": "map"}' \
    https://vakr.example.net/api/v1/interfaces/0190a3c4-0000-7000-8000-00000000002a/identity-resolution
$ curl -s -b jar -H "X-CSRF-Token: $token" -X POST https://vakr.example.net/api/v1/auth/logout
```

The password goes in on standard input, so it does not appear in the process list or shell history.

A program that is not a browser reads with a kiosk token ([kiosk displays](kiosk.md)) as a bearer token:

```console
$ curl -s -H "Authorization: Bearer $KIOSK_TOKEN" https://vakr.example.net/api/v1/overview
```
