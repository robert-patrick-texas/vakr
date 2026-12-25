# vakr — Network Performance Monitoring Platform
## Consolidated Software Requirements, Architecture, UX, Test, and AI Development Blueprint

**Product name:** vakr (Old Norse *vakr*: wakeful, alert, vigilant)  
**Package, CLI, service, and path name:** `vakr`  
**Document version:** 1.1-draft  
**Document date:** 2026-10-19  
**Status:** Implementation baseline  
**MVP design point:** 100 devices / ~1,600 active interfaces / one or two collection positions (section 27)  
**Primary enterprise design point:** 4,000 devices / 100,000 monitored interfaces / 60-second default interval

### Revision history

| Version | Date | Summary |
|---|---|---|
| 1.0-draft | 2026-09-20 | Consolidated baseline under the working name `netperfmon`. |
| 1.1-draft | 2026-10-19 | Renamed to `vakr`; owner decisions recorded (license, name, MVP scope, positions, retention, packaging); added the MVP definition (section 27), delivery and lifecycle tooling (section 28), portable scaffolding rules (section 29), and default values and decision tables (Appendix E); corrected inconsistencies listed in section 22.1. |

---

## Table of contents

1. [Purpose and instructions](#1-purpose-and-instructions-to-the-implementation-agent)
2. [Mission, boundaries, and outcomes](#2-mission-product-boundaries-and-outcomes)
3. [Stakeholders and roles](#3-stakeholders-roles-and-authorization-model)
4. [Scale and invariants](#4-scale-service-levels-and-quality-invariants)
5. [Deployment profiles and database abstraction](#5-deployment-profiles-and-database-abstraction)
6. [System architecture](#6-system-architecture)
7. [Canonical domain model](#7-canonical-domain-model)
8. [Consolidated functional requirements](#8-consolidated-functional-requirements)
9. [Collection behavior and algorithms](#9-collection-behavior-and-algorithms)
10. [Telemetry schemas and retention](#10-telemetry-schemas-and-retention-behavior)
11. [Configuration model](#11-configuration-model)
12. [Web UX specification](#12-web-information-architecture-and-ux-specification)
13. [Terminal UI specification](#13-terminal-ui-specification)
14. [API surface](#14-api-surface)
15. [Security architecture](#15-security-architecture-and-threat-controls)
16. [Operations, packaging, backup, and recovery](#16-operations-packaging-backup-and-recovery)
17. [Coding and teaching standards](#17-coding-maintainability-and-teaching-standards)
18. [Documentation requirements](#18-documentation-requirements)
19. [Required test plan](#19-required-test-plan-and-progress-gates)
20. [Vertical implementation roadmap](#20-vertical-implementation-roadmap)
21. [Component completion checklists](#21-component-completion-checklists)
22. [Overlooked or ambiguous areas](#22-previously-overlooked-or-ambiguous-areas-and-their-resolution)
23. [Simulator and performance harness](#23-network-simulator-and-performance-harness)
24. [Future Go component rules](#24-rules-for-a-future-go-component)
25. [AI implementation protocol](#25-ai-implementation-protocol)
26. [Project completion criteria](#26-project-completion-criteria)
27. [MVP definition](#27-mvp-definition)
28. [Delivery, update, and lifecycle tooling](#28-delivery-update-and-lifecycle-tooling)
29. [Portable scaffolding tools](#29-portable-scaffolding-tools)
- [Appendix E. Default values and decision tables](#appendix-e-default-values-and-decision-tables)

## 1. Purpose and instructions to the implementation agent

This document is the single consolidated implementation blueprint for an open-source, Linux-native network performance and reachability monitoring platform. It combines the prior retained design summary, the Software System Requirements and Architecture Specification (SSRAS), the AI development instructions, the additional database, terminal UI, web dashboard, and teaching requirements, and the engineering decisions needed to make the project buildable with minimal additional direction.

Source materials consolidated here:

- `NETWORK_PERFORMANCE_MONITORING_SSRAS.md` — product behavior and architecture baseline.
- `AI_DEVELOPMENT_INSTRUCTIONS.md` — implementation-agent workflow, coding, quality, security, and documentation rules.
- `AI-MRTG-SMOKE-SUMMARY.md` — retained design rationale and detailed operational semantics.
- The accompanying owner prompt — database abstraction, SQLite/TimescaleDB options, TUI, public/operations dashboards, sticky interfaces, and teaching-oriented source documentation.

An AI coding agent shall treat this document as authoritative unless a later approved Architecture Decision Record (ADR) explicitly changes it.

The implementation agent shall:

1. Build the product in the vertical phases defined in this document.
2. Cite applicable requirement IDs in issues, implementation plans, pull requests, tests, and documentation changes.
3. Implement a runnable, tested, documented vertical slice before starting a dependent slice.
4. Update the requirements traceability matrix in the same change that implements or changes a requirement.
5. Never silently resolve a contradiction. Record it as an ADR or issue, state the chosen behavior, and continue unaffected work.
6. Never weaken a mandatory requirement because it is difficult.
7. Prefer the smallest maintainable design that meets the stated behavior, performance, security, and teaching goals.
8. Keep network collection, domain logic, persistence, API, web, and terminal presentation separated by explicit interfaces.
9. Preserve existing behavior when modifying implemented code unless fixing a confirmed bug or applying an approved requirement/ADR change.
10. Report incomplete work honestly. A phase is not complete merely because its happy path works.

### 1.1 Authority and precedence

When requirements appear to conflict, use this order:

1. This consolidated blueprint and any later approved ADR.
2. Explicit requirement statements with IDs.
3. Security, durability, identity, and data-quality invariants.
4. Detailed architecture and UX sections.
5. Examples and non-normative recommendations.

Words have the following meanings:

- **Shall / must:** mandatory.
- **Should:** expected unless an ADR records a justified exception.
- **May:** optional.
- **Default:** initial behavior that administrators may override where the requirement permits.

### 1.2 Decisions adopted to remove ambiguity

The following decisions are part of this baseline:

| Topic | Adopted decision |
|---|---|
| Product name | `vakr` is the product name and is used for the Python package, CLI, service user/group, paths, and unit names (owner decision 2026-10-19; closes ADR-019). |
| Initial language | Python, latest stable release (3.15 at this revision), with `asyncio`. Go, latest stable release (1.27 at this revision), may be used for a component where measured performance requires it, under the rules in section 24. At the MVP scale Python is expected to suffice. |
| Toolchain currency | Use the latest stable Python, Go, `uv`, `ruff`, and `ty`, and the newest release of every dependency, however recently it was published. Stay behind only when a release fails vakr's tests, recorded as an exception that is revisited when the dependency publishes again. Each release checks when it is prepared and again when `tools/release` starts (TOOLS-001, TOOLS-002, TOOLS-004, TOOLS-005, ADR-036). |
| Version source | The project version lives only in the repository-root `VERSION` file. Every other consumer derives it (VER-001). |
| Compatibility policy | Breaking changes to configuration, API, CLI, and schemas are accepted until the project moves to third-party/enterprise readiness after MVP. Automated config upgrade and data migrations still apply so operators never re-enter settings by hand (ADR-031, CFGM-002). |
| Packaging | MVP ships as a `.deb` for Ubuntu 26.04 LTS. RHEL-family (AlmaLinux/Rocky/RHEL) `.rpm` packaging comes after MVP (PKG-001, PKG-006). |
| Documentation publishing | Every Markdown file is published as HTML to GitHub Pages using the portable `tools/md2html` converter (DOCPUB-001). |
| Web stack | FastAPI/Starlette serves JSON API v1 and a static SvelteKit app (Svelte 5, TypeScript) built at package time and served same-origin by `vakr-api`. uPlot is the default time-series chart, ECharts is loaded lazily for specialty visualizations, and TanStack Query, Table, and Virtual manage server data and large tables. All assets are local (ADR-035, superseding ADR-013's Jinja/HTMX layer). A framework change requires an ADR. |
| TUI stack | Textual, consuming the same application/query services as the API. |
| Metadata persistence | SQLite for Lite, Compact (MVP), and small/standalone use; PostgreSQL for Standard and Enterprise use. |
| Operational telemetry | SQLite for the Lite (lab/CI) and Compact (MVP production) profiles, TimescaleDB for the optional Standard profile, and ClickHouse for the Enterprise profile. |
| Enterprise authority | PostgreSQL owns metadata/control. ClickHouse owns operational observations, current-state projections, collector health, and rollups. |
| “TimeseriesDB” interpretation | The PostgreSQL add-on is TimescaleDB unless an ADR selects another PostgreSQL-compatible time-series extension. |
| Open-source license | Apache License 2.0 (owner decision 2026-10-19; closes ADR-018). |
| UI language | English only for v1; all user-facing strings shall be structured so later localization is possible. |
| Deployment style | Native Ubuntu 26.04 LTS with systemd, installed from the project `.deb`, is the production baseline. Containers may support development and CI but are not the only supported production method. |
| ICMP privilege | ICMP uses Linux unprivileged ICMP datagram sockets (`net.ipv4.ping_group_range`), so no vakr process needs `CAP_NET_RAW` by default. A collector-only raw-socket fallback is documented for hosts that cannot enable unprivileged ICMP (ADR-023). |
| Alerting integration | NetOps alerting stays in CheckMK/Nagios. vakr provides a Nagios-plugin-format self-health check (OPS-001) and does not alert on target state in the MVP. |
| Multi-tenancy | v1 is single-organization. Multi-tenancy is out of scope. |
| Alerting | A generalized alert/escalation engine is out of scope. External add-ons consume documented API/database state. |
| Public dashboards | Anonymous dashboards are explicit opt-in resources with a field allowlist and no navigation into authenticated inventory pages. |
| ICMP-gated SNMP | The source behavior remains the default. An opt-in `snmp_fallback` strategy is added for devices that filter ICMP; this does not change the default. |
| Interface pattern matching | Shell-style globs are the default. Regex is supported only with an explicit `re:` prefix, bounded input size, compile-time validation, and match time limits. |
| Source of configuration truth | Service/runtime settings and credentials are file-managed. Inventory, policies, sites, interface annotations, and dashboards may be file-managed or API-managed, with explicit ownership to prevent two writers. |
| File length | Production source files should remain at or below 300 physical lines, including docstrings and comments. Any exception requires a recorded justification and a decomposition review. |

### 1.3 Owner decisions that remain before public production release

These decisions do not block initial implementation because defaults are specified above, but the project owner shall confirm them before declaring v1 production-ready:

- ~~Final product name and public package/CLI naming.~~ Resolved 2026-10-19: `vakr`.
- ~~Final open-source license.~~ Resolved 2026-10-19: Apache-2.0.
- Whether anonymous dashboards may be internet-facing or are intended only for trusted internal networks. (Public dashboards are deferred past MVP.)
- Supported reference scale for the TimescaleDB profile. The Compact (SQLite) profile reference scale is the MVP workload in section 27.2; only the PostgreSQL + ClickHouse profile has the formal enterprise scale target.
- Whether the opt-in `snmp_fallback` reachability strategy is accepted as a core feature or retained as an extension. (Included as opt-in in the MVP.)
- Whether static PNG/SVG graph rendering is required for legacy integrations; interactive web graphs and data export are required, static image generation is not.
- Whether high availability for the API/web tier and database replication are v1 requirements; backup/recovery is required, active-active application HA is not. (The MVP's two-position design in section 27.5 gives collection resilience across partitions without database clustering.)

### 1.4 Owner decisions recorded 2026-10-19

| Topic | Decision |
|---|---|
| MVP scale | 100 Cisco IOS XE devices, split 80% routers / 20% switches; about 10 active interfaces per router and 40 per switch (about 1,600 active interfaces). |
| Interface classes | Each device has (a) a few High priority interfaces that everyone watches, (b) Primary interfaces — uplinks and primary-path transit, viewed often — and (c) other interfaces, viewed occasionally for one-off questions (META-011, Appendix E.42). |
| SNMP | SNMPv2c and SNMPv3 are in the MVP (E.50 #24, built in E.51). |
| Collection positions | One position is required; two (east and west, 55–70 ms RTT apart) are preferred, to show that collection continues for every reachable part of the network during a partition (section 27.5). |
| Retention | 30 days native plus 15-minute rollups through day 400, in the MVP. |
| Alerting | Not in MVP. NetOps alerts with CheckMK and Nagios. |
| Migration from MRTG/SmokePing | No history import. NetOps adds hosts manually and retires MRTG/SmokePing after a parallel run shows vakr is sufficient. |
| Repository | GitHub, public, Apache-2.0, with HTML documentation on GitHub Pages. |
| Delivery | Development happens on a separate host from production. Updates must be easy: an operator-invoked `vakr self-update` early in the roadmap, an optional systemd timer for automatic updates, and automatic merging of new config options (section 28). |
| Field data | When development needs data from production, first build a tool that collects it into one bundle, which the operator can encrypt and relay over HTTPS or scp (section 28.5). |
| Reuse | Scaffolding tools that sit outside the product core are built to be portable to other projects (section 29). |

---

## 2. Mission, product boundaries, and outcomes

### 2.1 Mission

Build a focused, open-source network performance and reachability monitoring platform that replaces the operational roles of MRTG and SmokePing while adding:

- automatic SNMP discovery;
- persistent device and interface identity;
- ICMP latency, jitter, packet-loss, and response-time history;
- interface traffic, packet, error, state, and capacity monitoring;
- policy-driven collection;
- modern web dashboards and graphs;
- a fast terminal UI for technical staff;
- durable, backend-abstracted storage;
- collector health and capacity diagnostics;
- a multi-poller-ready observation model; and
- a readable Python codebase suitable for teaching network monitoring and software engineering practices.

The product shall remain an operations-focused performance monitor, not a general-purpose Network Management System.

### 2.2 Primary operator outcomes

A successful implementation lets a network operator:

1. Add or import devices and credential references.
2. Discover system and interface inventory automatically.
3. See which devices are healthy, impaired, unreachable, administratively offline, or unknown.
4. Open a device and immediately see basic identity, uptime, reachability, SNMP status, comments, and current interface state.
5. Open an interface and see inbound/outbound bandwidth, utilization, packets, errors, state changes, and historical graphs without artificial reset spikes.
6. See SmokePing-like latency distribution, jitter, and packet loss over time.
7. Find high-priority and WAN circuit interfaces quickly.
8. Rank circuits by utilization and errors over a selected time window.
9. Browse by site, carrier, WAN role, tag, or group.
10. Use anonymous public dashboards that expose only explicitly approved information.
11. Use a terminal UI on the monitoring server when a browser is inconvenient.
12. Distinguish a device outage from SNMP failure, collector overload, collector outage, data staleness, and database failure.
13. Preserve telemetry through a time-series database outage while local durable spool capacity remains available.
14. Inspect documented APIs and read-only database views for future add-ons.

### 2.3 In-scope capabilities

- ICMPv4 and ICMPv6 reachability.
- Five-probe reachability groups with individual RTTs, packet loss, summary latency, and jitter.
- SNMPv2c and SNMPv3 discovery and polling.
- Standards-based system, IF-MIB, and IP-MIB collection.
- Interface state, octet, packet, error, capacity, addressing, and identity monitoring.
- Persistent interface identity across `ifIndex` changes.
- Interface lifecycle and monitoring policy.
- Sites, tags, groups, high-priority annotations, WAN/circuit annotations, carrier metadata, and sticky display ordering.
- Scheduling, bounded concurrency, capacity diagnostics, and opt-in adaptive polling.
- SQLite, PostgreSQL/TimescaleDB, and ClickHouse storage profiles behind repository interfaces.
- Durable telemetry spooling and idempotent replay.
- Web, API, TUI, CLI, health, and systemd integration.
- Retention and rollups.
- Built-in local authentication with admin and operator/user roles.
- Anonymous public dashboards with explicit publication controls.
- Multi-poller schema groundwork.
- Open-source developer, operator, and teaching documentation.

### 2.4 Explicit non-goals for core v1

The core shall not become responsible for:

- NetFlow, IPFIX, or sFlow;
- syslog collection or SIEM functions;
- SNMP trap management;
- configuration backup, configuration compliance, or configuration deployment;
- full network topology mapping;
- ticketing or ITSM;
- generic application, server, process, or synthetic transaction monitoring;
- vulnerability scanning;
- automated remediation;
- a general-purpose CMDB;
- a generalized alert, notification, escalation, or on-call engine;
- packet capture or deep packet inspection; or
- multi-tenant SaaS isolation.

The product may expose state and health derived directly from its own observations. External alerting processes may consume the API or supported read-only views.

### 2.5 Supported platforms

- Ubuntu Linux 26.04 LTS (amd64), installed from the project `.deb`.
- The latest stable Python release at build time (3.15 at this revision). The `.deb` bundles its own relocatable interpreter, so the host's system Python version does not matter (PKG-002).
- Modern Firefox, Chromium/Chrome, and Edge releases current at the time of a supported release.
- Accurate host time through NTP/chrony.
- After MVP: AlmaLinux, Rocky Linux, and RHEL (current major) via `.rpm` (PKG-006).

Other Linux distributions may work but are not release blockers unless explicitly added to the support matrix.

---

## 3. Stakeholders, roles, and authorization model

### 3.1 Human roles

| Role | Capabilities |
|---|---|
| Admin | Manage local users, API-managed devices and metadata, sites, tags/groups, policies, custom pages, public publication, interface annotations, credential references, manual rediscovery, migrations/maintenance actions exposed by the product, and audit review. |
| Operator | Everything a viewer can, and set a device's state on any device: Active, Maintenance, Ping or Disabled (ADR-040); set the number that orders an interface (E.49) and our order of a site's devices (E.60); change the comment and the tags of a device and of an interface (E.56); and make, change and delete custom pages (E.61). Not Retire, and no other configuration change. |
| Viewer | Read current and historical monitoring state, dashboards, graphs, inventory, collector health, and approved data exports. Nothing that changes anything. A kiosk display is a viewer (ADR-040). |
| Anonymous | Read only dashboards explicitly published as public and only through the public field/query allowlist. |

Authorization shall be enforced in application services and API handlers, not merely by hiding UI controls.

### 3.2 Machine roles

- **Collector:** monitoring host or logical observation point.
- **Worker:** polling process within a collector.
- **Ingest writer:** process or component that owns telemetry backend writes.
- **Metadata writer:** application role permitted to modify metadata/control data.
- **Read-only application role:** web/API query role.
- **Integration reader:** separately credentialed read-only API/database role for add-ons.
- **Migration role:** privileged role used only for controlled schema migrations.

### 3.3 Data ownership boundaries

- Metadata repositories own devices, interfaces, sites, tags, groups, policies, dashboards, users, sessions, credential references, audit records, and identity history.
- Telemetry repositories own immutable operational observations, latest/current projections, rollups, collection coverage, and collector health history.
- Credential providers own secret material. Metadata contains only references and non-secret descriptors.
- Presentation layers never issue SQL and never resolve network credentials.

---

## 4. Scale, service levels, and quality invariants

### 4.1 Enterprise design point

The formal enterprise acceptance workload is:

- 4,000 configured devices;
- 100,000 monitored interfaces;
- 60-second default interface polling;
- five ICMP probes per normal reachability cycle;
- 24-hour default rediscovery;
- mixed 60-, 120-, and 300-second device intervals in the same worker pool.

### 4.2 Required performance thresholds

At the reference workload:

- At least 99% of healthy-device polls begin within approximately plus or minus 5 seconds of their scheduled slot.
- No systematic scheduling drift occurs.
- No overlapping polls target the same device.
- Healthy-device poll completion is p95 under 15 seconds and p99 under 30 seconds.
- Normal completed-observation-to-query latency is under 10 seconds, with p95 under 15 seconds and p99 under 30 seconds.
- The platform exposes enough internal metrics to prove it is not operating at an unobservable saturation point.

### 4.3 Non-negotiable correctness invariants

1. Missing data is never represented as zero.
2. Collector overload is never reported as target downtime.
3. Collector outage is `UNKNOWN`/unobserved from that collector, not thousands of synthetic device-down events.
4. A partial successful result is retained and quality flagged.
5. Counter resets, discontinuities, and invalid baselines produce gaps/unknown rates, not spikes.
6. `ifIndex` is an observed attribute, never permanent interface identity.
7. Ambiguous interface matches are never automatically merged.
8. Uncommitted telemetry is never silently discarded.
9. Secrets never appear in logs, tracebacks, diagnostics, support bundles, API responses, or UI output.
10. The next due time is anchored to the intended schedule, not the previous completion time.
11. All canonical persisted timestamps are UTC.
12. Public dashboards cannot traverse to private inventory or admin functionality.

---

## 5. Deployment profiles and database abstraction

### 5.1 Supported profiles

| Profile | Metadata/control | Operational telemetry | Intended use | Required retention | Formal scale status |
|---|---|---|---|---|---|
| Lite | SQLite | SQLite | Development, training, CI, demos, and small standalone checks | 24 hours by default | Functional reference only; not enterprise-rated |
| Compact | SQLite | SQLite, time-partitioned | Small production deployments, including the MVP reference workload | 30 days native + 15-minute rollups through day 400 | Rated for the MVP workload in section 27.2 per node after the ADR-021 benchmark |
| Hybrid-small | SQLite | ClickHouse | Small site that wants ClickHouse history without PostgreSQL | 30 days native + rollups through day 400 | Supported functionally; benchmark before production sizing |
| Standard | PostgreSQL | TimescaleDB extension | Moderate deployments preferring a PostgreSQL-centered stack | Configurable; default same as enterprise where capacity permits | Supported functionally; scale claim requires benchmark |
| Enterprise | PostgreSQL | ClickHouse | Production design point | 30 days native + 15-minute rollups through at least day 400 | Must pass 4,000/100,000 acceptance |

Compact differs from Lite in purpose and retention, not in code. Both use the same SQLite adapters. Compact turns on time-partitioned telemetry tables (one table set per UTC day for native data and per month for rollups), so retention drops whole partitions instead of running large `DELETE` and `VACUUM` passes. The partition layout is confirmed by the ADR-021 benchmark.

The software shall not enforce arbitrary hard device limits for the Lite, Compact, or Standard profile. Documentation shall state tested reference workloads and warn when a deployment exceeds them. Only the Enterprise profile is required to meet the formal scale targets in this blueprint.

### 5.2 Mandatory persistence ports

All database access shall route through typed interfaces in the application’s port layer. At minimum, define:

- `MetadataUnitOfWork`
- `DeviceRepository`
- `InterfaceRepository`
- `SiteRepository`
- `TagGroupRepository`
- `PolicyRepository`
- `DashboardRepository`
- `UserSessionRepository`
- `AuditRepository`
- `CollectorRepository`
- `ObservationWriter`
- `ObservationQuery`
- `CurrentStateQuery`
- `RollupRepository`
- `CollectorHealthRepository`
- `MigrationManager`

Rules:

1. Domain, scheduler, collection, API, web, and TUI modules shall not import database-driver types.
2. SQLAlchemy models, ClickHouse rows, and driver result objects shall not escape adapter modules.
3. Repositories return domain objects or explicitly defined read models.
4. Transactions are owned by a unit-of-work boundary, not individual helper functions.
5. Backend capability differences are explicit through capability objects; code shall not use scattered `if backend == ...` checks.
6. Each adapter shall pass the same contract-test suite for behavior shared by all backends.
7. Backend-specific performance features may exist behind the port without changing public semantics.

### 5.3 SQLite requirements

- Enable WAL mode, foreign keys, and a configured busy timeout.
- Route writes through a bounded single-writer path to minimize lock contention.
- Never run blocking SQLite calls on the asyncio event loop; use an async driver or bounded worker thread.
- Lite telemetry shall use indexed, compact tables and a scheduled retention purge.
- Default Lite retention is 24 hours; configuration may reduce or extend it with an explicit capacity warning.
- SQLite current-state projections shall be reconstructable from retained observations within the profile’s retention limits.
- SQLite migrations shall be versioned and tested from every supported prior release.

### 5.4 PostgreSQL and TimescaleDB requirements

- PostgreSQL is the enterprise metadata/control database.
- The Standard profile may store operational telemetry in TimescaleDB hypertables.
- Use separate writer, reader, integration, and migration roles.
- Apply retention, compression, and continuous aggregation only through versioned migrations.
- Plain PostgreSQL tables shall not be used as an unbounded high-frequency telemetry store.
- TimescaleDB query results shall preserve the same gaps, quality flags, IDs, and rollup semantics as ClickHouse.

### 5.5 ClickHouse requirements

- ClickHouse is authoritative for enterprise operational observations, current-state projections, collector health, and rollups.
- Collectors shall never write one permanent row per individual metric operation; writes are bulk batches of observation rows.
- Schema design shall use compact numeric types, low-cardinality types where measured to help, and `ORDER BY`, partitioning, codecs, and materialized views selected by representative benchmarks.
- Initial candidate ordering shall favor the common filters `(device_uuid, interface_uuid, collector_uuid, timestamp)`; the final layout requires a recorded benchmark/ADR.
- Current-state tables or views shall use deterministic latest-observation semantics and remain rebuildable from authoritative observations where practical.
- Duplicate-safe replay shall use stable observation UUIDs and/or batch identifiers with query-visible deduplication semantics.

### 5.6 Migration rules

- Every schema change requires a versioned migration.
- Each migration includes upgrade steps, recovery/rollback notes, data-volume considerations, and test impact.
- Startup shall refuse to run with an unsupported future schema.
- Destructive migrations require backup verification and an explicit operator action.
- Migrations shall be restart-safe or detect partial completion clearly.
- Application binaries shall publish a supported schema-version range.

---

## 6. System architecture

### 6.1 Logical data flow

```text
Managed routers, switches, and related network devices
        │
        ├── ICMPv4 / ICMPv6
        └── SNMPv2c / SNMPv3
                │
                ▼
       Scheduler and poll-plan builder
                │
         ┌──────┴────────┐
         │               │
     ICMP tasks      SNMP tasks
         │               │
         └──────┬────────┘
                ▼
      Canonical typed observations
                │
         Bounded memory queue
                │
       Durable append-oriented spool
                │
       Idempotent batched ingestion
                │
      SQLite / TimescaleDB / ClickHouse
                │
       Query services and projections
         ┌──────┼───────────┐
         │      │           │
       API     Web          TUI/CLI
```

Metadata/control flows through SQLite or PostgreSQL repositories. Secret values flow only from credential providers into short-lived in-memory SNMP session objects.

### 6.2 Process model

The implementation shall support two modes:

**All-in-one mode** for Lite deployments:

- one process may host scheduler, collectors, ingestion, API/web, and maintenance tasks;
- internal queues remain bounded;
- blocking work remains off the event loop;
- components still communicate through the same ports used by multi-process mode.

**Service mode** for Standard/Enterprise deployments:

- `vakr-api.service` — API and web UI;
- `vakr-collector@.service` — one or more collector worker instances;
- `vakr-ingest.service` — spool ownership and telemetry writes;
- `vakr-maintenance.service` and timer — rollups, retention checks, reconciliation maintenance, and consistency checks;
- `vakr.target` — common start/stop/enable contract.

A supervisor-based alternative is allowed only if the external systemd contract and failure isolation remain equivalent.

**Compact (MVP) service mode** uses a reduced unit set with the same contract:

- `vakr-collector.service` — scheduler, ICMP and SNMP collection, discovery, spool, ingestion into the local SQLite telemetry store, rollups, and retention. It is the only writer of telemetry.
- `vakr-api.service` — API, web UI, the local Unix-socket API used by the TUI, and peer-replication endpoints (section 27.5). It reads telemetry and writes metadata.
- `vakr-update.service` and `vakr-update.timer` — optional automatic self-update, disabled by default (UPD-003).
- `vakr-inventory.service` and `vakr-inventory.timer` — the hourly look at hirdir's inventory, and the report to it, disabled by default (META-022, META-023).
- `vakr.target` — common start/stop/enable contract.

Inter-process contract (applies to all service modes):

- Collectors read their poll plans from the metadata repository and receive change notifications through a lightweight metadata change counter. They never take poll plans from the API process.
- Each collector writes its own spool directory (`/var/lib/vakr/spool/<collector_uuid>/`). The ingest component of that collector is the only consumer, so the spool has one producer and one consumer per collector. This resolves the ownership wording of sections 6.2 and 15.3.
- Configuration reload is signalled per unit (`systemctl reload` → `SIGHUP`), and each process validates and applies independently (CONF-003).
- Work assignment across several worker processes within one collector (SCHED-014) is deferred past MVP. The MVP runs one worker process per collector with bounded internal asyncio concurrency.
- Rate baselines (section 9.7) are owned by the collector that produced the samples. The latest accepted sample per interface is checkpointed to local state every minute, so a restart costs at most one rate interval (RATE-004).

### 6.3 Language-neutral observation boundary

Canonical observation schemas shall be versioned independently from Python classes. The initial Python implementation may use dataclasses or validated models internally, but spool and cross-process envelopes shall contain:

- schema version;
- observation type;
- observation UUID;
- batch UUID;
- collector UUID;
- poll UUID where applicable;
- UTC timestamp;
- payload;
- quality flags;
- checksum/integrity metadata.

The durable spool format shall be length-delimited MessagePack records inside append-only segment files, with a small versioned envelope and per-record checksum. This choice keeps the format compact and implementable in Python and Go. Changing the format requires an ADR and backward-read/migration plan for uncommitted segments.

### 6.4 Backpressure and storage exhaustion

- Every in-memory queue has a configured maximum.
- Queue saturation is observable and causes controlled producer backpressure.
- Completed observations shall reach durable spool before they are considered safely handed off.
- Spool capacity states are `NORMAL`, `WARNING`, `CRITICAL`, and `EXHAUSTED`.
- Default thresholds are 70%, 85%, and 95% of the configured maximum; all are configurable.
- At `CRITICAL`, the system prominently reports capacity degradation and prioritizes replay/retention maintenance.
- At `EXHAUSTED`, the collector shall stop scheduling new normal telemetry work rather than silently lose observations. It may continue a minimal in-memory health check only when that result is explicitly not presented as durable monitoring state.
- Targets not polled because of capacity exhaustion are `COLLECTOR_FAILED_TO_POLL`/`UNKNOWN`, never down.
- If telemetry loss occurs despite safeguards, create an explicit loss incident containing the affected time range, observation classes, and estimated count.

### 6.5 Repository structure

```text
pyproject.toml
uv.lock
README.md
LICENSE
SECURITY.md
CONTRIBUTING.md
CODE_OF_CONDUCT.md
CHANGELOG.md
src/vakr/
  __init__.py
  app/                 # use cases and orchestration
  config/              # parsing, validation, precedence, reload
  credentials/         # resolver ports and providers
  domain/              # entities, value objects, enums, invariants
  ports/               # repository, clock, network, and service protocols
  adapters/
    metadata/
      sqlite/
      postgres/
    telemetry/
      sqlite/
      timescale/
      clickhouse/
    icmp/
    snmp/
  inventory/           # sites, devices, interfaces, tags, policies
  discovery/           # SNMP discovery and reconciliation
  scheduler/           # phases, due-time queue, poll plans, capacity
  collectors/
    icmp/
    snmp/
  telemetry/           # canonical observation models and quality flags
  ingest/              # queues, spool, batching, replay
  query/               # backend-neutral read models and graph queries
  api/                 # versioned HTTP API
  web/                 # templates, static assets, view models
  tui/                 # Textual application
  auth/                # users, sessions, RBAC, CSRF
  health/              # self-monitoring and diagnostics
  cli/                 # administration, validation, import/export, doctor
  service/             # process lifecycle and systemd integration
migrations/
  metadata/
  sqlite_telemetry/
  timescale/
  clickhouse/
tests/
  unit/
  contract/
  integration/
  acceptance/
  performance/
  security/
  ui/
  fixtures/
  simulators/
docs/
  architecture/
  requirements/
  api/
  operations/
  tutorials/
  oid-catalog/
  adr/
  traceability.md
```

Responsibilities shall remain separated even if exact file names change.

---

## 7. Canonical domain model

### 7.1 Inventory and control entities

| Entity | Required fields and purpose |
|---|---|
| Collector | Immutable UUID, name, observation point, enabled state, phase strategy, source addresses, health, clock status. |
| Worker | UUID, collector UUID, process instance, capacity settings, heartbeat, assignment state. |
| Region | Immutable UUID, name, optional code, optional parent region, description, retired state (E.41). |
| Site | Immutable UUID, name, optional unique code, optional region, time zone and description, tags, retired state (E.37, E.41). Provides explicit site browsing without becoming a CMDB. |
| Device | Immutable UUID, display name, poll address, address family/preference, site, enabled/admin state, intervals, credential reference, comments, tags/groups, management source. |
| Interface | Immutable UUID, device UUID, current observed `ifIndex`, discovered attributes, lifecycle, monitoring state, comments, tags, display priority, management source. |
| InterfaceCircuitMetadata | Interface UUID, `is_wan_circuit`, the shared circuit fields (E.41: carrier, carrier and enterprise circuit IDs, type, port speed, download and upload rates), capacity override, site override, tier mark (E.42), sticky flag, public-dashboard eligibility. |
| Tag | UUID, name, description. |
| Group | UUID, name, type, membership rules or explicit members. |
| CollectionPolicy | UUID, name, order, scope, match rules, include/exclude actions, intervals, timeout/retry/adaptive settings. |
| Dashboard | UUID, name, visibility, slug, owner, refresh behavior, filters/widgets, field policy. |
| CredentialReference | UUID/name, provider type, non-secret metadata, provider key. |
| LocalUser | UUID, username, role, password-hash metadata, enabled state, timestamps. |
| Session | Opaque session ID/hash, user UUID, expiry, CSRF state, source metadata. |
| AuditEvent | Actor, action, object, timestamp, outcome, request ID, redacted change summary. |

### 7.2 Observation entities

- `DevicePoll`
- `ICMPObservation`
- `SNMPDeviceObservation`
- `InterfaceObservation`
- `DiscoveryRun`
- `InterfaceDiscoveryObservation`
- `CollectorHealthObservation`
- `CollectionCoverageObservation`
- `TelemetryLossIncident`

Observations are immutable facts. Corrections are new facts or rebuilt projections, never in-place rewriting of historical evidence without an audited maintenance operation.

### 7.3 Derived/history entities

- `InterfaceIdentityHistory`
- `DeviceReachabilityPeriod`
- `InterfaceStatePeriod`
- `RestartEvent`
- `PollingHealthState`
- `RollupObservation`
- `CurrentDeviceState`
- `CurrentInterfaceState`
- `DashboardRankingSnapshot` where caching is needed

### 7.4 Required IDs and time fields

- Public entities use UUIDs or documented stable opaque IDs.
- Database row IDs shall not be public contracts.
- Every operational observation includes `collector_uuid`.
- Poll-derived observations include `poll_uuid`.
- Every observation includes an `observation_uuid` for deduplication.
- Persisted time is UTC with sufficient precision to preserve actual sample intervals.
- Human-readable displays use the configured IANA timezone.

### 7.5 Device administrative state

- `ENABLED` — normal scheduling applies.
- `MAINTENANCE` — intentionally not treated as an outage; scheduling behavior is configurable, defaulting to continued collection with maintenance labeling.
- `PING` — ICMP polling goes on; SNMP polling and discovery stop. Its SNMP data is missing by intent, never zero and never down. vakr's own layer and a source's may each say it: `inventory.toml`, and hirdir from contract 1.1.0 (META-025, Appendix E.44, E.45 #2, #11).
- `DISABLED` — no normal collection; shown as offline/gray.
- `RETIRED` — no collection; history retained; hidden from default active views unless requested.

**Two layers, two parts** (META-026, ADR-040, Appendix E.45). vakr's own state is a running status that an operator or an admin sets on any device, whatever its source; it is stored in `metadata.db`, so it holds across restarts. The state that the device's source gives (`inventory.toml` or hirdir) is a second layer, which only the source writes. The state that counts has two parts: what is polled, the most restrictive of the two layers (all for `ENABLED` and `MAINTENANCE`, ICMP only for `PING`, nothing for `DISABLED`), and a Maintenance mark, which holds while either layer says `MAINTENANCE`. `RETIRED` in either layer ends the device.

### 7.6 Observed reachability and availability states

**ICMP:** `REACHABLE`, `IMPAIRED`, `UNREACHABLE`, `UNKNOWN`  
**SNMP:** `RESPONDING`, `TIMEOUT`, `ERROR`, `SKIPPED`, `PARTIAL`, `UNKNOWN`  
**Uptime continuity:** `CONTINUOUS`, `RESET_DETECTED`, `UNKNOWN`  
**Poll execution:** `SCHEDULED`, `RUNNING`, `COMPLETE`, `PARTIAL`, `MISSED_OVERRUN`, `FAILED`, `NOT_ATTEMPTED`  
**Persistence:** `QUEUED`, `SPOOLED`, `COMMITTED`, `REPLAYING`, `FAILED`  
**Collector:** `HEALTHY`, `DEGRADED`, `OVERLOADED`, `UNAVAILABLE`  
**Interface lifecycle:** `ACTIVE`, `INACTIVE`, `STALE`, `RETIRED`

Quality flags are combinable. Unknown/missing is never zero.

### 7.7 Device-list presentation buckets

The web and TUI default device list shall sort into these buckets:

1. **Attention** at the top — red for confirmed current failures; amber for impaired, partial, stale, collector-related unknown, or other degraded states.
2. **Active** in the middle — green for fresh, successful reachability with no current critical quality condition.
3. **Offline/retired** at the bottom — gray for administratively disabled or retired devices.

Within a bucket, sort by severity, then our order of a site's devices where somebody arranged them (E.60 #23), then most recent state change, then natural display name. Color shall never be the only state indicator; include text, icon, and accessible labels.

---
## 8. Consolidated functional requirements

### 8.1 Product, platform, and scale requirements

| ID | Requirement |
|---|---|
| PROD-001 | The system shall be an open-source, Linux-native performance and reachability monitor replacing the operational roles of MRTG and SmokePing while adding discovery, persistent identity, status, dashboards, API, and TUI capabilities. |
| PROD-002 | The product shall not be designed as a full NMS. |
| PROD-003 | Core v1 shall exclude the non-goals listed in section 2.4. |
| PROD-004 | The product shall publish versioned API and supported read-only data access sufficient for future add-on alerting/notification services. |
| PROD-005 | Ubuntu 26.04 LTS is the primary development and release-validation platform. RHEL-family `.rpm` validation is added after MVP (PKG-006). |
| SCALE-001 | The Enterprise profile shall support 4,000 devices and 100,000 monitored interfaces. |
| SCALE-002 | The default normal polling interval shall be 60 seconds unless overridden by applicable policy. |
| SCALE-003 | Devices with 60-, 120-, and 300-second intervals shall coexist in the same worker pool. |
| SCALE-004 | Work assignment shall use estimated cost when available, not device count alone. |
| ARCH-001 | Domain and application behavior shall be independent of concrete database drivers, web templates, and network libraries. |
| ARCH-002 | The canonical observation contract shall be versioned and language-neutral so a later Go collector does not require API or storage-semantic redesign. |
| ARCH-003 | The implementation shall support all-in-one Lite mode and separated service mode without maintaining separate business logic. |

### 8.2 Metadata, sites, interface annotations, and ownership

| ID | Requirement |
|---|---|
| META-001 | Every device shall have an immutable application UUID independent of hostname, poll address, `sysName`, or `sysObjectID`. |
| META-002 | Every logical interface shall have an immutable application UUID independent of `ifIndex`. |
| META-003 | Devices shall support free-form operator comments. |
| META-004 | Interfaces shall support free-form operator comments. |
| META-005 | Devices and interfaces shall support tags and groups for navigation, dashboards, policy selection, and filtering. |
| META-006 | Devices shall optionally belong to a first-class Site record, and a site optionally to a Region (META-014). Interfaces may override site association only when operationally necessary. |
| META-007 | Interfaces shall support an explicit tier (META-011), WAN-circuit, sticky, and capacity-override metadata, and the circuit fields that hirdir and sunstone share: carrier, the carrier's circuit ID, the enterprise's circuit ID, circuit type, port speed, and download and upload rates, as the interface sees them (ADR-037, Appendix E.41). |
| META-008 | Each configurable record shall identify whether it is file-managed or API-managed. UI/API writes shall reject changes to file-managed fields with a clear explanation. |
| META-009 | Deleting an inventory record shall be a soft lifecycle operation by default; historical telemetry and identity history shall remain available. |
| META-010 | Bulk import/export shall support validated CSV and TOML for device inventory and interface annotations, using stable UUIDs where supplied and deterministic dry-run output. An admin shall also be able to add many devices at once in the web UI, from a list of names and poll addresses, with the same checks, all or none (Appendix E.45). |
| META-011 | Every interface shall be in one of four tiers, its interest class: `high` (High priority, for the few that everyone watches), `primary` (uplinks and primary-path transit, viewed often), `secondary` (Other, the default; viewed occasionally for one-off questions) or `ignored` (Ignored: vakr need not poll it). Each High priority interface shall also show as Primary. A person, the inventory file or a policy rule (E.52 #20) gives High priority. Only a person, the inventory file or a description keyword (E.48) gives Ignored. `high_priority = true` is accepted for `high`. High priority, Primary and Other are collected and retained identically. An Ignored interface shall get no counters, status records, rankings, alerts or graphs, and shall stay in its device's list so that it can be taken back. An interface that carries a circuit shall not be ignored. The rules are in Appendix E.42 and E.45. |
| META-012 | Interface descriptions (`ifAlias`) are the first source of classification, because NetOps already put labels such as ISP, WAN, and Uplink in them. vakr shall extract keyword tags from descriptions using a configurable keyword list (defaults in Appendix E.15). Matching is case-insensitive and on whole tokens: a description is split on every non-alphanumeric character, so `WAN-ISP_Carrier` matches `WAN` and `ISP` but `SWANSEA` matches nothing. A `re:` keyword uses the bounded regex rules of POLICY-005. Each keyword maps to a tag and may also set interest `primary` or `secondary` (never `high`), `wan_circuit`, or `sticky`. (In configuration and annotation files the key is `wan_circuit`, as in section 11.3; `is_wan_circuit` is the name of the domain field in section 7.1.) Description-derived tags are labeled as such and follow the description when it changes. Precedence is: explicit vakr annotation, then description keyword, then policy rule, then the default (`secondary`). The explain output (POLICY-004) shows which source applied. |
| META-013 | Interfaces whose descriptions carry no keyword shall be classifiable in vakr itself: bulk select-and-tag in the web UI, CSV/TOML import, and `vakr interface tag`. Tags added in vakr are stored apart from description-derived tags, and a later description change never removes them. Device pages and the interface list offer a "not yet classified" filter (no annotation, a mark of Other included, and no keyword match), so NetOps can work through the remainder or decide to update device descriptions instead. |
| META-014 | Regions shall be records. A region may be inside another region, never inside itself, within the depth in Appendix E.41. Lists of sites, devices, interfaces and WAN circuits, rankings, and dashboards shall filter by region, and a region includes every region inside it. A region that still holds a site or a region in use shall not be retired. |
| META-015 | A site code shall be optional and unique among all sites without regard to case. vakr never fills in a blank code. A site's name shall be unique inside its region. A reference that matches two records shall be refused, and the message shall name both. |
| META-016 | Regions, sites and devices shall store `hid`, the key of their record in hirdir, beside vakr's own `id`, and references to hirdir's other records shall be stored as `<name>_hid`. A `hid` shall be unique among records of its kind that are not retired. The API shall send both keys and find a device by either one (ADR-037, Appendix E.43). |
| META-017 | With an inventory source configured, vakr shall take its regions, sites, devices and circuits from a bundle in the shared exchange format, from a file or over HTTPS. A bundle that is incomplete, invalid, too large, older than the one last applied, or written for another reader shall change nothing. Without a source, vakr shall work alone, and nothing shall change (Appendix E.43). |
| META-018 | `vakr inventory plan` shall show every change that a source would make, and every record that waits, with the reason. `vakr inventory apply` shall make the changes in one transaction. A record that waits shall not hold back the others. |
| META-019 | The first match of a vakr record with a source's record shall be proposed only where it is unique on both sides, and stored only after a person confirms it. A record with no match shall stay in vakr, and its device shall still be polled. |
| META-020 | A source shall own the fields listed in Appendix E.43 of each record that it manages, and a change to one of them shall be refused with the source's name and a link to its record. The other fields shall stay open to an admin. With a source configured, no other channel shall add a device, a site or a region. |
| META-021 | Both vakr and a source shall be able to disable a device or put it in maintenance, and neither shall undo the other's state. The stricter state counts. |
| META-022 | Applying a source's plan without a person shall be off by default. Where it is on, a plan that would stop more devices than the share in Appendix E.43 shall wait for a person. |
| META-023 | vakr shall report to hirdir the devices that it watches and what it sees of them. A device with no fresh reading shall be reported without a status, never as down. |
| META-024 | Files, imports, claims and sources shall compare interface names by the one rule of the shared format. The stored name shall stay as the device reports it. |
| META-025 | A person shall be able to set one or more devices Active, Maintenance, Ping or Disabled, until a person changes it. Ping polls a device with ICMP alone: SNMP polling and discovery stop. Disabled polls nothing. A device's Maintenance, Ping or Disabled shall never count as a loss of data (Appendix E.44). |
| META-026 | vakr's own state of a device shall be a running status that an operator or an admin sets on any device, whatever its source, and that holds across restarts. The state that `inventory.toml` or hirdir gives shall be a second layer, which only that source writes. What is polled shall be the most restrictive of the two layers, and the Maintenance mark shall hold while either says Maintenance (ADR-040, Appendix E.45). |

### 8.3 Discovery requirements

| ID | Requirement |
|---|---|
| DISC-001 | A device with no inventory shall receive initial SNMP discovery. |
| DISC-002 | The default rediscovery interval shall be 24 hours and configurable by policy/device. |
| DISC-003 | An admin shall be able to trigger rediscovery through the web UI, API, and CLI. |
| DISC-004 | Discovery shall collect `sysDescr.0`, `sysObjectID.0`, `sysContact.0`, `sysName.0`, `sysLocation.0`, and `sysUpTime.0`. |
| DISC-005 | Discovery shall collect standards-based interface identity, state, capacity, MAC, and IPv4/IPv6 information. |
| DISC-006 | Multiple IPv4 and IPv6 addresses per interface shall be supported. |
| DISC-007 | Discovery shall inventory interfaces even when performance collection is suppressed. |
| DISC-008 | Discovery results shall record completeness and per-subtable quality; one failed subtable shall not erase successful discovery data. |
| DISC-009 | Rediscovery shall update capability knowledge so unsupported counters are not repeatedly requested, while allowing capability re-probe on a configured interval or manual action. |
| DISC-010 | A manual rediscovery shall be asynchronous from the web request, expose progress/result, and never block the API worker for the duration of SNMP collection. |
| DISC-011 | `ifAlias`, `ifName`, and `ifDescr` for known interfaces shall be refreshed with exact GETs every `discovery.alias_refresh_interval` (default 1 h), so description edits on a device reach classification (META-012) within an hour without a full rediscovery. A manual rediscovery applies them immediately. **Withdrawn** (E.49 #39, 2026-12-20): discovery reads descriptions daily, and Discover now (E.48) reads them at once. |

ADR-038 (Appendix E.46 #16 to #30): each discovery on the primary also reads the object sets a device takes, at the DISC-002 interval. It keeps the DISC-004 values but `sysUpTime.0` as the set `system`, records each set's read as DISC-008 says, and keeps capability memory for a whole set (DISC-009).

### 8.4 Collection policy requirements

| ID | Requirement |
|---|---|
| POLICY-001 | Policies shall support ordered lists of include and exclude patterns. |
| POLICY-002 | Precedence shall be global defaults, group/tag policy, device policy, then interface override, with explicit tie-breaking by priority/order. |
| POLICY-003 | Match fields shall include device identity, site, tags/groups, hostname, `ifName`, `ifDescr`, `ifAlias`, `ifType`, `ifIndex`, addressing, physical/logical characteristics, circuit metadata, and admin/oper state. |
| POLICY-004 | UI/API shall explain why an interface is monitored or suppressed and identify the effective rule. |
| POLICY-005 | Pattern syntax shall be explicit: glob by default, `re:` for bounded regular expressions, and `exact:` for exact matching. Invalid or unsafe patterns shall fail configuration validation. |
| POLICY-006 | Policy evaluation shall be deterministic and exposed through a dry-run/explain command. |
| POLICY-007 | Policies may set polling/discovery intervals, reachability strategy, SNMP timeout/retries, adaptive polling, stale threshold, and interface monitoring behavior within documented limits. |

ADR-038 (Appendix E.46 #13, #19, #20): POLICY-003's match fields include ten facts of a device's hardware. A rule's `object_sets_exclude` leaves object sets out of the devices it matches, on device facts only, and `vakr policy explain` shows which sets each device takes and why (POLICY-004, POLICY-006).

### 8.5 Interface lifecycle requirements

| ID | Requirement |
|---|---|
| LIFE-001 | Interfaces shall distinguish `ACTIVE`, `INACTIVE`, `STALE`, and `RETIRED`. |
| LIFE-002 | An interface shall not lose history merely because it becomes down, suppressed, stale, or retired. |
| LIFE-003 | The default stale threshold shall be approximately 10 days and configurable. |
| LIFE-004 | Stale interfaces may stop minute-level state polling but remain eligible for periodic discovery and history. |
| LIFE-005 | Returning interfaces shall be reconciled against prior identities before a new UUID is created. |
| LIFE-006 | Lifecycle transitions shall be recorded with reason, effective time, actor/source, and prior state. |
| LIFE-007 | Inside its rank of the list order (Appendix E.42, decision 4), a sticky interface shall appear before non-sticky interfaces on device pages and TUI details; ties use configurable display rank then natural interface order. |

### 8.6 ICMP collection and reachability requirements

| ID | Requirement |
|---|---|
| ICMP-001 | A normal reachability cycle shall send five ICMP Echo probes by default. |
| ICMP-002 | Default spacing shall be approximately 200 ms and configurable. |
| ICMP-003 | Each individual probe RTT shall be preserved. |
| ICMP-004 | Raw no-response values shall be stored as `-1`; successful RTT values are non-negative integer microseconds. APIs may render no-response samples as `null` while documenting the raw storage sentinel. |
| ICMP-005 | `-1` values shall never participate in latency or jitter calculations. |
| ICMP-006 | Under the default `icmp_gated` strategy, two or more successful probes cause SNMP collection to proceed. |
| ICMP-007 | Under `icmp_gated`, zero or one successful probe records ICMP results and skips SNMP for that cycle. |
| ICMP-008 | Native observations shall retain sent, received, lost, loss percentage, minimum, average, median, maximum, and jitter. |
| ICMP-009 | The UI shall provide SmokePing-like latency distribution and loss visualization from individual samples. |
| ICMP-010 | The initial jitter definition shall be population standard deviation of successful RTT samples in the probe group; jitter is unavailable when fewer than two probes succeed. |
| ICMP-011 | IPv4 and IPv6 shall be supported, with address family and source binding recorded in the observation context. |
| ICMP-012 | ICMP shall use unprivileged ICMP datagram sockets by default, so no process needs `CAP_NET_RAW`. Preflight verifies that `net.ipv4.ping_group_range` includes the collector's group, and `vakr doctor` prints the exact fix if it does not. Where unprivileged ICMP cannot be enabled, a documented collector-only unit drop-in may grant `CAP_NET_RAW`. The API/web process shall never receive it. |
| ICMP-013 | An opt-in `snmp_fallback` strategy may attempt a low-cost SNMP Stage 1 request after 0/5 or 1/5 ICMP success. Successful SNMP proves management reachability but does not convert ICMP loss into success. |
| ICMP-014 | An `icmp_only` monitoring mode shall support devices without SNMP credentials; a `snmp_only` mode may support explicitly configured devices that cannot be probed by ICMP. |

### 8.7 SNMP requirements

| ID | Requirement |
|---|---|
| SNMP-001 | Support SNMPv2c and SNMPv3. SNMPv1 is not required. |
| SNMP-002 | SNMPv3 credential records shall include username, security level, authentication protocol/secret, and privacy protocol/secret as applicable. |
| SNMP-003 | SNMPv3 `authPriv` using SHA-2 and AES shall be the recommended posture where device support permits. |
| SNMP-004 | Normal minute-level polling shall not walk the full IF-MIB when known interface indexes are available. |
| SNMP-005 | Stage 1 shall retrieve `sysUpTime.0` and exact `ifAdminStatus`/`ifOperStatus` OIDs for interfaces requiring current state checks. |
| SNMP-006 | Only interfaces returning admin up and oper up shall proceed to normal Stage 2 counter collection, unless a documented diagnostic action explicitly requests otherwise. |
| SNMP-007 | Stage 2 shall prefer 64-bit high-capacity octet and packet counters, using 32-bit fallbacks only where required. |
| SNMP-008 | The collector shall retrieve unicast, multicast, and broadcast packet components needed for aggregate packet totals but persist only aggregate input/output packet counters and rates. |
| SNMP-009 | Stage 2 shall collect input/output errors and `ifCounterDiscontinuityTime` where supported. |
| SNMP-010 | Device/interface counter capabilities shall be remembered to avoid repeatedly requesting unsupported OIDs. |
| SNMP-011 | Default timeout shall be 2 seconds and retries 1, with scoped overrides. |
| SNMP-012 | Default per-device outstanding SNMP PDU concurrency shall be one. |
| SNMP-013 | Any successful SNMP response is evidence that the target was reachable from that collector during the cycle, independent of ICMP quality. |
| SNMP-014 | Partial successful SNMP data shall be retained and quality flagged. |
| SNMP-015 | The implementation shall use current asyncio-capable PySNMP APIs and shall not invoke blocking SNMP operations on the event loop. |
| SNMP-016 | Support configurable UDP port, SNMPv3 context name, IPv4/IPv6 transport, and optional source address. Context engine ID may be added when required by real devices. |
| SNMP-017 | Request batching shall cap varbind count and estimated response size to reduce fragmentation and weak-agent overload. Adaptive batch reduction after size/tooBig errors shall be supported. |
| SNMP-018 | Retries shall be complete-attempt retries with bounded budgets; the observation shall retain attempt count and final error/quality context. |
| SNMP-019 | User-controlled values shall never be interpolated into shell commands. Network targets, ports, OIDs, contexts, and pattern inputs shall be normalized and validated before use. |

### 8.8 Uptime and outage classification requirements

| ID | Requirement |
|---|---|
| UPTIME-001 | Store `sysUpTime.0` from every successful SNMP device observation. |
| UPTIME-002 | After a reachability gap, compare prior uptime, elapsed wall time, and new uptime to classify continuity versus reset/restart evidence. |
| UPTIME-003 | UI and documentation shall state that `sysUpTime.0` is management-subsystem uptime, not absolute proof of chassis/OS uptime. |
| UPTIME-004 | Uptime comparison shall account for TimeTicks wrap and documented tolerance for scheduling/response delay. |
| UPTIME-005 | A restart classification shall record evidence and confidence; it shall not claim a chassis reboot when only management restart evidence exists. |

### 8.9 Counter and rate requirements

| ID | Requirement |
|---|---|
| RATE-001 | Rates shall use actual elapsed observation time, not the configured interval. |
| RATE-002 | Native observations shall retain cumulative counters and derived traffic/packet rates. |
| RATE-003 | Baselines shall be invalidated after first observation, uptime reset, counter discontinuity, unresolved identity change, unexplained decrease, missing prior sample, excessive gap, or source-width change. |
| RATE-004 | An invalid baseline stores the raw sample, marks rates unavailable, establishes a new baseline, and never generates an artificial spike. |
| RATE-005 | A 32-bit wrap may be accepted only when mathematically and operationally plausible and no reset/discontinuity evidence conflicts. |
| RATE-006 | Traffic rate is `delta_octets * 8 / elapsed_seconds`; packet rate is `delta_packets / elapsed_seconds`. |
| RATE-007 | Input/output error deltas and rates shall be derived with the same baseline safety rules so top-error rankings never use raw cumulative counters. |
| RATE-008 | Utilization percentage shall use effective capacity, chosen for each direction in this order: explicit capacity override, the circuit's rate in that direction, the circuit's port speed, normalized `ifHighSpeed`, then `ifSpeed`. The UI shall label which denominator is used (Appendix E.41). |
| RATE-009 | Rates that exceed a configurable plausibility threshold relative to what the port can carry (the capacity override, else the reported speed) shall be quality flagged, not silently clipped. A circuit's rate never sets the flag: a circuit may burst above its rate. |
| RATE-010 | Missing speed or capacity shall produce absolute rates with utilization shown as unavailable. |

### 8.10 Persistent interface identity requirements

| ID | Requirement |
|---|---|
| IFID-001 | Rediscovery shall reconcile interfaces to persistent UUIDs rather than using `ifIndex` as identity. |
| IFID-002 | Evidence shall include same-device scope, `ifIndex` history, `ifName`, `ifDescr`, `ifAlias`, `ifPhysAddress`, `ifType`, and IP addressing. |
| IFID-003 | Outcomes shall include exact match, confident renumber, probable match, ambiguous, new interface, and missing interface. |
| IFID-004 | Ambiguous or merely probable matches shall not automatically merge history. |
| IFID-005 | Identity history shall retain prior indexes, evidence, score/confidence, decision source, and timestamps. |
| IFID-006 | Automatic reconciliation shall be deterministic and conservative. Exact/confident candidates must be unique and exceed the runner-up by a documented margin. |
| IFID-007 | Admins shall be able to review ambiguous/probable cases and explicitly map to an existing interface or create a new identity; every decision is audited. |
| IFID-008 | Zero, broadcast, multicast, locally duplicated, or otherwise non-unique MAC values shall not be treated as globally strong identity evidence. |
| IFID-009 | Reconciliation unit tests shall use a versioned corpus including physical ports, port-channels, VLANs, loopbacks, subinterfaces, virtual interfaces, ifIndex renumbering, description changes, and duplicate MAC cases. |

### 8.11 Scheduler and poll-planning requirements

| ID | Requirement |
|---|---|
| SCHED-001 | Collector name shall default to the Linux short hostname and be configurable. |
| SCHED-002 | Phase selection and device ordering shall be independent controls. |
| SCHED-003 | Default mode shall derive deterministic phase from short hostname with stable/common device order. |
| SCHED-004 | Support an administrator-defined fixed phase. |
| SCHED-005 | Support opt-in hashed device order using collector plus device identity. |
| SCHED-006 | Support hostname phase combined with hashed order. |
| SCHED-007 | Hash modes shall be documented as collision reduction, not a non-overlap guarantee. |
| SCHED-008 | Work shall be distributed throughout the interval rather than burst at the boundary. |
| SCHED-009 | A poll plan shall model `ICMP -> Stage 1 -> evaluate up/up -> conditional Stage 2`. |
| SCHED-010 | Next due time shall derive from intended cadence, not completion time. |
| SCHED-011 | Internal waits/deadlines shall use monotonic time; persisted timestamps use UTC wall time. |
| SCHED-012 | If a prior poll is active at the next due time, do not overlap; record an overrun/missed occurrence and preserve cadence. |
| SCHED-013 | Mixed intervals shall be interleaved in a common due-time priority model. |
| SCHED-014 | Stable worker affinity should be maintained where practical, with controlled rebalancing. |
| SCHED-015 | Estimated work may include interface count, expected active interfaces, varbind count, polling frequency, observed latency, timeout history, and device behavior. |
| SCHED-016 | Global and per-device concurrency shall be bounded and observable. |
| SCHED-017 | A poll not attempted because of scheduler, collector, or persistence capacity shall be recorded as not attempted/unknown, not failed target reachability. |
| SCHED-018 | Clock steps shall not corrupt monotonic scheduling. Persisted scheduled times shall remain explainable after wall-clock adjustment. |

### 8.12 Adaptive polling requirements

| ID | Requirement |
|---|---|
| ADAPT-001 | Poll-health diagnostics shall always be enabled. |
| ADAPT-002 | Automatic interval changes shall be disabled by default and require explicit policy enablement. |
| ADAPT-003 | The initial ladder should support 60 -> 120 -> 300 seconds with hysteresis on recovery. |
| ADAPT-004 | Store configured and effective intervals and expose the reason for differences. |
| ADAPT-005 | ICMP cadence may remain faster than SNMP interface cadence for adaptively slowed devices. |
| ADAPT-006 | Adaptive changes shall never mask collector overload as a target-specific problem. |
| ADAPT-007 | Every adaptive transition shall be deterministic, time-bounded, observable, and covered by state-machine tests. |

### 8.13 Time and freshness requirements

| ID | Requirement |
|---|---|
| TIME-001 | Canonical stored timestamps shall be UTC. |
| TIME-002 | vakr shows every time in one master time zone, the same for every person and view: the `time.timezone` setting, `America/New_York` by default. The host's zone plays no part (ADR-039). |
| TIME-003 | An administrator may configure the master time zone as any IANA zone. It holds for web, TUI, command-line text, reports, operator-facing event times, health-check messages, audit summaries, error texts, and the times in backup, export, and field-bundle file names. Each shown time names its zone and uses the 24-hour clock (ADR-039). A time that code stores or reads back stays UTC (TIME-001, TIME-004). |
| TIME-004 | Machine-readable API timestamps shall be ISO 8601 with `Z` or an explicit offset; UTC is preferred. |
| TIME-005 | Current-state read models shall expose observation age and freshness, not just the latest state value. |
| TIME-006 | Freshness thresholds shall derive from effective interval with configurable minimums and multipliers; stale data shall not be presented as current. |

### 8.14 Configuration requirements

| ID | Requirement |
|---|---|
| CONF-001 | Core functionality shall be configurable through validated text files at startup and reload. |
| CONF-002 | Global, group/tag, site, device, and interface overrides shall be supported where defined. |
| CONF-003 | Candidate configuration shall validate before activation; invalid reload preserves active configuration. |
| CONF-004 | Failed reload shall not terminate healthy services. |
| CONF-005 | Human-authored reference configuration shall use TOML. |
| CONF-006 | Precedence shall be built-in defaults < base TOML < lexical `conf.d/*.toml` < explicitly supported environment overrides < CLI one-shot overrides. The effective source of each setting shall be inspectable. |
| CONF-007 | Credentials shall use a separate protected provider; ordinary device definitions contain only references. |
| CONF-008 | File-managed inventory and API-managed inventory shall have explicit ownership and conflict errors, never last-writer-wins ambiguity. |
| CONF-009 | `vakr config validate` shall validate syntax, semantic constraints, references, patterns, paths, permissions, database connectivity options, and unsupported backend combinations without starting collectors. |
| CONF-010 | Reload shall produce a structured diff and reject destructive changes requiring an explicit migration/admin action. |
| CONF-011 | `vakr config edit FILE` shall open a copy of an operator file in the person's editor, and replace the file only with content that the services take at their start. A refusal shall name the file, the problem, and the line where it is known, leave the file as it was, and offer to edit again. A mistake in another file shall be named and shall not block the save. The copy of a credentials file shall never be where another account can read it, and shall be removed afterwards. |

### 8.15 Storage, ingestion, and retention requirements

| ID | Requirement |
|---|---|
| STORE-001 | Metadata/control shall use PostgreSQL for Enterprise and SQLite for Lite, Compact, and small deployments. |
| STORE-002 | Enterprise operational observations, latest state, health, and rollups shall use ClickHouse. Lite and Compact use SQLite; Standard may use TimescaleDB. |
| STORE-003 | High-frequency collectors shall not write each metric individually to permanent storage. |
| STORE-004 | Completed observations flow through bounded memory, durable spool, and bulk insert. |
| STORE-005 | `/dev/shm` may accelerate but shall never be the sole durability layer. |
| STORE-006 | Spool writes shall be append/sequential, replay after recovery, and never silently discard uncommitted observations. |
| STORE-007 | Unavoidable loss shall create an explicit telemetry-loss incident. |
| STORE-008 | Mutable descriptive metadata shall not be duplicated in every time-series row. |
| STORE-009 | Spool replay shall be idempotent after definite or uncertain backend commit outcomes. |
| STORE-010 | Batch acknowledgement shall occur only after the backend adapter reports durable acceptance according to that backend’s contract. |
| STORE-011 | Batches shall flush on configurable time or row thresholds, initially targeting 5-10 seconds and roughly 10,000-50,000 rows for Enterprise, subject to benchmark. |
| STORE-012 | Queries shall preserve missing intervals and quality flags across native and rollup data. |
| STORE-013 | All backends shall expose equivalent observation IDs and semantics even when physical schemas differ. |
| STORE-014 | Database unavailability shall not block network polling while durable spool capacity remains. |
| RET-001 | Retain at least 30 days of native one-minute telemetry in Enterprise. |
| RET-002 | Retain historical rollups through at least day 400. |
| RET-003 | The reference long-term bucket is 15 minutes for days 31-400. |
| RET-004 | Interface rollups retain maximum and p95 inbound/outbound rates, sample/availability counts, and useful state/quality indicators. |
| RET-005 | Long-term interface rollups may omit packet and error counters after native retention. |
| RET-006 | ICMP rollups retain sent/received/lost counts and RTT/jitter distribution summaries; outage/restart boundaries are not averaged away. |
| RET-007 | Lifecycle alone shall not delete history. Data expires only by retention or explicit audited purge. |
| RET-008 | Aggregate packet loss from underlying counts, never averages of percentages. |
| RET-009 | Rollup jobs shall be restart-safe and detect/report incomplete buckets. |

### 8.16 Current state and query requirements

| ID | Requirement |
|---|---|
| STATE-001 | Operational observation storage is authoritative for current operational state; optimized latest projections are allowed. |
| STATE-002 | Current-state projections shall be rebuildable from observations where practical. |
| STATE-003 | Current state shall include observation time, age, collector, coverage, and quality, not only a status label. |
| STATE-004 | Multi-collector observations shall remain separately queryable; composite state may be derived but shall not erase per-collector evidence. |
| STATE-005 | Query services shall choose native versus rollup resolution automatically and disclose resolution in API responses. |

### 8.17 API requirements

| ID | Requirement |
|---|---|
| API-001 | Provide documented, versioned APIs for inventory, current state, history, dashboards, collector health, and permitted admin actions. |
| API-002 | Public APIs expose stable UUIDs/opaque identifiers, not database row IDs. |
| API-003 | Provide supported read-only integration through API and/or database views. |
| API-004 | The initial API prefix shall be `/api/v1`; incompatible changes require a new major API version or documented transition. An endpoint shall refuse a query parameter it does not declare and name it, after authorization, so a client that sends a renamed or removed parameter is never answered as if it had sent none. |
| API-005 | List endpoints shall support bounded pagination, filtering, stable sorting, and total/continuation metadata. |
| API-006 | History endpoints shall require bounded time ranges and return the actual resolution, timezone, quality fields, and truncation status. |
| API-007 | Errors shall use a stable envelope containing code, message, request ID, and field details without secrets or stack traces. |
| API-008 | OpenAPI documentation and machine-readable schemas shall be generated and checked into release artifacts. |
| API-009 | Current-state updates may use Server-Sent Events for authenticated clients; WebSockets are not required for v1. |
| API-010 | Public dashboard APIs shall be separate, read-only, rate-limited, and restricted to dashboard-approved fields and objects. |
| API-011 | Administrative operations such as rediscovery, import, projection rebuild, and maintenance shall return operation IDs and expose progress/result. |
| API-012 | CSV/JSON export shall be bounded, asynchronous for large requests, and authorized at the same level as the underlying data. |

### 8.18 Web UI requirements

| ID | Requirement |
|---|---|
| UI-001 | Provide device list/detail, interface list/detail/graphs, reachability visualization, dashboards, tag/group/site navigation, admin rediscovery, and collector health. |
| UI-002 | Interface detail shall show inbound/outbound traffic and errors plus identity, description, current values, packets, speed/capacity, and IP addresses. |
| UI-003 | Device detail shall show recent ICMP and SNMP results, uptime, reachability, system information, interfaces, comments, collector, and last poll. |
| UI-004 | Dashboards shall pin interfaces across devices and use tags/groups for simplified views. |
| UI-005 | Default device list shall use Attention -> Active -> Offline/Retired ordering with severity/freshness indicators and sorting/filter controls. |
| UI-006 | Device interfaces shall show High priority interfaces first, then Primary, then the remaining interfaces, in the order of Appendix E.42, decision 4. |
| UI-007 | Anonymous public dashboards shall require explicit admin publication and shall reveal only approved display labels, metrics, and time-series data. |
| UI-008 | Authenticated default dashboards shall include high-priority interfaces, top utilization, top errors, carrier view, WAN view, and site view. |
| UI-009 | Device status shall be browsable by device, site, tag, group, carrier, and lifecycle/admin state. |
| UI-010 | Graphs shall show gaps for missing/invalid data, quality context, actual units, selected timezone, and native/rollup resolution. |
| UI-011 | UI shall meet WCAG 2.2 AA for supported workflows, including keyboard navigation, focus visibility, semantic labels, contrast, and non-color status cues. |
| UI-012 | No runtime asset shall depend on a public CDN. Front-end dependencies are pinned, locally served, licensed, and included in the SBOM. |
| UI-013 | Public and NOC dashboards shall support kiosk mode and configurable auto-refresh without full-page flashing. |
| UI-014 | Every page shall have useful loading, empty, stale, partial, permission-denied, and backend-unavailable states. |
| UI-015 | The UI shall not imply certainty when data is stale, partial, unknown, or from an unhealthy collector. |
| UI-016 | After the delay graph (UI-017), the device page shall offer an interface-graph view with one compact traffic/error graph card per monitored interface, ordered as UI-006 says and lazy-loaded/paginated so large devices remain responsive. |
| UI-017 | Device pages shall show the device's state, its figures, its ping strips and its delay graph in the first window of a laptop, and then the Primary interfaces, High priority ones among them (META-011), in full (Appendix E.58). Other interfaces shall appear in a searchable, paginated "Other interfaces" section that loads on demand, Ignored interfaces in an "Ignored interfaces" section that loads on demand, and any interface's full history shall be reachable within two interactions from global search. An admin shall be able to select one, several or all interfaces shown and change their tier in one step, and each row shall show the current `ifIndex` for display only (Appendix E.45). |
| UI-018 | The web UI shall offer the shared themes (Light, Dark, America, Energy, Federal, Military and Texas) in a menu on every page that has a navigation bar, on the sign-in page and at a kiosk display's setup. Until a person chooses one, the page follows the device's light or dark. The choice shall be kept in the browser alone, with no cookie and nothing on the server, and shall be on the page before it is drawn. A theme changes the look only: no value, control or meaning of a colour changes with it (Appendix E.53). |

### 8.19 TUI requirements

| ID | Requirement |
|---|---|
| TUI-001 | `vakr tui` shall launch a read-only terminal interface for technical staff. |
| TUI-002 | The default screen lists devices with Attention at top, Active in middle, and Offline/Retired at bottom. |
| TUI-003 | The list shall support search, filter, sort, paging/virtual scrolling, refresh, and clear text/icon states in addition to color. |
| TUI-004 | Selecting a device shall show basic system information, reachability/SNMP state, uptime, last poll, collector, tags/site, and a table of interfaces and current metrics. |
| TUI-005 | Interface table columns shall include name, description/alias, admin/oper state, in/out rate, utilization where available, packet rate, errors, speed/capacity, and observation age. |
| TUI-006 | Interfaces shall appear in the order of UI-006. |
| TUI-007 | TUI data access shall use application/query services or the versioned local API; it shall never issue ad hoc SQL. |
| TUI-008 | The TUI shall remain usable in a 120x30 terminal and degrade gracefully in narrower terminals. |
| TUI-009 | The TUI shall expose collector/database/spool health and clearly identify stale/unknown data. |
| TUI-010 | The TUI shall not display secrets, credential identifiers not needed by operators, or private public-dashboard-hidden fields to anonymous users. |

### 8.20 Dashboard and ranking requirements

| ID | Requirement |
|---|---|
| DASH-001 | A high-priority interface dashboard shall show interfaces marked High priority (META-011), current state, utilization, and a compact recent graph. |
| DASH-002 | A WAN circuit dashboard shall show interfaces marked `is_wan_circuit`, grouped/filterable by site and carrier. |
| DASH-003 | Top utilization shall default to a 15-minute window and rank by the higher of inbound/outbound p95 utilization over that window; users may select supported windows. |
| DASH-004 | Top errors shall rank by valid input plus output error deltas over the selected window and show raw delta and error-per-million-packets when packet data permits. |
| DASH-005 | Rankings shall exclude unavailable baselines and shall visibly identify incomplete coverage. |
| DASH-006 | Group views shall support carrier, WAN role, site, tag, and group. |
| DASH-007 | Dashboard definitions shall be metadata records with versioned widget schemas and migration support. |
| DASH-008 | Public visibility is per dashboard and per eligible interface; an object must satisfy both to appear anonymously. |
| DASH-009 | Public dashboard slugs shall be non-sequential opaque values and may additionally use IP allowlists or reverse-proxy access control. |
| DASH-010 | A dashboard query shall have bounded object count, time range, and point count to protect the query tier. |

### 8.21 Security and authentication requirements

| ID | Requirement |
|---|---|
| SEC-001 | Device definitions reference credentials by ID/name rather than storing plaintext secrets. |
| SEC-002 | Initial credentials use a protected file provider behind a resolver interface. |
| SEC-003 | Secrets shall never be returned or logged in any presentation, diagnostic, exception, support, or audit payload. |
| SEC-004 | Services run under dedicated unprivileged identities; capabilities are narrowly scoped. |
| SEC-005 | Built-in authentication supports the admin, operator and viewer roles (ADR-040). |
| SEC-006 | A viewer is read-only; an operator also sets a device's state (Active, Maintenance, Ping, Disabled), orders interfaces (E.49) and the devices of a site (E.60), changes the comment and the tags of a device and of an interface (E.56), and makes, changes and deletes custom pages (E.61); an admin controls every other configuration-changing action (ADR-040). |
| SEC-007 | Architecture permits later OIDC, SSO, and trusted-proxy authentication without changing collection/storage semantics. |
| SEC-008 | Use separate DB roles for write, read, integration, and migration where supported. |
| SEC-009 | Local passwords shall use Argon2id with versioned parameters and transparent rehash on successful authentication when parameters change. |
| SEC-010 | Sessions shall use opaque server-side records, secure/HTTP-only/SameSite cookies, idle and absolute expiry, rotation after login, and revocation. |
| SEC-011 | All state-changing browser requests require CSRF protection. CORS is disabled by default. |
| SEC-012 | Authentication endpoints shall use rate limiting and progressive delay; security events are audited without recording passwords. |
| SEC-013 | Production TLS shall terminate at a documented trusted reverse proxy or supported application TLS configuration. Forwarded headers are trusted only from configured proxies. |
| SEC-014 | Public dashboards shall use a strict response field allowlist and shall not expose private addresses, credentials, comments, internal IDs beyond public opaque IDs, or links into authenticated pages unless explicitly approved. |
| SEC-015 | Admin-configurable target allow/deny CIDRs shall be supported. Loopback, multicast, unspecified, and known metadata-service addresses are denied by default unless explicitly allowed for a documented deployment. |
| SEC-016 | Credential files shall be rejected or warned according to policy when ownership or permissions are unsafe; strict mode is the production default. |
| SEC-017 | Dependency, secret, license, and static security scanning shall run in CI. Release artifacts include an SBOM. |
| SEC-018 | An audit record shall be created for login/logout, user changes, inventory/policy/dashboard changes, public publication, rediscovery requests, imports, migrations, purges, and identity reconciliation decisions. |
| SEC-019 | Query inputs, export sizes, regexes, page sizes, and time ranges shall be bounded to prevent resource exhaustion. |
| SEC-020 | Support bundles shall use a field allowlist and automated redaction tests. |

### 8.22 Service, health, and operations requirements

| ID | Requirement |
|---|---|
| SVC-001 | Provide a top-level systemd contract for start, stop, restart, reload, status, enable, and disable. |
| SVC-002 | A supervisor or multiple units may implement the contract if behavior is equivalent. |
| SVC-003 | Graceful shutdown stops new polls, handles active work, flushes memory to durable spool, closes resources, and exits within a configured bound. |
| SVC-004 | Services shall support readiness, liveness, and detailed health endpoints/commands that distinguish dependencies. |
| SVC-005 | Startup shall validate configuration, paths, permissions, schema compatibility, spool writability, and required database connectivity before scheduling normal collection. |
| SVC-006 | Logs shall be structured with stable event IDs, request/poll IDs, severity, component, and redacted context; journald is the default sink. |
| SVC-007 | `vakr doctor` shall report configuration, permissions, time sync, database reachability, spool status, service state, and safe network test results. |
| SVC-008 | Backup, restore, upgrade, downgrade limitations, and disaster-recovery runbooks shall be documented and acceptance-tested. |
| SVC-009 | Production services shall set resource limits and restart policies that do not create rapid failure loops or duplicate collector identities. |
| OPS-001 | `vakr check health` shall print a single-line Nagios-plugin-format result with performance data (exit 0 OK, 1 WARNING, 2 CRITICAL, 3 UNKNOWN). It covers collector health, schedule lateness, spool state, database availability, replication lag, and update status, so CheckMK/Nagios can monitor vakr itself. It is CRITICAL when systemd gave up on the collector or the API (E.27 decision 19). It is WARNING when a service would refuse the saved files at its next start (E.14 decision 10). |

### 8.23 Multi-poller requirements

| ID | Requirement |
|---|---|
| MPOL-001 | Every operational observation includes collector identity. |
| MPOL-002 | Collector outage yields unknown/unobserved from that collector, not synthetic target-down. |
| MPOL-003 | Same counter observations from multiple collectors are not summed. |
| MPOL-004 | Future composite availability preserves per-collector reachability evidence. |
| MPOL-005 | Reliable time synchronization is assumed and collector clock health should be monitored. |
| MPOL-006 | Collector identity shall be stable across service restarts and unique across active observation points. |
| MPOL-007 | v1 shall expose per-collector history and comparison but need not implement advanced SLA voting/correlation. |

### 8.24 Self-observability requirements

| ID | Requirement |
|---|---|
| OBS-001 | Expose inventory/state counts; ICMP/SNMP counts; poll duration/lateness; queue, spool, batch, replay, ingestion, CPU, memory, event-loop, and database metrics. Each collector health report carries the collector's and the host's CPU and memory and the kernel boot ID, graphed on the Health page (E.45 #37, #41). |
| OBS-002 | Distinguish device failure, SNMP failure, collector failed-to-poll, collector unavailable, database unavailable, partial, stale, and unknown. |
| OBS-003 | Collector overload shall be reported as capacity degradation, never target-down. |
| OBS-004 | Expose p50/p95/p99 poll duration, scheduling lateness, ingestion latency, and query latency. |
| OBS-005 | Provide a Prometheus-format metrics endpoint bound to localhost or otherwise protected by default. |
| OBS-006 | Health views shall show configured versus effective interval and reasons for adaptive or degraded behavior. |
| OBS-007 | Event-loop lag, worker heartbeat, spool oldest age, replay lag, and database merge/maintenance pressure shall be visible. |
| OBS-008 | The platform shall generate a safe diagnostic snapshot suitable for support without secrets. |

## 9. Collection behavior and algorithms

### 9.1 Device poll object

Each scheduled execution creates one logical `DevicePoll` containing at least:

```text
poll_uuid
collector_uuid
worker_uuid
device_uuid
scheduled_time_utc
started_time_utc
completed_time_utc
configured_interval_seconds
effective_interval_seconds
reachability_strategy
execution_state
overall_result
coverage_flags
```

Associated observations are one ICMP observation when ICMP is configured, zero or one SNMP device observation, zero or more interface observations, and collector-health context.

### 9.2 Poll state machine

```text
DEVICE DUE
   │
   ├── administrative state DISABLED/RETIRED
   │       └── no poll; preserve history
   │
   └── create DevicePoll and run configured reachability strategy
           │
           ├── ICMP configured
           │      └── send five probes with bounded spacing/deadline
           │
           ├── default icmp_gated
           │      ├── <2 replies -> persist ICMP -> SNMP SKIPPED -> handoff
           │      └── >=2 replies -> SNMP Stage 1
           │
           ├── snmp_fallback
           │      ├── >=2 replies -> SNMP Stage 1
           │      └── <2 replies -> one bounded SNMP Stage 1 attempt
           │
           ├── icmp_only
           │      └── persist ICMP -> handoff
           │
           └── snmp_only
                  └── SNMP Stage 1
                           │
                           ▼
                  sysUpTime + exact status OIDs
                           │
                           ▼
                   evaluate current up/up
                           │
                           ▼
                   conditional Stage 2 counters
                           │
                           ▼
                    canonical observation handoff
```

A stage failure shall not discard successful earlier-stage evidence.

### 9.3 ICMP math

For successful RTT values `x1..xn` in microseconds:

- `min_rtt_us = min(x)`
- `max_rtt_us = max(x)`
- `avg_rtt_us = arithmetic mean(x)`
- `median_rtt_us = median(x)`
- `jitter_us = sqrt(sum((x - mean)^2) / n)` when `n >= 2`
- `loss_count = sent - received`
- `loss_percent = 100 * loss_count / sent`

Round stored summary values using a documented integer rule. The raw individual values remain authoritative.

State defaults:

- 5/5 through 2/5: `REACHABLE` or `IMPAIRED` based on loss/latency policy; SNMP eligibility under default strategy is true.
- 1/5: `IMPAIRED` or `UNREACHABLE` according to policy, but default SNMP eligibility is false.
- 0/5: `UNREACHABLE`, unless collection was not attempted or collector health makes the result unknown.

The UI shall show the actual received count and shall not reduce these states to a single “ping up/down” boolean. The initial policy defaults, the device status table, and the other default thresholds are in Appendix E.

### 9.4 SNMP discovery catalog

Initial mandatory standards-based objects:

| Object | Numeric OID/base | Use |
|---|---|---|
| `sysDescr.0` | `1.3.6.1.2.1.1.1.0` | Discovery/display |
| `sysObjectID.0` | `1.3.6.1.2.1.1.2.0` | Device identification/capability hints |
| `sysUpTime.0` | `1.3.6.1.2.1.1.3.0` | Every SNMP poll; continuity |
| `sysContact.0` | `1.3.6.1.2.1.1.4.0` | Discovery/display |
| `sysName.0` | `1.3.6.1.2.1.1.5.0` | Discovery/display |
| `sysLocation.0` | `1.3.6.1.2.1.1.6.0` | Discovery/display |
| `ifIndex` | `1.3.6.1.2.1.2.2.1.1` | Observed interface index |
| `ifDescr` | `1.3.6.1.2.1.2.2.1.2` | Identity/display |
| `ifType` | `1.3.6.1.2.1.2.2.1.3` | Identity/policy |
| `ifMtu` | `1.3.6.1.2.1.2.2.1.4` | Discovery |
| `ifSpeed` | `1.3.6.1.2.1.2.2.1.5` | Capacity fallback |
| `ifPhysAddress` | `1.3.6.1.2.1.2.2.1.6` | MAC/identity evidence |
| `ifAdminStatus` | `1.3.6.1.2.1.2.2.1.7` | Stage 1 state |
| `ifOperStatus` | `1.3.6.1.2.1.2.2.1.8` | Stage 1 state |
| `ifLastChange` | `1.3.6.1.2.1.2.2.1.9` | State context |
| `ifInOctets` | `1.3.6.1.2.1.2.2.1.10` | 32-bit fallback |
| `ifInUcastPkts` | `1.3.6.1.2.1.2.2.1.11` | 32-bit packet fallback |
| `ifInDiscards` | `1.3.6.1.2.1.2.2.1.13` | Input drops (E.57) |
| `ifInErrors` | `1.3.6.1.2.1.2.2.1.14` | Input errors |
| `ifOutOctets` | `1.3.6.1.2.1.2.2.1.16` | 32-bit fallback |
| `ifOutUcastPkts` | `1.3.6.1.2.1.2.2.1.17` | 32-bit packet fallback |
| `ifOutDiscards` | `1.3.6.1.2.1.2.2.1.19` | Output drops (E.57) |
| `ifOutErrors` | `1.3.6.1.2.1.2.2.1.20` | Output errors |
| `ifName` | `1.3.6.1.2.1.31.1.1.1.1` | Identity/display |
| `ifInMulticastPkts` | `1.3.6.1.2.1.31.1.1.1.2` | Packet fallback component |
| `ifInBroadcastPkts` | `1.3.6.1.2.1.31.1.1.1.3` | Packet fallback component |
| `ifOutMulticastPkts` | `1.3.6.1.2.1.31.1.1.1.4` | Packet fallback component |
| `ifOutBroadcastPkts` | `1.3.6.1.2.1.31.1.1.1.5` | Packet fallback component |
| `ifHCInOctets` | `1.3.6.1.2.1.31.1.1.1.6` | Preferred input octets |
| `ifHCInUcastPkts` | `1.3.6.1.2.1.31.1.1.1.7` | Preferred packet component |
| `ifHCInMulticastPkts` | `1.3.6.1.2.1.31.1.1.1.8` | Preferred packet component |
| `ifHCInBroadcastPkts` | `1.3.6.1.2.1.31.1.1.1.9` | Preferred packet component |
| `ifHCOutOctets` | `1.3.6.1.2.1.31.1.1.1.10` | Preferred output octets |
| `ifHCOutUcastPkts` | `1.3.6.1.2.1.31.1.1.1.11` | Preferred packet component |
| `ifHCOutMulticastPkts` | `1.3.6.1.2.1.31.1.1.1.12` | Preferred packet component |
| `ifHCOutBroadcastPkts` | `1.3.6.1.2.1.31.1.1.1.13` | Preferred packet component |
| `ifHighSpeed` | `1.3.6.1.2.1.31.1.1.1.15` | Preferred speed source |
| `ifAlias` | `1.3.6.1.2.1.31.1.1.1.18` | Identity/display |
| `ifCounterDiscontinuityTime` | `1.3.6.1.2.1.31.1.1.1.19` | Baseline validation |
| `ipAddressPrefixTable` | `1.3.6.1.2.1.4.32` | Prefix data |
| `ipAddressTable` | `1.3.6.1.2.1.4.34` | IPv4/IPv6 association |

Maintain a documentation catalog with data type, units, collection stage, fallback behavior, known vendor caveats, and simulator fixture references.

Object sets (ADR-038, Appendix E.46) add, at the discovery interval: ENTITY-MIB's `entPhysicalTable` (`1.3.6.1.2.1.47.1.1.1`), its chassis(3) and stack(11) rows, for every device; and CISCO-STACKWISE-MIB's switch and stack-port tables (`1.3.6.1.4.1.9.9.500.1.2`) for a Cisco stack. The packaged set files in `/opt/vakr/share/defaults/objects/` list each OID.

### 9.5 Stage 1 behavior

- Build exact OIDs from the current reconciled interface inventory.
- Query `sysUpTime.0` in every successful SNMP cycle.
- Query state only for interfaces whose lifecycle/policy requires current checking.
- Batch conservatively and split on response-size/agent limitations.
- Retain successful varbinds when other varbinds time out or error.
- Mark an interface’s current state unknown when its OID was not returned; never carry forward a fresh state without age/quality labeling.
- Pass only current admin-up/oper-up interfaces into Stage 2.

### 9.6 Stage 2 behavior

For each eligible interface:

1. Prefer HC octet counters.
2. Prefer HC unicast/multicast/broadcast packet components and sum them into aggregate input/output packet counts.
3. Collect input/output errors, and dropped packets (`ifInDiscards`, `ifOutDiscards`; E.57).
4. Collect discontinuity time.
5. Record the source width/counter family used.
6. Preserve partial data with per-field quality.
7. Do not persist all six packet component counters in normal telemetry.

Device capability records shall avoid querying unsupported OIDs on every cycle. A capability can be invalidated by rediscovery, explicit admin action, software-version change evidence, or configured aging.

### 9.7 Counter baseline algorithm

A rate calculation receives current and previous observations for the same collector, device, and persistent interface UUID. It shall reject the baseline if any of these apply:

- no previous observation;
- non-positive elapsed time;
- elapsed time exceeds configured maximum gap;
- prior/current observation has invalid identity or collection quality;
- management uptime reset or inconsistent continuity;
- counter discontinuity changed;
- counter family/width changed;
- unexplained counter decrease;
- persistent interface identity is unresolved;
- current or prior counter is missing.

For a valid baseline:

```text
in_bps  = (current_in_octets  - previous_in_octets)  * 8 / elapsed_seconds
out_bps = (current_out_octets - previous_out_octets) * 8 / elapsed_seconds
in_pps  = (current_in_packets - previous_in_packets) / elapsed_seconds
out_pps = (current_out_packets - previous_out_packets) / elapsed_seconds
```

Error deltas/rates use the same pattern. A plausible 32-bit wrap adds `2^32` before subtraction only when uptime/discontinuity/capacity evidence supports it.

### 9.8 Interface reconciliation algorithm

The implementation shall use a deterministic candidate-scoring pipeline:

1. Candidate scope is always one device UUID.
2. Normalize strings without destroying the raw discovered value. Trim protocol padding and compare names case-insensitively where appropriate.
3. Treat unchanged `ifIndex` as strong current evidence but not permanent identity.
4. Treat a unique, nonzero, unicast physical MAC as strong evidence; weaken or ignore duplicated/virtual/invalid MACs.
5. Treat exact `ifName` as strong when unique on the device.
6. Treat overlapping unique IP assignments as strong supporting evidence.
7. Treat `ifDescr`, `ifAlias`, and `ifType` as supporting evidence.
8. Record conflicting evidence explicitly.
9. Require a unique best candidate and a minimum margin over the runner-up for automatic matching.
10. Auto-merge only exact or confident outcomes. Queue probable/ambiguous outcomes for admin review.

Initial scoring values and thresholds shall be isolated in one tested policy module and documented. They shall not be scattered as magic numbers. Before Phase 5 is complete, an ADR shall record the final initial weights based on the reconciliation fixture corpus.

### 9.9 Scheduling algorithm

- Represent due work in a monotonic-time priority queue.
- Calculate each next due point from the previous intended due point, advancing by whole intervals until it is in the future.
- Use deterministic phase within the interval.
- Never start a second poll for a device with an active poll.
- Record missed/overrun occurrences separately from reachability.
- Use stable worker affinity unless rebalancing is needed.
- Plan likely workload, but construct Stage 2 requests only after current Stage 1 state.
- Apply global and per-target semaphores.
- Track scheduled, started, completed, late, missed, canceled, and not-attempted counts.

### 9.10 Adaptive polling state machine

Adaptive polling is off by default. When enabled, a policy may move 60 -> 120 -> 300 seconds after repeated target-specific slow/timeout conditions. Recovery requires sustained healthy cycles and proceeds 300 -> 120 -> 60. The transition counters, windows, and thresholds shall be configurable and exposed.

Collector-wide overload shall not trigger target-specific adaptive penalties. It triggers collector degradation/capacity reporting and possibly workload admission control.

### 9.11 DNS and target addressing

- A device poll address may be an IP literal or DNS name.
- DNS resolution results and errors shall be observed separately from device reachability.
- Resolution shall be bounded and cached with TTL awareness.
- Address-family preference is configurable per device/collector.
- A changed DNS result does not change device UUID.
- Target validation rejects malformed, multicast, unspecified, and policy-denied addresses.
- Source address selection shall be explicit where a collector has multiple network paths.
- VRF/network-namespace deployment is supported operationally by running a collector instance in the appropriate Linux namespace; v1 need not manipulate VRFs itself.

---

## 10. Telemetry schemas and retention behavior

### 10.1 ICMP observation

One native row per device polling cycle contains:

```text
observation_uuid
poll_uuid
collector_uuid
device_uuid
timestamp_utc
address_family
source_address (nullable)
target_address
rtt_1_us ... rtt_5_us   # -1 means no reply in raw storage
sent_count
received_count
lost_count
loss_percent
min_rtt_us
avg_rtt_us
median_rtt_us
max_rtt_us
jitter_us
state
quality_flags
```

Summary RTT/jitter fields are nullable when insufficient successful probes exist.

### 10.2 SNMP device observation

```text
observation_uuid
poll_uuid
collector_uuid
device_uuid
timestamp_utc
snmp_version
request_count
response_count
timeout_count
retry_count
elapsed_ms
sys_uptime_ticks (nullable)
uptime_continuity
availability_state
partial_reason/error_code (nullable)
quality_flags
```

No credential values or community/user secrets are stored.

### 10.3 Interface observation

```text
observation_uuid
poll_uuid
timestamp_utc
collector_uuid
device_uuid
interface_uuid
ifindex_observed
admin_status
oper_status
in_octets
out_octets
in_packets
out_packets
in_errors
out_errors
in_bps
out_bps
in_pps
out_pps
in_error_delta
out_error_delta
in_error_rate
out_error_rate
in_discards
out_discards
in_discard_delta
out_discard_delta
in_discard_rate
out_discard_rate
sample_elapsed_us
counter_family
counter_discontinuity_ticks
baseline_state
quality_flags
```

Mutable names, descriptions, addresses, tags, site names, and circuit labels are not duplicated into each telemetry row.

### 10.4 Collector health observation

Include:

- worker/collector identity and version;
- heartbeat and clock offset/health;
- queue depths/capacities;
- scheduled/running/completed/late/missed counts;
- event-loop lag;
- CPU and memory;
- open file descriptors where available;
- spool bytes, percent, oldest record age, replay rate;
- batch rows/bytes and insert latency;
- metadata and telemetry database latency/availability;
- active device/interface counts;
- error counts by stable event code.

### 10.5 Native retention and rollups

Enterprise reference:

- Days 0-30: native observations.
- Days 31-400: 15-minute rollups.
- After day 400: expire unless policy extends retention.

Interface rollup fields shall include:

- bucket start/end;
- sample count, expected count, valid-rate count;
- availability/coverage counts;
- in/out bps maximum and p95;
- optional minimum/median/average when useful but not at the expense of required measures;
- state/quality summaries;
- outage/state transition references where applicable.

ICMP rollups shall include:

- sent, received, lost totals;
- loss derived from counts;
- RTT min, median, max, p95;
- jitter max and p95;
- SNMP success/failure counts;
- restart evidence counts/references;
- coverage and collector identity.

Do not average across outage or restart boundaries in a way that hides the event.

### 10.6 Graph query resolution

Default user ranges and preferred resolution:

| Range | Preferred data |
|---|---|
| 1 hour | Native |
| 6 hours | Native |
| 24 hours | Native |
| 7 days | Native or server downsampled native |
| 30 days | Native/downsampled native |
| 90 days | 15-minute rollup, with native where available if explicitly requested |
| 400 days | 15-minute rollup |

The query layer shall cap returned points, initially 1,200 points per series, and use deterministic bucket aggregation. Min/max envelopes shall preserve peaks during downsampling. The response identifies the chosen source and bucket width.

### 10.7 Storage sizing baseline

At 100,000 interfaces and 4,000 devices with one-minute polling:

- 30-day native interface observations: approximately 4.320 billion rows.
- 30-day native device/ICMP observations: approximately 172.8 million rows.
- 370-day 15-minute interface rollups: approximately 3.552 billion rows.
- 370-day 15-minute device/ICMP rollups: approximately 142.08 million rows.

A prior planning estimate is roughly 380 GB logical ClickHouse footprint using compact schemas and an operational allowance. This is a planning estimate, not a guarantee. Representative benchmarks shall determine actual hardware and schema. A 1 TB usable SSD-class volume per non-replicated ClickHouse node is a reasonable initial planning baseline; replication and backups require additional capacity.

---

## 11. Configuration model

### 11.1 Reference paths

```text
/etc/vakr/config.toml
/etc/vakr/inventory.toml
/etc/vakr/policies.toml
/etc/vakr/dashboards.toml
/etc/vakr/conf.d/*.toml
/etc/vakr/secrets/credentials.toml
/var/lib/vakr/
/var/lib/vakr/spool/
/var/log/vakr/            # optional file sink; journald is default
/run/vakr/
/run/vakr/api.sock        # local API socket for the TUI and CLI
/etc/vakr/tls/ca.d/       # extra trusted CA certificates, e.g. an enterprise TLS-inspection CA (EGRESS-002)
/opt/vakr/                # everything the package installs (read-only; PKG-002)
/opt/vakr/python/         #   bundled CPython interpreter
/opt/vakr/venv/           #   locked virtual environment containing vakr
/opt/vakr/share/defaults/ #   built-in defaults for every option (CFGM-001)
/opt/vakr/share/release-signers  # trusted release signing keys (UPD-001)
/var/cache/vakr/updates/  # downloaded and previous packages for self-update/rollback
```

Operator files under `/etc/vakr/` hold only the settings an operator has changed. Every option's default ships in `/opt/vakr/share/defaults/`, so a new release's new options take effect with documented defaults without editing operator files (section 28.4).

### 11.2 File versus API ownership

- Service/process, backend, logging, time, spool, security guardrail, and credential-provider settings are file-managed.
- Inventory, sites, policies, interface annotations, and dashboards may be file-managed or API-managed.
- A record created from a file is marked `managed_by=file:<source>` and cannot be edited through UI/API.
- API-managed records remain in metadata storage and are not overwritten by file reload.
- A conflict in natural key or UUID between sources fails validation with a clear message.
- Removing a file-managed device from configuration disables it by default; destructive prune requires an explicit command and dry run.

### 11.3 Reference configuration

The option catalog (`src/vakr/defaults/options.toml`, published as the [configuration reference](docs/operations/configuration.md)) is authoritative for names, defaults, and ranges; this section shows how the files fit together. Operator files hold only overrides (CFGM-001). An enterprise-leaning `/etc/vakr/config.toml` (a Compact/MVP example appears in section 27.9):

```toml
config_version = 1  # maintained by `vakr config upgrade`; do not edit (CFGM-002)

[time]
timezone = "America/New_York"

[profile]
name = "enterprise"  # lite | compact | hybrid-small | standard | enterprise

[telemetry]
native_retention_days = 30
rollup_retention_days = 400
rollup_interval = "15m"

[polling]                         # per-device defaults; inventory and policies may override
default_interval = "60s"
reachability_strategy = "icmp_gated"

[scheduler]                       # the collector's own controls (E.25)
collector_name = ""               # empty means the short host name
phase = "hostname"                # hostname | fixed (SCHED-002)
device_order = "common"           # common | hashed
workers = 500

[icmp]                            # E.9, E.22
probes = 5
spacing = "200ms"
timeout = "1s"

[snmp]                            # E.9, E.23; one outstanding PDU per device is fixed (SNMP-012)
timeout = "2s"
retries = 1
rediscovery_interval = "24h"

[spool]                           # E.8, E.24
max_size_mib = 102400
warning_pct = 70
critical_pct = 85
exhausted_pct = 95

[security]                        # 15.5
allowed_target_cidrs = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]
denied_target_addresses = ["169.254.169.254/32"]
```

Enterprise profiles add settings the MVP catalog does not have yet; they arrive with their features and are listed here so the shape is known: `[metadata] backend` and `dsn_secret`, `[telemetry] backend` and `dsn_secret`, `[security] public_dashboards_enabled`, and `[polling] adaptive_polling`. Reverse-proxy trust is `[api] trusted_proxies` (Appendix E.30, decision 1).

Inventory lives in `/etc/vakr/inventory.toml` ([inventory guide](docs/operations/inventory.md), E.26), not in `config.toml`:

```toml
[[sites]]
name = "nyc01"
region = "US-East"

[[devices]]
name = "router01"
address = "192.0.2.1"
site = "nyc01"
credential = "network-v2c"        # a name in the credentials file, never the secret
comment = "Primary WAN router"

[[interface_annotations]]
device = "router01"
ifname = "GigabitEthernet0/0/0"
high_priority = true
wan_circuit = true
sticky = true
carrier = "Example ISP"
carrier_circuit_id = "ABC12345"
down_mbps = 1000
up_mbps = 1000
```

Collection rules live in `/etc/vakr/policies.toml` ([policy guide](docs/operations/policies.md)):

```toml
[[interface_policy.rules]]
name = "access-switch-uninteresting"
groups = ["access-switches"]
exclude_ifname_patterns = ["Loopback*", "Vlan*", "BVI*", "Tunnel*", "Null*"]
```

Credentials live in a separate protected file, `/etc/vakr/secrets/credentials.toml` (mode `0640`, owner `root:vakr`), not in `config.toml`. Database DSNs referenced by `dsn_secret` are resolved from the same provider.

```toml
[credentials.network-v2c]          # SNMPv2c
version = "2c"
community = "<secret>"

[credentials.network-snmpv3]       # SNMPv3, recommended (E.51)
version = "3"
username = "netmon"
security_level = "authPriv"
auth_protocol = "SHA256"
auth_secret = "<secret>"
privacy_protocol = "AES128"
privacy_secret = "<secret>"
port = 1161                        # optional, else snmp.port (E.51 #9)
context = "vlan-10"                # optional, SNMPv3 only

[secrets]
metadata-dsn = "<secret>"
telemetry-dsn = "<secret>"
```

The actual credentials file shall never be committed. Examples use placeholders only.

### 11.4 Validation rules

Validation shall catch at least:

- unknown keys unless explicitly allowed for forward compatibility;
- invalid durations, ranges, CIDRs, addresses, ports, OIDs, IANA timezones, and pattern syntax;
- duplicate names/UUIDs;
- missing references;
- unsupported storage profile combinations;
- unwritable spool/run paths;
- unsafe credential permissions;
- impossible threshold orderings;
- public dashboards enabled without publication controls;
- retention that exceeds a backend’s configured capacity warning;
- intervals below safe configured minimums;
- conflicting file/API ownership;
- invalid role or session settings.

### 11.5 Reload behavior

1. Parse all candidate files.
2. Resolve includes/`conf.d` and documented environment overrides.
3. Validate syntax and semantics.
4. Build a redacted effective configuration and diff.
5. Classify changes as live-reloadable, restart-required, or migration-required.
6. Apply live changes atomically.
7. Preserve the previous configuration on any failure.
8. Emit structured success/failure events with redacted details.

### 11.6 Configuration across upgrades

Operator configuration survives every upgrade without manual re-entry, even across breaking changes. The mechanism — overrides-only operator files, packaged defaults, versioned config migrations, and new-option reporting — is specified in section 28.4.

---

## 12. Web information architecture and UX specification

### 12.1 Global navigation

Authenticated navigation shall include:

- Overview
- Devices
- Interfaces
- WAN
- Sites
- Dashboards
- Health
- Search
- Admin (admin only)

The bar also holds the theme menu (UI-018).

A global search shall match device name/address/UUID, interface name/alias/description, site, carrier, circuit ID, tag, and group. A UUID matches only when it is typed whole (Appendix E.54). Search results are permission filtered. A search with one hit opens it.

Each site has a page. The pages of a site, a device and an interface start with their place (region, site, device, interface) as links, and Previous and Next go through the list that a person came from (Appendix E.62).

### 12.2 Overview dashboard

The authenticated default overview shall contain:

1. Device state summary with counts and freshness.
2. High-priority interfaces.
3. WAN circuits with current utilization/state.
4. Top utilization for the selected window.
5. Top errors for the selected window.
6. Collector/spool/database health.
7. Recent events: devices and watched ports that went down or came back (E.56), restarts, rediscoveries, identity reviews, and telemetry loss.
8. Quick filters for carrier, WAN, site, tag, and group, under **Browse**.

It has two views of the devices, with a switch: the devices in trouble by name, and squares by site (Appendix E.62).

Widgets shall link to filtered detail views when the user is authorized.

### 12.3 Device list

Required columns:

- state icon/text;
- display name;
- poll address;
- site;
- ICMP result/loss;
- SNMP state;
- uptime/continuity;
- active/monitored interface count;
- last successful observation;
- observation age/freshness;
- collector;
- tags;
- effective interval.

Two of these may share a cell, one above the other (Appendix E.59).

Required controls:

- search;
- status, site, collector, tag, group, and freshness filters;
- sortable columns;
- page size and pagination/virtual scrolling;
- compact/comfortable density;
- saved URL query state.

The default sort is Attention, Active, Offline/Retired as defined in section 7.7.

### 12.4 Device detail

Header:

- display name and state;
- poll address/address family;
- site/tags/groups;
- collector and latest poll age;
- admin state;
- comments;
- admin actions such as rediscover, edit metadata, and change state.

Summary cards:

- recent ICMP sent/received/loss;
- latency and jitter;
- SNMP request/response/timeout/partial status;
- `sysUpTime` with management-uptime disclaimer;
- `sysDescr`, `sysObjectID`, `sysName`, `sysLocation`, `sysContact`;
- configured/effective intervals and reason;
- discovery age/completeness;
- collection/quality warnings.

The page opens with the state in words, the actions, one line of facts and a strip of figures. The whole list of facts, the notes and the numbers are in parts that open below the interfaces (Appendix E.58).

Content:

- a ping strip for each collector, then the reachability graph;
- an interface table, sticky interfaces first;
- a table/graph view toggle; the graph view renders a compact traffic/error graph for each monitored interface after the summary, in the order of UI-006, with lazy loading/pagination for large devices;
- recent state/restart events;
- discovery/identity review information;
- per-collector comparison when more than one collector has data.

### 12.5 Interface list and detail

Interface list columns:

- sticky/WAN/tier indicators;
- name, alias, and description;
- admin/oper state;
- lifecycle/monitoring state;
- inbound/outbound bps and utilization;
- inbound/outbound pps;
- input/output error delta/rate;
- input/output dropped packets (E.57);
- effective capacity and source;
- addresses;
- observation age/quality;
- suppression reason where applicable.

Two of these may share a cell, or stand in a row that opens (Appendix E.59).

Interface detail contains, with the figures and the graphs first and the facts in parts that open (Appendix E.58):

- identity and circuit metadata;
- current values and freshness;
- traffic/utilization graph;
- packet-rate graph;
- error graph, with a graph of dropped packets under it (E.57);
- state timeline;
- quality/discontinuity markers;
- addressing and MAC details;
- identity history and prior `ifIndex` values;
- policy explanation;
- comments and tags;
- admin edit/reconciliation controls where authorized.

### 12.6 Graph behavior

All graphs shall:

- use the master time zone (TIME-002), named on the graph;
- show range presets 1h, 6h, 24h, 7d, 30d, 90d, and 400d;
- support a custom bounded range;
- show cursor time/value and series legend;
- preserve missing data as gaps;
- mark invalid baseline, restart, discontinuity, partial collection, and collector outage where practical;
- display units using SI network conventions (`kbit/s`, `Mbit/s`, `Gbit/s`);
- show exact values in accessible tooltips and a tabular summary;
- identify native versus rollup/downsampled resolution;
- avoid misleading line interpolation across long gaps;
- keep inbound and outbound visually distinct without relying only on hue;
- permit bounded CSV/JSON export for authorized users.

Traffic graphs shall optionally show the capacity as a reference line, or as one line for each direction when they differ (E.41 decision 16). Latency graphs shall show individual RTT distribution (“smoke”), median/summary line, and loss overlay. A person may choose a plainer drawing, the median line alone or steps of colour (Appendix E.58). One cursor moves over all the full graphs of a page.

### 12.7 Public dashboards

Public dashboards:

- are disabled globally by default;
- require an admin to publish each dashboard;
- include only interfaces explicitly eligible for public display;
- expose sanitized labels and metrics through separate public endpoints;
- have no authenticated navigation menu or private object links;
- show a clear data-freshness timestamp;
- support kiosk display;
- use cache and rate limiting;
- are covered by negative authorization tests;
- may be restricted by reverse proxy or IP allowlist.

### 12.8 Accessibility and visual semantics

- Red means confirmed attention/failure, amber means degraded/unknown, green means fresh healthy state, gray means administratively offline/retired.
- Every status includes text and icon.
- Keyboard users can reach all controls and graph summaries.
- Tables have proper headings and sortable-state announcements.
- Auto-refresh preserves keyboard focus and does not repeatedly announce unchanged content.
- Motion can be reduced through `prefers-reduced-motion`.
- Graphs include non-visual summaries and downloadable data.
- These meanings hold in every theme (UI-018). Words keep a contrast of 4.5 to 1, and edges and graph lines 3 to 1 (Appendix E.53).

### 12.9 Performance budgets

Under normal query load:

- server-rendered list/detail pages should return first HTML within 1 second p95 excluding intentionally large exports;
- dashboard API responses should be under 2 seconds p95 for bounded default windows;
- initial JS/CSS assets should remain intentionally small and locally cacheable;
- tables shall use server pagination or virtualized rendering rather than returning 100,000 interfaces to a browser;
- graph endpoints shall cap series and points.

---

## 13. Terminal UI specification

### 13.1 Invocation and connection

```text
vakr tui [--api-url URL] [--profile NAME] [--refresh SECONDS]
```

On the local monitoring server, the TUI shall default to a protected localhost/Unix-socket API path and a local read-only authentication mechanism. Remote API use requires explicit URL and credentials/token configuration. The TUI shall never read secret credential files.

### 13.2 Default screen

Header:

- product/version;
- selected collector/profile;
- current timezone/time;
- API/database/spool health summary;
- refresh indicator.

Device table:

- state;
- device;
- site;
- address;
- loss/latency;
- SNMP;
- interface counts;
- last poll age;
- collector.

Keys:

- `/` search;
- `f` filter;
- `s` sort;
- `r` refresh;
- `Enter` open device;
- `h` health;
- `?` help;
- `q` quit;
- arrow/PageUp/PageDown navigation.

### 13.3 Device screen

Show a compact summary followed by an interface table in the order of TUI-006. The interface table supports horizontal/column selection when terminal width is limited. Selecting an interface opens details and a compact Unicode sparkline/history summary; full interactive graphs remain a web feature.

### 13.4 Failure behavior

- API unavailable: show connection failure and local `doctor` command hint; do not show cached state as current without a stale label.
- Telemetry backend unavailable: show metadata plus explicit telemetry unavailability.
- Collector unavailable: show last observation age and unknown state.
- Narrow terminal: hide lower-priority columns while preserving state, name, rate, and age.

---

## 14. API surface

The exact route layout may evolve without changing semantics, but the initial API shall cover:

```text
GET    /api/v1/version
GET    /api/v1/health/live
GET    /api/v1/health/ready
GET    /api/v1/health/detail
GET    /api/v1/devices
POST   /api/v1/devices
GET    /api/v1/devices/{device_uuid}
PATCH  /api/v1/devices/{device_uuid}
POST   /api/v1/devices/{device_uuid}/rediscovery
GET    /api/v1/devices/{device_uuid}/history/reachability
GET    /api/v1/devices/{device_uuid}/interfaces
GET    /api/v1/interfaces
GET    /api/v1/interfaces/{interface_uuid}
PATCH  /api/v1/interfaces/{interface_uuid}
GET    /api/v1/interfaces/{interface_uuid}/history/traffic
GET    /api/v1/interfaces/{interface_uuid}/history/errors
GET    /api/v1/interfaces/{interface_uuid}/identity-history
POST   /api/v1/interfaces/{interface_uuid}/identity-resolution
GET    /api/v1/sites
GET    /api/v1/regions                              # and /regions/{region_uuid} (E.41)
GET    /api/v1/tags
GET    /api/v1/groups
GET    /api/v1/policies
POST   /api/v1/policies/explain
GET    /api/v1/dashboards
POST   /api/v1/dashboards
GET    /api/v1/dashboards/{dashboard_uuid}
PATCH  /api/v1/dashboards/{dashboard_uuid}
DELETE /api/v1/dashboards/{dashboard_uuid}            # M4 (E.31 #17)
GET    /api/v1/dashboards/{dashboard_uuid}/view       # M4: every widget resolved (E.31 #17)
GET    /api/v1/dashboards/templates/{page}            # a standard page as a body to copy (E.61 #18)
GET    /api/v1/dashboards/choices                     # terms for the editor's search (E.61 #20)
POST   /api/v1/dashboards/preview                     # a page that is not saved (E.61 #20)
POST   /api/v1/dashboards/{dashboard_uuid}/publish    # deferred with public dashboards (27.4)
GET    /api/v1/collectors
GET    /api/v1/collectors/{collector_uuid}/health
GET    /api/v1/operations
GET    /api/v1/operations/{operation_uuid}
POST   /api/v1/operations/{operation_uuid}/cancel     # a queued rediscovery (E.49 #20)
GET    /api/v1/events
POST   /api/v1/imports/inventory
GET    /api/v1/exports/{operation_uuid}
GET    /api/v1/stream/current-state       # authenticated SSE
GET    /public/v1/dashboards/{opaque_slug}
GET    /public/v1/dashboards/{opaque_slug}/data
```

Administrative routes require admin authorization and audit events. Read endpoints enforce object visibility and query bounds.

---

## 15. Security architecture and threat controls

### 15.1 Trust boundaries

Trust boundaries include:

- browser/TUI/API clients;
- reverse proxy;
- API/web process;
- collector processes with network access;
- ICMP process with raw-socket capability;
- credential provider;
- metadata database;
- telemetry database;
- local durable spool;
- public dashboard endpoints;
- external integration readers.

Document a threat model covering credential theft, SQL/command injection, SSRF-like target abuse, public data leakage, session attacks, malicious regex/input, denial of service, spool tampering, dependency compromise, and privilege escalation.

### 15.2 Credential handling

- Device records store only credential references.
- Resolve credentials immediately before session creation and keep them in memory for the shortest practical time.
- Credential value objects shall implement redacted representations.
- Never include secrets in dataclass/model default `repr`.
- File provider shall require root/service ownership and restrictive permissions, with configurable strict rejection.
- Future Vault/secret-store providers implement the same resolver port.
- Rotation shall not require rewriting device records.

### 15.3 Process privilege separation

- API/web, ingestion, and maintenance run without raw-socket capability.
- By default no component receives `CAP_NET_RAW`; ICMP uses unprivileged datagram sockets (ICMP-012). Where the documented fallback is used, only the collector unit receives it.
- Services use dedicated users/groups and restrictive filesystem permissions.
- The spool directory is writable only by ingestion/collector identities that require it.
- Database credentials are scoped per service role.

### 15.4 Web controls

- Secure cookies, CSRF, content security policy, frame restrictions, MIME sniffing protection, referrer policy, and safe cache headers.
- HTML escaping remains on: Svelte escapes interpolated text, and `{@html}` is forbidden by lint (ADR-035).
- State-changing methods are not exposed as GET.
- Public pages use a separate template/context allowlist.
- Reverse-proxy header trust is explicit.
- No dynamic external script execution or public CDN dependency.

### 15.5 Network target guardrails

Because admins intentionally configure network destinations, polling is a controlled network-capable function. The platform shall nevertheless:

- validate address/port syntax;
- apply configured CIDR allow/deny policy;
- reject multicast/unspecified/broadcast targets;
- deny known metadata-service addresses by default;
- cap per-target and global request rates;
- record who added/changed a target;
- avoid invoking shell commands with target input;
- make any future device-CLI function a separately reviewed non-goal/extension.

---

## 16. Operations, packaging, backup, and recovery

### 16.1 Development and build tools

- Python, latest stable (3.15 at this revision), pinned in `.python-version`.
- Go, latest stable (1.27 at this revision), only for components admitted under section 24 and for build tooling such as `nfpm`.
- Astral `uv` (latest) for environment, dependency locking, build, and command execution.
- `ruff format` and `ruff check` (latest).
- `ty` (latest) for static type checking.
- `pytest` for tests.
- `nfpm` for `.deb` (and later `.rpm`) packaging from one spec (PKG-001).
- `tools/check-updates` to report newer Python, Go, tool, dependency, GitHub Action, builder-image, and vendored-asset versions (TOOLS-001), and to gate each release on them (TOOLS-005).
- Property-based tests for calculation/reconciliation modules where valuable.
- A pinned front-end dependency lock or vendored artifact manifest.
- Secret, dependency, license, and SBOM tooling in CI.

Direct dependencies shall be pinned in `uv.lock`. Add a dependency only when it is maintained, narrowly scoped, licensed compatibly, and simpler/safer than implementing the behavior locally.

### 16.2 Packaging

Release artifacts shall include:

- the `.deb` package for Ubuntu 26.04 LTS amd64 (MVP), and later the `.rpm` (PKG-006);
- `SHA256SUMS` and its detached signature `SHA256SUMS.sig`, which self-update verifies (UPD-001, ADR-026);
- Python wheel and source distribution;
- locked dependency metadata;
- systemd unit files;
- sample configuration;
- migration bundles;
- static web assets;
- SBOM;
- checksums;
- release notes and upgrade instructions.

A development Compose environment may start PostgreSQL, TimescaleDB, ClickHouse, and simulators. Native systemd installation remains the production reference.

### 16.3 Startup preflight

Before normal discovery/polling, validate:

- configuration and references;
- service user and directory ownership;
- credential file permissions;
- spool writability, free space, and segment compatibility;
- metadata schema compatibility;
- telemetry schema compatibility;
- required database connectivity for the selected profile;
- collector UUID uniqueness;
- time synchronization health;
- ICMP capability;
- bind addresses/ports;
- static asset and template availability.

A failed preflight exits before discovery and writes a clear operator-facing error to stderr/journald without secrets.

### 16.4 Graceful shutdown

1. Mark service draining.
2. Stop scheduling new polls.
3. Allow active polls a configured grace period.
4. Cancel remaining network operations safely.
5. Convert completed results to canonical observations.
6. Flush bounded memory queues to durable spool.
7. Finish or checkpoint active batch writes.
8. Close network/database resources.
9. Exit within the systemd stop timeout.

### 16.5 Backup scope

Backups shall cover:

- PostgreSQL or SQLite metadata/control database;
- configuration files;
- protected credentials using an operator-controlled secure method;
- ClickHouse/TimescaleDB telemetry according to deployment policy;
- dashboard definitions and audit history;
- spool only when required during an active outage or migration.

Documentation shall state that a metadata backup without credentials cannot poll devices, and a credential backup requires stronger handling than ordinary metadata.

### 16.6 Restore and disaster recovery

Required runbooks:

- restore metadata to a clean installation;
- restore/reconnect telemetry storage;
- recover/replay valid spool segments;
- rebuild current-state projections;
- rotate lost credentials;
- replace a collector while preserving or intentionally changing collector identity;
- recover from partial migration;
- verify data and identity consistency after restore.

### 16.7 Upgrade policy

- Run validation and backup checks before migration.
- Stop or drain affected writers when required.
- Apply metadata and telemetry migrations in documented order.
- Preserve spool readability across supported upgrades.
- Run post-upgrade consistency and smoke tests.
- Publish downgrade limitations; destructive schema downgrades are not assumed possible.

---
## 17. Coding, maintainability, and teaching standards

### 17.1 Core design rules

- **DRY:** one canonical implementation for counter math, status derivation, policy evaluation, authorization, time conversion, repository mapping, and graph aggregation. Do not duplicate these rules in API, web, and TUI layers.
- **SRP:** modules, classes, and functions have one reason to change. Network transport, parsing, domain decisions, persistence, and presentation remain separate.
- **KISS:** prefer explicit data flow and small typed functions over metaprogramming, implicit global state, framework magic, or premature distributed infrastructure.
- Favor pure functions for calculations, reconciliation scoring, state derivation, policy matching, and aggregation.
- Use dependency injection through constructors/factories, not service-locator globals.
- Use explicit enums/value objects instead of stringly typed state.
- Use bounded queues/semaphores and context managers for resources.
- No blocking network or database calls on an asyncio event loop.
- Use monotonic clocks for deadlines/sleeps and UTC wall time for observations.
- Do not catch broad exceptions without re-raising, translating to a typed error, or recording a justified terminal outcome.
- Do not use exceptions for normal state transitions.
- Do not log and re-raise the same error at every layer; log once at the owning boundary with stable context.
- Use f-strings, modern type hints, `pathlib`, dataclasses/value objects where appropriate, and explicit return types.
- Avoid mutable default arguments, hidden I/O, and import-time side effects.

### 17.2 File size and complexity

- Authored production files under `src/` and `tools/` shall target no more than 300 physical lines, including docstrings and comments.
- A CI check shall fail files over 300 lines unless the path is listed in `docs/architecture/loc-exceptions.md` with reason, owner, decomposition analysis, and expiry/review milestone.
- Generated artifacts, vendored assets, and migration snapshots may be excluded but shall be clearly identified.
- Functions should normally remain under 50 lines and cyclomatic complexity at or below 10.
- A long function is a design smell even if its file is under 300 lines.
- Tests should also be split for readability; fixture data files may be larger.

### 17.3 Module-level docstrings

Every authored Python module shall start with a Google-style docstring containing the items below. Authored shell scripts, JavaScript modules, and other executable support scripts shall begin with an equivalent comment header covering purpose, network/operational context, dependencies, safety considerations, and a usage example.

Python module docstrings shall contain:

1. High-level purpose.
2. Real-world network engineering context.
3. Architectural boundary/responsibility.
4. Important dependencies and why they are used.
5. Safety/quality considerations where relevant.
6. A small usage example that is valid for the module’s intended audience.

Template:

```python
"""Collect and normalize ICMP reachability samples for managed devices.

This module is used by network monitoring workers to send a bounded group of
ICMP Echo probes to a router or switch management address. It converts raw
probe results into the canonical reachability observation consumed by storage,
web, and TUI components. Keeping transport details separate from latency math
allows the calculations to be tested without network access.

Dependencies:
    asyncio: Coordinates probe deadlines without blocking other device polls.
    vakr.telemetry: Provides the backend-neutral observation model.

Network safety:
    Target addresses are validated before a socket is opened, and probe
    concurrency is bounded so an inventory mistake cannot create an
    uncontrolled traffic burst.

Example:
    >>> result = await collector.collect(device_ip="192.0.2.10")
    >>> result.received_count
    5
"""
```

### 17.4 Function and method docstrings

Every authored function, async function, method, constructor with behavior, callback, and test helper shall have a detailed Google-style docstring. It shall explain behavior in plain language and include `Args`, `Returns`, and `Raises` sections. When a section has no entries, state `None` rather than omitting it. Generator/coroutine behavior shall be explained.

Network-facing argument descriptions shall state the operational meaning, for example:

```python
def calculate_rate(
    current_octets: int,
    previous_octets: int,
    elapsed_seconds: float,
) -> float:
    """Calculate an interface traffic rate from two valid SNMP counters.

    The function converts the change in a router or switch interface octet
    counter into bits per second. Callers must validate reboot, discontinuity,
    and counter-width conditions before using this function so a reset is not
    rendered as a bandwidth spike.

    Args:
        current_octets (int): Current cumulative octet counter read from the
            monitored network interface.
        previous_octets (int): Prior cumulative octet counter for the same
            persistent interface identity and collector.
        elapsed_seconds (float): Actual time between the two successful SNMP
            observations, not the configured polling interval.

    Returns:
        float: Calculated traffic rate in bits per second.

    Raises:
        ValueError: If the elapsed time is not positive or a counter is
            negative.
    """
```

Docstrings shall not claim an exception that the function cannot raise, and they shall be updated with behavior changes.

### 17.5 Class and data-model docstrings

Every public class, protocol, enum, exception, and dataclass shall document:

- its network/domain meaning;
- ownership/lifecycle;
- important invariants;
- whether instances are mutable;
- units and sentinel/null semantics for fields;
- thread/async safety where relevant.

### 17.6 “What and why” comments

Inline comments shall explain non-obvious intent and guardrails, not narrate syntax.

Good examples:

```python
# Use the persistent interface UUID rather than ifIndex so a router reboot that
# renumbers interfaces does not split one circuit's history into two graphs.
```

```python
# Bound per-device SNMP concurrency to one PDU because many access switches have
# weak agents that time out or drop replies when parallel requests arrive.
```

```python
# The context manager closes the SNMP transport even when a timeout is raised,
# preventing file-descriptor leaks during a widespread network outage.
```

```python
# Normalize surrounding whitespace from operator-managed inventory before
# validation so an accidental trailing space does not become a different DNS
# name or credential reference.
```

Bad examples:

```python
# Loop over devices.
# Add one to the counter.
# Return the result.
```

Comments shall explain why `try/except`, a context manager, a bounded queue, a lock, a data structure, or a validation step matters to network reliability or software correctness.

### 17.7 Error handling

- Network timeouts, connection drops, malformed SNMP values, partial responses, and database outages are expected typed outcomes.
- Catch the narrowest practical exception at the boundary that can make a domain decision.
- Translate library errors into stable internal error codes without losing safe diagnostic context.
- Preserve successful partial data.
- Never include credential objects or raw secret-bearing command/config text in exceptions.
- Retry only idempotent operations with bounded attempts, deadlines, and jitter/backoff where appropriate.
- Use context managers to close sockets, files, database sessions, and temporary resources.

### 17.8 Type, lint, and code-quality gates

Required CI gates:

- `ruff format --check`
- `ruff check`
- `ty check`
- docstring presence/style check
- source line-count check
- cyclomatic-complexity check
- `pytest` test suites by layer
- coverage report
- secret scan
- dependency vulnerability scan
- license policy scan
- SBOM generation validation
- configuration example validation
- migration tests
- documentation link/example tests

Overall line coverage shall be at least 90%. Critical pure logic—counter math, interface reconciliation, scheduling calculations, policy precedence, auth decisions, and spool replay—shall target at least 95% branch coverage. Coverage numbers do not replace scenario-based tests.

### 17.9 Logging rules

Structured log records shall include, when applicable:

- stable event ID;
- component;
- collector/worker/device/interface/poll/operation UUIDs;
- safe target descriptor;
- attempt number;
- duration;
- outcome/quality;
- request ID;
- exception class and redacted message.

Do not log every successful metric or varbind at normal levels. DEBUG logging must remain bounded and redact secrets.

### 17.10 Educational codebase requirements

The repository shall include:

- a glossary of SNMP, ICMP, counters, rates, jitter, rollups, and scheduling terms;
- architecture diagrams and data-flow explanations;
- a “build a small collector” tutorial using the same domain models;
- deterministic network simulators and sample captures/fixtures;
- annotated examples of asyncio concurrency and cancellation;
- tutorials explaining counter wrap/discontinuity and interface identity;
- a Lite-profile lab that runs without enterprise databases;
- exercises with expected tests rather than hidden production-only knowledge;
- documentation that distinguishes protocol evidence from assumptions.

---

## 18. Documentation requirements

### 18.1 Required documents

- `README.md` — mission, quick start, scope, screenshots, supported profiles.
- `docs/features.md` — features of the current release by functional area, what is planned, and a comparison with MRTG and SmokePing (owner, 2026-10-28).
- `docs/architecture/overview.md` — processes, boundaries, data flow.
- `docs/architecture/storage.md` — repository ports and backend semantics.
- `docs/architecture/scheduler.md` — phases, cadence, no-overlap behavior.
- `docs/architecture/identity.md` — device/interface identity and reconciliation.
- `docs/architecture/quality-states.md` — missing, stale, partial, unknown, and failure semantics.
- `docs/operations/install.md` — supported Ubuntu installation.
- `docs/operations/configuration.md` — every option, default, precedence, ownership, and reload behavior.
- `docs/operations/credentials.md` — provider, permissions, rotation, redaction.
- `docs/operations/systemd.md` — units, lifecycle, logs, limits.
- `docs/operations/backup-restore.md` — all supported backends.
- `docs/operations/upgrade.md` — migrations and rollback limitations.
- `docs/operations/capacity.md` — scale model, storage sizing, metrics, warning signs.
- `docs/operations/troubleshooting.md` — device versus collector versus database failures.
- `docs/api/` — OpenAPI, examples, pagination, history semantics, public API.
- `docs/oid-catalog/` — OIDs, types, stages, fallback, caveats.
- `docs/tutorials/` — teaching labs.
- `docs/adr/` — decisions.
- `docs/traceability.md` — requirement -> code -> tests -> docs.
- `SECURITY.md` — reporting and supported security releases.
- `CONTRIBUTING.md` — setup, style, testing, docstring/comment standards.

### 18.2 ADR format

Every ADR shall include:

- title/status/date;
- current requirement/context;
- decision;
- alternatives;
- rationale;
- benefits;
- risks;
- security impact;
- performance impact;
- compatibility/migration impact;
- test changes;
- documentation changes;
- rollback/revisit criteria.

### 18.3 Operator-language requirements

Documentation and UI text shall explicitly explain:

- reachability versus SNMP availability;
- management uptime versus chassis uptime;
- current state versus stale/unknown state;
- device failure versus collector failure;
- missing data versus zero;
- native versus rollup resolution;
- capacity denominator used for utilization;
- why a rate is unavailable after a reset/discontinuity;
- why an interface is suppressed;
- why public dashboards expose less information.

---
## 19. Required test plan and progress gates

A test is mandatory when marked in the tables below. Tests shall be deterministic unless explicitly classified as performance/endurance. Simulator seeds, time sources, and database fixtures shall be reproducible. A requirement is not complete until its mapped tests pass in CI and, where applicable, on the supported Ubuntu validation hosts.

### 19.1 Foundation, code quality, and documentation tests

| Test ID | Layer | Scenario | Required pass condition | Primary requirements |
|---|---|---|---|---|
| QG-001 | CI | Format and lint all authored Python | `ruff format --check` and `ruff check` pass with no unexplained global ignores | Coding 17.1, 17.8 |
| QG-002 | CI | Static typing | `ty check` passes for production and typed test support code | ARCH-001, Coding 17.8 |
| QG-003 | CI | Module/function/class docstrings | Every authored module and function/method/class has required Google-style sections; examples parse | Sections 17.3-17.5 |
| QG-004 | CI | Production file length | No unapproved authored `src/` file exceeds 300 physical lines | Section 17.2 |
| QG-005 | CI | Complexity | No unapproved function exceeds configured complexity; report is stored as artifact | Section 17.2 |
| QG-006 | CI | Unit/branch coverage | Overall >=90% line coverage and critical modules >=95% branch coverage | Section 17.8 |
| QG-007 | CI | Secret scan | Repository history/current tree and test artifacts contain no real secrets | SEC-003, SEC-017 |
| QG-008 | CI | Dependency/license/SBOM | No unapproved critical vulnerability or incompatible license; SBOM is generated | SEC-017 |
| QG-009 | Docs | Documentation links/examples | Internal links resolve; shell/Python/TOML examples validate or execute in test mode | DOC requirements |
| QG-010 | Build | Clean locked install | A clean Ubuntu runner installs from lockfile and builds wheel/sdist reproducibly | PROD-005, Section 16 |
| QG-011 | Packaging | Release artifact contents | Units, migrations, static assets, sample config, SBOM, checksums, and notices are present | Section 16.2 |
| QG-012 | Traceability | Requirement mapping | Every mandatory requirement maps to at least one code location, test, and document or an approved deferred decision | Section 1, completion criteria |
| QG-013 | Development, CI | Concurrent test runs | `make test` runs the full suite on parallel workers, one per idle CPU within the free memory and a cap. A busy small host (8 CPUs or fewer) is checked again each poll period, for at most 10 minutes, then the run starts anyway; a busy larger host starts at once. Coverage is combined over every worker, and the QG-006 gate still applies. The browser tests run on several Playwright workers, each spec file on fresh servers. The defaults are in Appendix E.40 | Section 17.8, QG-006 |
| QG-014 | Development | Changed-area test runs | `make test-changed` runs only the test files that cover a change to a tool, a document, or a test file since a base ref, and every test for any other change. It never misses a test that names the changed file. It is not a gate: `make check` and CI run the full suite | Section 17.8, Appendix E.40 |
| QG-015 | CI | Lint all tracked shell scripts | `shellcheck` passes on every tracked `*.sh` file and every tracked file whose first line runs `sh`, `bash` or `dash`, at every level; a note that must stay is disabled on the line above, with its reason. `make check` runs it, and fails where shellcheck is missing | Section 17.8, Appendix E.49 |

### 19.2 Configuration, inventory, credential, and security tests

| Test ID | Layer | Scenario | Required pass condition | Primary requirements |
|---|---|---|---|---|
| CFG-001 | Unit | Configuration precedence | Defaults, base file, lexical `conf.d`, allowed environment, and CLI resolve in documented order; source is inspectable | CONF-006 |
| CFG-002 | Integration | Invalid reload | Invalid candidate is rejected; active configuration and healthy processes remain unchanged | CONF-003, CONF-004, TEST-008 |
| CFG-003 | Integration | Atomic live reload | Reloadable settings change together or not at all; poll scheduling remains coherent | CONF-003, CONF-010 |
| CFG-004 | Unit | Reference integrity | Missing site, credential, policy, dashboard, group, or device references fail with field/location detail | CONF-009 |
| CFG-005 | Unit | Pattern safety | Invalid glob/regex, oversized pattern, or match timeout is rejected/contained | POLICY-005, SEC-019 |
| CFG-006 | Integration | File/API ownership conflict | API cannot modify file-managed fields; duplicate source ownership fails validation | META-008, CONF-008 |
| CFG-007 | Integration | File removal behavior | Removing a file-managed device disables rather than deletes it; explicit prune dry-run lists history impact | META-009, CONF-008 |
| CFG-008 | CLI | Config validation | `vakr config validate` checks syntax, semantics, permissions, paths, and selected backend combination without polling | CONF-009 |
| CFG-009 | CLI | Policy explain | Given device/interface fixtures, explain output identifies every matched rule and final action deterministically | POLICY-004, POLICY-006 |
| CFG-010 | Import | Inventory dry-run | CSV/TOML import reports creates/updates/conflicts/errors without changing storage | META-010 |
| CFG-011 | Import | Idempotent import | Reapplying the same import creates no duplicates or unintended changes | META-010 |
| CFG-012 | Unit | Region rules | A loop, a 17th level, a repeated name in one parent, and the retirement of a region with a site or a region in use are refused, each with the reason; a filter includes inner regions | META-014 |
| CFG-013 | Unit | Site codes and references | A repeated code is refused without regard to case; a blank code stays blank; two sites of one name in two regions are told apart by code or path, and the bare name is refused naming both paths | META-015 |
| CFG-014 | Unit | Circuit fields | Rates keep two decimals, and a third decimal is refused, in every way a circuit can be changed; a blank rate stays blank in storage and in every answer | META-007 |
| CFG-015 | Integration | Migration to regions and codes | Region texts become records with the same IDs on both nodes, repeated codes are cleared, and devices keep their sites | META-014, META-015, MIG-002 |
| CFG-016 | Unit | Reading a bundle | Every valid example of the shared format is read. Every invalid one is refused, but for those whose mistake is an unknown field or word (E.43 #3) or is in a record that vakr passes over; the test lists each with its reason. A bundle that is cut off, too large, of mode `changes`, or for another audience is refused whole. An unknown field is ignored, and its name alone is logged | META-017 |
| CFG-017 | Unit | Interface names | Every test vector of the shared format holds in files, imports, claims and the source; the forms marked as proposed are left out | META-024 |
| CFG-018 | Integration | What hirdir says, and what vakr does | Each row of the first table of E.43 gives its result. A replaced `hid` keeps the device's `id` and history. A second apply of the same bundle changes nothing | META-016, META-018, META-009 |
| CFG-019 | Integration | The first match | A match that is not unique is named and not proposed; nothing is joined before a person confirms it; a confirmed device keeps its `id`, history, credential and tags, with no gap in its polls; an unmatched one is still polled | META-019 |
| CFG-020 | Contract | Who decides | Each field of the second table of E.43 is refused or allowed as it says, in the API, the command line and the web UI, with a source and without one; the stricter of two states counts, whichever side set it | META-020, META-021 |
| CFG-021 | Integration | A bundle over HTTPS | A wrong token, a busy hirdir and a redirect to another host each leave the inventory as it was, with the reason. The other host gets no token, and no message, log or file holds one | META-017, SEC-003 |
| CFG-022 | Integration | Applying without a person | `auto` does nothing before a first plan was applied by hand; a plan over the share waits, and the health check warns; `auto` with no allowed networks is refused | META-022, SEC-015 |
| CFG-023 | Contract | The report | Each row of the third table of E.43 gives its status, a device with no fresh reading has a row with none, a device that hirdir took away from vakr has no row, a stack goes in the file of device groups, and the rows fit hirdir's OpenAPI document | META-023 |
| CFG-024 | Integration | Leaving a source | `vakr inventory adopt` opens every field, keeps each device's state and each `hid`, and leaves no gap in the polls | META-020 |
| CFG-025 | System | vakr with the real hirdir | A pair of packaged nodes and hirdir's own package, over HTTPS (`make hirdir-test`). A vakr that runs already joins hirdir and misses no poll. The hourly unit pulls, applies and reports under its hardening. A replacement, a cleared box and a large stop end as E.43 says. A hirdir that is stopped before a pull, killed in the middle of an apply, or frozen costs one run and no poll. After the loss of the primary the new one goes on. The old one changes nothing when it comes back, and its readings don't count for the report. `vakr inventory adopt` ends the link. No token is in a log | META-017, META-018, META-019, META-020, META-022, META-023, MPOS-003, SEC-003 |
| CRED-001 | Security | Credential file permissions | Unsafe owner/mode is rejected in strict production mode and clearly warned in development mode | SEC-002, SEC-016 |
| CRED-002 | Security | Redaction corpus | Secrets do not appear in repr, logs, exceptions, API, diagnostics, audit, or support bundle under forced failures | SEC-003, SEC-020 |
| AUTH-001 | Unit | Role authorization matrix | Admin/operator/anonymous decisions match every protected use case | SEC-005, SEC-006, UI-007 |
| AUTH-002 | Integration | Session security | Login rotates session, cookies have required flags, idle/absolute expiry and logout/revocation work | SEC-009, SEC-010 |
| AUTH-003 | Security | CSRF | Missing/invalid CSRF blocks every browser state-changing operation | SEC-011 |
| AUTH-004 | Security | Login throttling | Repeated failures trigger configured rate limit/progressive delay and audit without leaking account existence | SEC-012 |
| AUTH-005 | Security | Public dashboard isolation | Anonymous client cannot enumerate private dashboards, private devices, hidden fields, or authenticated links | SEC-014, DASH-008, DASH-009 |
| AUTH-006 | Security | Forwarded-header trust | Spoofed headers from untrusted source do not alter client scheme/IP/auth assumptions | SEC-013 |
| NETSEC-001 | Security | Target address policy | Denied CIDRs, multicast, unspecified, broadcast, and metadata-service targets are rejected unless explicitly allowed | SEC-015 |
| NETSEC-002 | Security | Command injection guard | Malicious address/name/OID/pattern values never reach a shell; validation returns safe error | SNMP-019, SEC-019 |
| AUDIT-001 | Integration | Administrative audit | All required admin/security actions create complete redacted audit events with actor, object, result, request ID | SEC-018 |

### 19.3 Metadata and telemetry adapter contract tests

| Test ID | Layer | Scenario | Required pass condition | Primary requirements |
|---|---|---|---|---|
| DB-001 | Contract | Metadata CRUD parity | SQLite and PostgreSQL adapters produce equivalent domain behavior for devices, interfaces, sites, tags, groups, policies, and dashboards | STORE-001, ARCH-001 |
| DB-002 | Contract | Transaction rollback | Failed unit of work commits no partial metadata changes on SQLite or PostgreSQL | Section 5.2 |
| DB-003 | Contract | Optimistic conflict | Concurrent metadata edits produce a defined conflict rather than silent overwrite | META-008, Audit |
| DB-004 | Contract | Telemetry write/query parity | SQLite, TimescaleDB, and ClickHouse preserve IDs, nulls, sentinels, quality, gaps, and ordering | STORE-002, STORE-013 |
| DB-005 | Contract | Current-state semantics | Each backend selects the same latest valid observation and reports age/quality | STATE-001, STATE-003 |
| DB-006 | Contract | Native/rollup boundary | Query spanning day-30 boundary returns ordered non-duplicated points and discloses resolution | STATE-005, STORE-012 |
| DB-007 | Contract | Public identifiers | No API read model exposes backend row IDs | API-002 |
| DB-008 | SQLite | WAL/single-writer contention | Concurrent readers plus bounded writer complete without corruption or unbounded lock failures | Section 5.3 |
| DB-009 | SQLite | 24-hour retention | Lite purge removes only expired telemetry, preserves metadata/current behavior, and reports reclaimed range | Lite profile, RET-007 |
| DB-010 | Timescale | Hypertable/retention/compression | Migrations create expected hypertables/policies and queries preserve required semantics | Section 5.4 |
| DB-011 | ClickHouse | Bulk insert shape | Enterprise writer uses batches, not per-metric writes; part/insert counts stay within benchmark limits | STORE-003, STORE-011 |
| DB-012 | ClickHouse | Latest-state rebuild | Drop/rebuild projection from authoritative observations yields equivalent current state | STATE-002 |
| DB-013 | Integration | Read-only roles | Reader/integration roles cannot mutate; writer cannot perform migration/admin operations | SEC-008 |
| MIG-001 | Migration | Fresh install | Every selected profile migrates empty databases to current schema and starts | Section 5.6 |
| MIG-002 | Migration | Supported upgrade paths | Each supported prior schema upgrades with preserved IDs/data and documented duration | Section 5.6 |
| MIG-003 | Migration | Interrupted migration | Restart detects/resumes or clearly blocks partial migration without silent corruption | Section 5.6 |
| MIG-004 | Migration | Future schema | Older binary refuses unsupported future schema with actionable message | Section 5.6 |
| MIG-005 | Migration | Destructive gate | Destructive operation requires backup confirmation and explicit operator action | Section 5.6 |

### 19.4 ICMP, SNMP, rate, uptime, and discovery tests

| Test ID | Layer | Scenario | Required pass condition | Primary requirements |
|---|---|---|---|---|
| ICMP-T01 | Unit | Five successful probes | Raw RTTs and min/avg/median/max/jitter/loss are exact | ICMP-001 through ICMP-010 |
| ICMP-T02 | Unit | 2/5 success | `-1` excluded; SNMP eligible in default strategy; loss and state correct | ICMP-004 through ICMP-008 |
| ICMP-T03 | Unit | 1/5 success | Observation persists; default SNMP is skipped; summary nullable where required | ICMP-007, ICMP-010 |
| ICMP-T04 | Unit | 0/5 success | Five `-1` values, 100% loss, no latency/jitter summary, correct state | ICMP-004, ICMP-005 |
| ICMP-T05 | Integration | `snmp_fallback` | 0/5 ICMP followed by SNMP success remains ICMP failed/impaired but SNMP reachable | ICMP-013, SNMP-013 |
| ICMP-T06 | Integration | IPv4 and IPv6 | Both families collect with source/target context and equivalent math | ICMP-011 |
| ICMP-T07 | Security | Capability isolation | Only ICMP service has raw-socket capability; API/web cannot open raw socket | ICMP-012, SEC-004 |
| SNMP-T01 | Simulator | SNMPv2c discovery | Mandatory system/interface/IP fields are parsed and stored with completeness | SNMP-001, DISC-004 through DISC-008 |
| SNMP-T02 | Simulator | SNMPv3 authPriv discovery | SHA-2/AES fixture succeeds; secrets are absent from diagnostics | SNMP-002, SNMP-003, SEC-003 |
| SNMP-T03 | Simulator | Stage 1 exact OIDs | Known interfaces use exact state OIDs and no full IF-MIB walk | SNMP-004, SNMP-005 |
| SNMP-T04 | Simulator | Stage 2 eligibility | Only current up/up interfaces receive counter requests | SNMP-006 |
| SNMP-T05 | Simulator | HC preferred/fallback | HC counters are used when available; 32-bit fallback used and recorded when not | SNMP-007, SNMP-010 |
| SNMP-T06 | Unit/Simulator | Packet aggregation | Six component counters produce exact aggregate in/out totals; components are not persisted | SNMP-008 |
| SNMP-T07 | Simulator | Unsupported OID memory | Unsupported capability is cached and not queried each cycle; re-probe path works | SNMP-010, DISC-009 |
| SNMP-T08 | Simulator | Timeout and one retry | Attempt count, latency, timeout state, and final quality match configured budget | SNMP-011, SNMP-018 |
| SNMP-T09 | Simulator | Partial response | Successful varbinds persist and missing fields are individually quality flagged | SNMP-014 |
| SNMP-T10 | Simulator | tooBig/fragmentation | Batch is reduced and retried within budget without per-device parallel PDUs | SNMP-012, SNMP-017 |
| SNMP-T11 | Unit | Transport/config normalization | Port, address family, context, and source address validate and reach adapter correctly | SNMP-016 |
| SNMP-T12 | Async | Event-loop non-blocking | Slow SNMP fixture does not block independent timers/tasks beyond threshold | SNMP-015, OBS-007 |
| DISC-T01 | Integration | Initial discovery | Device without inventory receives discovery and persistent interface UUIDs | DISC-001, META-002 |
| DISC-T02 | Integration | Scheduled rediscovery | 24-hour default and override schedule produce correct due times | DISC-002 |
| DISC-T03 | Integration | Manual rediscovery operation | API returns operation ID immediately; progress/result and audit are correct | DISC-003, DISC-010 |
| DISC-T04 | Simulator | Partial IP-MIB failure | Interface inventory remains; address completeness is partial, not empty success | DISC-008, SNMP-014 |
| DISC-T05 | Integration | Suppressed interface discovery | Suppressed interface remains in inventory with effective rule explanation | DISC-007, POLICY-004 |
| UP-T01 | Unit | Continuous uptime after gap | Prior uptime + elapsed time yields `CONTINUOUS` within tolerance | UPTIME-002 |
| UP-T02 | Unit | Management reset | Lower/inconsistent uptime yields `RESET_DETECTED` with evidence | UPTIME-002, UPTIME-005 |
| UP-T03 | Unit | TimeTicks wrap | Legitimate wrap is classified without false restart | UPTIME-004 |
| RATE-T01 | Unit | Normal 64-bit rate | Actual elapsed time yields exact bps/pps/error rate | RATE-001, RATE-006, RATE-007 |
| RATE-T02 | Unit | First sample | Raw counters stored; all derived rates unavailable; baseline established | RATE-003, RATE-004 |
| RATE-T03 | Unit | Counter discontinuity/reboot | Rate unavailable and no spike | RATE-003, RATE-004 |
| RATE-T04 | Unit | Plausible 32-bit wrap | Correct delta accepted only with consistent evidence | RATE-005 |
| RATE-T05 | Unit | Implausible decrease | Baseline invalidated; no wrap/spike | RATE-003, RATE-005 |
| RATE-T06 | Unit | Excessive sample gap | Rate unavailable and quality reason recorded | RATE-003 |
| RATE-T07 | Unit | Counter family switch | HC/legacy change invalidates one interval | RATE-003 |
| RATE-T08 | Unit | Utilization denominator | The order override, circuit rate, circuit port speed, ifHighSpeed, ifSpeed, and its label, are correct in each direction; inbound uses the download rate and outbound the upload rate; a blank rate takes the circuit's port speed | RATE-008, RATE-010 |
| RATE-T09 | Unit | Implausible over-capacity | Value retained and quality flagged according to policy, not silently clipped | RATE-009 |
| RATE-T10 | Integration | Burst above a circuit's rate | Utilization reads above 100%; the stored sample has no over-capacity flag; a counter wrap is judged by the line rate alone | RATE-005, RATE-008, RATE-009 |

### 19.5 Interface identity and lifecycle tests

| Test ID | Layer | Scenario | Required pass condition | Primary requirements |
|---|---|---|---|---|
| IFID-T01 | Unit | Unchanged interface | Same UUID retained with exact outcome | IFID-001 through IFID-003 |
| IFID-T02 | Unit | ifIndex renumber | Strong name/MAC/IP evidence retains UUID and records prior index | IFID-001, IFID-005 |
| IFID-T03 | Unit | Description/alias change | Cosmetic metadata change does not split identity | IFID-002 |
| IFID-T04 | Unit | Duplicate/invalid MAC | MAC is weakened/ignored; no false merge | IFID-008 |
| IFID-T05 | Unit | Ambiguous candidates | No auto-merge; review record created with evidence | IFID-004, IFID-007 |
| IFID-T06 | Unit | Probable candidate | Historical data remains separate until admin confirms | IFID-003, IFID-004 |
| IFID-T07 | Integration | Admin resolution | Confirm/new decision updates mapping/history and creates audit event | IFID-007, SEC-018 |
| IFID-T08 | Integration | Interface disappearance/reappearance | Missing lifecycle/history retained; returning interface reconciles correctly | LIFE-005, IFID-001 |
| IFID-T09 | Unit | Candidate tie/margin | Unique-best and runner-up margin are enforced deterministically | IFID-006 |
| IFID-T10 | Regression | Versioned device corpus | Physical/logical interface fixture corpus produces approved stable outcomes | IFID-009 |
| LIFE-T01 | Unit | Active -> inactive -> stale | Thresholds and polling eligibility transition correctly | LIFE-001, LIFE-003, LIFE-004 |
| LIFE-T02 | Integration | Retire and history | Retired interface leaves default polling but all history remains queryable | LIFE-002, RET-007 |
| LIFE-T03 | UI/TUI | Interface ordering | The order of E.42, decision 4, is consistent across web, API read model, and TUI | LIFE-007, UI-006, TUI-006 |

### 19.6 Scheduler, queue, spool, and ingestion tests

| Test ID | Layer | Scenario | Required pass condition | Primary requirements |
|---|---|---|---|---|
| SCHED-T01 | Unit | Hostname phase determinism | Same short hostname/config yields same phase; DNS suffix is excluded | SCHED-001, SCHED-003 |
| SCHED-T02 | Unit | Fixed and hash modes | All four modes produce documented independent phase/order behavior | SCHED-002 through SCHED-007 |
| SCHED-T03 | Unit | Anchored cadence | Poll completing late still has next due based on intended slot | SCHED-010 |
| SCHED-T04 | Unit | Monotonic wall-clock step | Forward/backward wall-clock change does not create drift or duplicate polls | SCHED-011, SCHED-018 |
| SCHED-T05 | Integration | No overlap | Slow poll crossing next due creates `MISSED_OVERRUN`; no second target session starts | SCHED-012 |
| SCHED-T06 | Integration | Mixed intervals | 60/120/300-second devices interleave correctly in one worker pool | SCHED-013, SCALE-003 |
| SCHED-T07 | Performance | Interval distribution | Start times are spread across interval and do not form an avoidable boundary herd | SCHED-008 |
| SCHED-T08 | Unit | Poll dependency chain | Stage 2 plan is conditional on current Stage 1, not stale static up state | SCHED-009 |
| SCHED-T09 | Integration | Worker affinity/rebalance | Stable assignment persists; controlled rebalance has no duplicate active poll | SCHED-014 |
| SCHED-T10 | Integration | Capacity not attempted | Work rejected by capacity is `NOT_ATTEMPTED`/unknown and not device down | SCHED-017, OBS-003 |
| SCHED-T11 | Unit | Estimated cost ordering | Higher-cost fixtures influence assignment without starving low-cost devices | SCALE-004, SCHED-015 |
| ADAPT-T01 | Unit | Disabled default | No interval changes occur when diagnostics show slow devices but adaptive is off | ADAPT-001, ADAPT-002 |
| ADAPT-T02 | Unit | Degrade ladder | Repeated qualifying target conditions produce 60->120->300 with reasons | ADAPT-003, ADAPT-004 |
| ADAPT-T03 | Unit | Recovery hysteresis | One good poll does not restore 60; sustained health steps 300->120->60 | ADAPT-003, ADAPT-007 |
| ADAPT-T04 | Integration | Collector overload | Global overload degrades collector and does not penalize individual target interval/state | ADAPT-006, OBS-003 |
| QUEUE-T01 | Unit | Bounded queue | Producer blocks/backs off at configured capacity; memory remains bounded | STORE-004, Architecture 6.4 |
| SPOOL-T01 | Unit | Segment write/read | Versioned length-delimited records round-trip with checksum validation | Architecture 6.3 |
| SPOOL-T02 | Failure | Torn/corrupt tail | Restart recovers complete records, quarantines corruption, and reports affected range | STORE-006, SVC-005 |
| SPOOL-T03 | Integration | ClickHouse outage | Polling continues, observations reach durable spool, and health shows backlog | STORE-014, TEST-006 |
| SPOOL-T04 | Integration | Recovery replay | Oldest valid batches replay after recovery and backlog reaches zero | STORE-006, STORE-009 |
| SPOOL-T05 | Failure | Uncertain commit | Replayed batch produces no unintended logical duplicate | STORE-009, STORE-010 |
| SPOOL-T06 | Failure | Process kill after fsync | Committed-to-spool records survive abrupt process termination | STORE-006 |
| SPOOL-T07 | Capacity | Warning/critical/exhausted | Threshold states and operator events are correct; exhausted pauses normal polling | Architecture 6.4 |
| SPOOL-T08 | Failure | Unavoidable loss | Explicit telemetry-loss incident identifies range/classes/estimate | STORE-007 |
| INGEST-T01 | Integration | Time threshold flush | Small workload flushes within configured maximum latency | STORE-011 |
| INGEST-T02 | Integration | Row threshold flush | Large workload flushes at row limit without oversized memory | STORE-011 |
| INGEST-T03 | Integration | Partial backend failure | Failed batch remains replayable; acknowledged batches are not replayed unnecessarily | STORE-010 |
| INGEST-T04 | Performance | Batch efficiency | Enterprise benchmark meets insert/part/latency thresholds with measured row/byte batches | STORE-003, STORE-011 |
| ROLL-T01 | Unit | Interface p95/max rollup | Known samples produce exact max/p95 and coverage counts | RET-004 |
| ROLL-T02 | Unit | ICMP aggregate loss | Loss is derived from summed sent/received, not averaged percentages | RET-006, RET-008 |
| ROLL-T03 | Integration | Restart-safe rollup | Interrupted job resumes without missing or duplicate buckets | RET-009 |
| ROLL-T04 | Integration | TTL/retention | Native expires only after rollup coverage exists according to policy | RET-001 through RET-003 |
| ROLL-T05 | Query | Gap preservation | Missing samples remain visible as coverage gaps in rollups/graphs | STORE-012 |

### 19.7 API, web, dashboard, and TUI tests

| Test ID | Layer | Scenario | Required pass condition | Primary requirements |
|---|---|---|---|---|
| API-T01 | Contract | OpenAPI schema | Required routes/models/errors exist and schema artifact matches runtime | API-001, API-008 |
| API-T02 | Contract | Pagination/sort/filter | Stable page traversal has no duplicates/missing items under fixed snapshot | API-005 |
| API-T03 | Contract | Error envelope | Validation/auth/not-found/conflict/backend errors use stable redacted envelope and request ID | API-007 |
| API-T04 | Contract | Bounded history | Oversized range/point request is rejected or reduced per documented rule; response reports resolution | API-006, SEC-019 |
| API-T05 | Contract | UUID-only public contracts | No database IDs leak in JSON, URLs, or OpenAPI examples | API-002 |
| API-T06 | Integration | Async admin operation | Rediscovery/import/export returns operation ID and observable completion/failure | API-011 |
| API-T07 | Integration | SSE authorization/reconnect | Authorized stream resumes safely; unauthorized/public client is denied | API-009 |
| API-T08 | Contract | Read-only integration | Integration credentials can read supported views/endpoints but cannot mutate | API-003, SEC-008 |
| API-T09 | Export | CSV/JSON export | Data, timezone, units, quality, and bounds are correct; large export is asynchronous | API-012 |
| WEB-T01 | UI | Device default ordering | Attention devices appear first, Active next, Offline/Retired last; ties follow rules | UI-005 |
| WEB-T02 | UI | Device detail completeness | Required system/reachability/SNMP/uptime/interface/freshness information renders | UI-003 |
| WEB-T03 | UI | Interface sticky order | Circuit/sticky interfaces render first and detail links preserve filters | UI-006 |
| WEB-T04 | UI | Traffic graph gaps/reset | Missing and invalid-baseline intervals are gaps/markers, never zero/spikes | UI-010, RATE-004 |
| WEB-T05 | UI | Latency smoke graph | Individual RTT distribution and packet loss match source data | ICMP-009 |
| WEB-T06 | UI | Resolution/timezone | Range switch uses correct native/rollup source and configured timezone | TIME-003, STATE-005 |
| WEB-T07 | UI | Partial/backend failure states | Pages distinguish stale, partial, collector unavailable, and DB unavailable | UI-014, UI-015 |
| WEB-T08 | Accessibility | Keyboard and semantics | Automated checks pass and manual keyboard workflow reaches all core functions | UI-011 |
| WEB-T09 | Accessibility | Non-color state | State remains unambiguous in grayscale/color-blind simulation and screen-reader labels | UI-011 |
| WEB-T10 | Security | Local assets/CSP | No external runtime asset requests; CSP and headers pass assertions | UI-012, SEC-013 |
| WEB-T11 | UI/Performance | Device interface graph view | Compact graph cards render in required order, lazy-load in bounded pages, and do not issue one unbounded query for all interfaces | UI-016, UI-006 |
| WEB-T12 | UI | Themes | A chosen theme applies at once, is on every page and stays after a reload; it is there before the first paint; it sets no cookie and sends nothing; the menu works by keyboard; with storage blocked there is no menu; a graph draws again in the new colours; the copy of the theme files is whole; words and edges keep WCAG's contrast in every theme | UI-018, UI-011 |
| TIME-T01 | Unit | Master time zone source | The zone is `time.timezone`, `America/New_York` by default; the host's zone (`TZ`) changes nothing; an unknown name gives the default zone | TIME-002 |
| TIME-T02 | Unit | Config migration 1 to 2 | An empty `time.timezone` at version 1 loads, and `config upgrade` writes, as `America/New_York`; another zone is kept; an empty zone at version 2 is refused | TIME-002, CFGM-002 |
| TIME-T03 | Contract | Session answer | Sign-in, `GET /api/v1/auth/session`, and the kiosk exchange name the master time zone; times in the answer stay UTC | TIME-003, TIME-004 |
| TIME-T04 | Unit | File names | Backup and export names carry the master time zone with its offset (`20261112T210000-0500`); the hour that comes twice gives two names; archives are ordered by time, never by the text of the name; export content stays UTC | TIME-003, TIME-004 |
| TIME-T05 | CLI | Command-line text | Text output shows each time in the master time zone on the 24-hour clock with the zone named; `--json` stays UTC | TIME-003, TIME-004 |
| TIME-T06 | UI unit | Web zone store | Pages read the zone from the session answer, never from the browser; before the answer it is `UTC`, named | TIME-003 |
| TIME-T07 | UI unit | Web time formats | Each time is `YYYY-MM-DD HH:MM:SS` with the zone's short name, across daylight saving time and the repeated hour; an unknown zone gives `UTC`, named | TIME-003 |
| TIME-T08 | UI | Single times on pages | With the browser in another zone, reviews and collector health show times in the master time zone, named | TIME-003 |
| TIME-T09 | UI | One zone in every view | The session answer, a graph's zone label, the state timeline, the line above the device's graph cards, and the overview's event times name the same zone | TIME-002, TIME-003 |
| TIME-T10 | Unit | Only IANA zones | `time.timezone` and a site's zone refuse `localtime`, `posixrules`, `Factory`, and the empty name, with a message that names an example zone; a real zone passes | TIME-002, CONF-009 |
| TIME-T11 | CLI | One fallback | A command that cannot read the configuration, or finds no IANA zone in it, uses `America/New_York`, says why on stderr in one line, and still names the zone beside each time | TIME-002, TIME-003 |
| TIME-T12 | CLI | Long zone names | Time columns in command tables fit a zone whose short name is longer than three letters, such as `+0545` | TIME-003 |
| TIME-T13 | Unit | Field-bundle names | A bundle name carries the kit's zone with its offset: `time.timezone` through `vakr field collect`, else America/New_York; the hour that comes twice gives two names; the inbox and the comparison tool order bundles by file time or `created_utc`, never by the text of the name | TIME-003, FIELD-003 |
| TIME-T14 | Unit | Operator messages | Health-check messages, the two-primaries text, audit summaries, the acceptance rollup note, and the update and CA error texts name times in the master time zone; state files, records, and `--json` keep UTC | TIME-003, TIME-004 |
| TIME-T15 | Unit | Comparison report | *Removed with the compare tooling (E.51 #26).* The parallel-run Markdown report shows times in `[report] timezone`, named; its JSON keeps UTC | TIME-003, TIME-004 |
| DASH-T01 | Unit | Top utilization ranking | Default 15-minute p95 directional utilization and denominator are exact | DASH-003, RATE-008 |
| DASH-T02 | Unit | Top error ranking | Valid error deltas/ppm rank correctly; raw cumulative values never rank | DASH-004 |
| DASH-T03 | Unit | Incomplete coverage | Ranking excludes/labels invalid baselines and partial coverage | DASH-005 |
| DASH-T04 | UI | Carrier/WAN/site grouping | Fixtures appear in correct groups and filters | DASH-006 |
| DASH-T05 | Security | Public dual eligibility | Dashboard publication plus interface eligibility are both required | DASH-008 |
| DASH-T06 | Load | Query bounds/cache | Public/kiosk refresh stays within rate/point/object limits and cache behavior | DASH-010, UI-013 |
| TUI-T01 | UI | Default device screen | Ordering, state text/icons, search/filter/sort, and refresh work | TUI-001 through TUI-003 |
| TUI-T02 | UI | Device/interface detail | Required summary and interface metrics render with sticky interfaces first | TUI-004 through TUI-006 |
| TUI-T03 | UI | 120x30 and narrow terminal | Core data remains usable at 120x30; narrower screen degrades predictably | TUI-008 |
| TUI-T04 | Failure | API/telemetry/collector outage | Correct stale/unavailable messages appear; cached data is never presented as fresh | TUI-009 |
| TUI-T05 | Architecture | No direct SQL | Static/contract test confirms TUI depends only on query/application ports/API | TUI-007, ARCH-001 |

### 19.8 Service, backup, upgrade, and observability tests

| Test ID | Layer | Scenario | Required pass condition | Primary requirements |
|---|---|---|---|---|
| SVC-T01 | System | systemd lifecycle | Start/stop/restart/reload/status/enable/disable work through top-level target | SVC-001, SVC-002 |
| SVC-T02 | System | Startup preflight failure | Unwritable spool, unsafe secrets, schema mismatch, or bad config fails before discovery with safe error | SVC-005 |
| SVC-T03 | System | Graceful shutdown | No new polls start; completed data reaches spool; resources close within timeout | SVC-003 |
| SVC-T04 | System | Abrupt collector restart | Stable collector identity and no overlapping duplicate poll ownership after recovery | MPOL-006 |
| SVC-T05 | System | Service restart policy | Repeated fatal startup failure does not enter uncontrolled rapid restart loop | SVC-009 |
| SVC-T06 | Unit | Stop budget against the stop timeout | The largest valid `scheduler.shutdown_grace` plus the stop budget stays below the unit's `TimeoutStopSec` | SVC-003 |
| SVC-T07 | Unit | Internal failure of the scheduler | Polls in flight get the grace and every slot is recorded; the failure is logged once and the collector exits 1, also during a stop | SVC-003, SVC-009 |
| SVC-T08 | Integration | Stop reaches ingestion and upkeep | No write cycle or upkeep pass starts after the stop begins; the last write still stores everything spooled, also after a write that failed during the stop | SVC-003, STORE-010, STORE-014 |
| OPS-T01 | Unit, packaging | systemd says of the collector or the API: `failed` (start limit, exit code 78, another reason), stopped, starting, stopping, between two tries, disabled, masked, or not installed; a host without systemd; a systemd that does not answer; the update timer's last run failed | CRITICAL only for a `failed` service that is enabled, with its name, the reason, and the next commands, for an ordinary user too; a failed daily run is a WARNING of the `update` check; nothing else alarms, and the line says when systemd was not asked or did not answer | OPS-001, SVC-009, UPD-006 |
| OPS-T02 | Unit, packaging | A mistake that waits for the next start: in each file that a service reads, between two options, and a file that the services can't read or that their units hide; with the services running, stopped, or not enabled; asked by root, and by an account that can't read the files | WARNING, never CRITICAL, exactly when `vakr config validate` refuses; the line gives the kind of mistake and the count, and no text from a file, so no secret that somebody typed in the wrong place; a child process that gets no answer ends by itself, and the result is UNKNOWN; an account that can't read a file gets UNKNOWN with the file's name, and never hears that the file is wrong; OK again after the correction | OPS-001, CONF-009, SEC-003 |
| LOG-T01 | Integration | Structured event schema | Required identifiers/event codes are present and secret fields are absent | SVC-006, SEC-003 |
| OBS-T01 | Integration | Metrics completeness | Required inventory, protocol, scheduler, queue, spool, DB, CPU/memory, and latency metrics exist | OBS-001, OBS-004, OBS-007 |
| OBS-T02 | Integration | Prometheus protection | Metrics bind/protection defaults prevent unintended public exposure | OBS-005 |
| OBS-T03 | Failure | Collector overload semantics | UI/API/metrics show collector degraded and target state unknown/not attempted | OBS-002, OBS-003 |
| OBS-T04 | Failure | Collector outage | Existing targets are unknown from that collector, not down | MPOL-002 |
| OBS-T05 | Integration | Support bundle | Bundle includes useful diagnostics and passes redaction allowlist test | OBS-008, SEC-020 |
| BAK-T01 | Operations | Metadata backup/restore | Restored metadata preserves UUIDs, users, dashboards, policies, and identity history | SVC-008 |
| BAK-T02 | Operations | Telemetry backup/restore | Selected backend restores queryable native/rollup observations and current projection can rebuild | SVC-008, STATE-002 |
| BAK-T03 | Operations | Spool disaster recovery | Valid uncommitted segments replay after clean restore; corrupt segments are isolated/reported | STORE-006 |
| BAK-T04 | Operations | Credential rotation after restore | Rebound credential provider resumes polling without device-record rewrite | SEC-001, credentials architecture |
| UPG-T01 | Operations | In-place supported upgrade | Backup, migration, service start, smoke tests, and data checks succeed | Section 16.7 |
| UPG-T02 | Operations | Unsupported downgrade | Tool refuses unsafe downgrade with clear recovery path | Section 16.7 |
| DOC-T01 | Acceptance | New operator runbook | A tester unfamiliar with code installs Lite profile, imports fixtures, views graphs, and diagnoses a simulated failure using docs only | Teaching/Docs |
| DOC-T02 | Acceptance | Developer tutorial | A learner implements a small tested calculation/adapter change while following repository documentation | Educational goals |

### 19.9 Formal enterprise acceptance tests

These retain the canonical `TEST-*` IDs.

| Test ID | Scenario | Required pass condition |
|---|---|---|
| TEST-001 | Reference workload | 4,000 devices and 100,000 monitored interfaces at 60-second default polling execute in the Enterprise profile using representative simulators. |
| TEST-002 | Schedule accuracy | At least 99% of healthy-device polls start within approximately +/-5 seconds of scheduled slot. |
| TEST-003 | Cadence/no overlap | No systematic drift and no overlapping polls against the same device. |
| TEST-004 | Poll completion | Healthy-device completion p95 <15 seconds and p99 <30 seconds. |
| TEST-005 | Observation-to-query latency | Normal <10 seconds; p95 <15 seconds; p99 <30 seconds. |
| TEST-006 | Controlled ClickHouse outage | Polling continues while spool capacity permits; data spools durably; replay succeeds; no silent loss or unintended logical duplicates. |
| TEST-007 | Failure corpus | Covers ICMP 0/5, 1/5, 2/5, intermittent loss; SNMP timeout, partial, unsupported OID; reboot/uptime reset; wrap/discontinuity; ifIndex renumber; disappearance/reappearance; persistence outage/recovery. |
| TEST-008 | Invalid reload | Candidate is rejected without terminating healthy running processes or replacing active configuration. |
| TEST-009 | Observable capacity | Metrics prove the workload is not operating at an unobservable saturation point; p50/p95/p99, queues, event loop, spool, DB, CPU, and memory are captured. |
| TEST-010 | Public dashboard isolation | Under load and malicious enumeration attempts, anonymous users can retrieve only explicitly published allowlisted data. |
| TEST-011 | Multi-backend semantics | Representative query/result fixtures are equivalent across SQLite, TimescaleDB, and ClickHouse for shared behavior. |
| TEST-012 | 24-hour endurance | Enterprise profile runs for 24 hours at reference workload without unbounded memory/file-descriptor growth, cadence drift, silent data loss, or projection divergence. |
| TEST-013 | Recovery endurance | A prolonged telemetry-backend outage fills a meaningful spool backlog, then replay catches up without starving current ingestion beyond documented bounds. |
| TEST-014 | Backup/restore acceptance | A clean environment restores metadata and representative telemetry, rebuilds current state, and resumes collection with stable identities. |
| TEST-015 | Accessibility acceptance | Core authenticated and public workflows pass automated WCAG checks and documented manual keyboard/screen-reader review. |

---
## 20. Vertical implementation roadmap

Each phase produces a runnable increment, tests, documentation, and traceability updates. A later phase may begin only when its hard dependencies pass. Work may be parallelized only across truly independent components.

**MVP sequencing (ADR-022).** Until MVP acceptance (section 27.6), work follows the milestone order in section 27.8. That order builds a thin walking skeleton through every layer, with the release, update, and field-data tooling first, and then thickens it. The phases below remain the full-v1 map: each MVP milestone delivers the MVP-scoped portion of the phases it names. Phases or parts of phases outside the MVP scope (section 27.4) resume after MVP.

| Phase | Outcome/demo | Mandatory gates before completion |
|---:|---|---|
| 1. Repository and CI foundation | Clean `uv` install; package/CLI starts; CI enforces formatting, types, docstrings, LOC, tests, security scans, docs, and traceability skeleton. | QG-001 through QG-012 applicable gates |
| 2. Configuration, logging, and credential resolver | Validated TOML, precedence/explain, redacted structured logs, protected file credentials, reload skeleton, `config validate`. | CFG-001 through CFG-009, CRED-001/002 |
| 3. Persistence ports and migrations | SQLite/PostgreSQL metadata adapters and SQLite telemetry adapter pass contract tests; migration framework works. | DB-001 through DB-009, MIG-001 through MIG-005 applicable |
| 4. Inventory, sites, policies, and import | Devices/sites/tags/groups/policies/interface annotations can be loaded/imported, queried, explained, and audited. | CFG-004 through CFG-011, DB contracts, AUDIT-001 |
| 5. SNMP discovery | Simulated SNMPv2c/v3 devices discover system/interface/IP data with partial quality and capability memory. | SNMP-T01/T02, DISC-T01 through DISC-T05 |
| 6. Persistent interface identity/lifecycle | Rediscovery preserves interface UUIDs, queues ambiguity, supports admin resolution, and manages lifecycle. | IFID-T01 through IFID-T10, LIFE-T01/T02 |
| 7. ICMP collection | IPv4/IPv6 five-probe collection, exact math, strategies, raw capability separation, and Lite storage/view. | ICMP-T01 through ICMP-T07 |
| 8. SNMP Stage 1/2 and rate math | Exact state polling, conditional counters, capability fallback, safe rates/errors, uptime continuity. | SNMP-T03 through SNMP-T12, UP-T01 through UP-T03, RATE-T01 through RATE-T09 |
| 9. Scheduler and worker model | Anchored due-time scheduling, phases, mixed intervals, no overlap, capacity/worker metrics. | SCHED-T01 through SCHED-T11 |
| 10. Durable spool and backend ingestion | Versioned spool, bulk writers for SQLite/TimescaleDB/ClickHouse, outage/replay/idempotency. | SPOOL-T01 through SPOOL-T08, INGEST-T01 through INGEST-T04, DB-004/011 |
| 11. Current-state/query services and API | Versioned API exposes inventory/current/history/health with auth, bounds, OpenAPI, and operations. | API-T01 through API-T09, AUTH-001 through AUTH-004 |
| 12. Web UI core | Device/interface pages and traffic/latency graphs show correct freshness, gaps, quality, timezone, and sticky order. | WEB-T01 through WEB-T10, LIFE-T03 |
| 13. TUI | Terminal device list/detail and health workflows operate through query services/API. | TUI-T01 through TUI-T05 |
| 14. Dashboards and public publication | High-priority/WAN/top-utilization/top-error/site/carrier dashboards and secure anonymous publication. | DASH-T01 through DASH-T06, AUTH-005, TEST-010 |
| 15. Retention and rollups | Native/rollup lifecycle, p95/max aggregation, gap preservation, and backend policies. | ROLL-T01 through ROLL-T05, DB-006 |
| 16. Poll-health and adaptive scheduling | Diagnostic metrics always on; optional ladder/hysteresis; overload semantics correct. | ADAPT-T01 through ADAPT-T04, OBS-T01 through OBS-T04 |
| 17. Operational hardening | systemd, preflight, graceful shutdown, support bundle, backup/restore, upgrades, security headers/roles. | SVC-T01 through SVC-T08, BAK/UPG tests, SEC tests |
| 18. Standard and Enterprise backend completion | TimescaleDB and ClickHouse adapters, roles, migrations, projections, performance schema benchmark. | DB-010 through DB-013, TEST-011 |
| 19. Scale, failure, endurance, and accessibility acceptance | Full 4,000/100,000 workload and failure/endurance suites pass; WCAG acceptance complete. | TEST-001 through TEST-015 |
| 20. Multi-poller groundwork and v1 release | Stable collector identity, per-collector views, integration docs, complete traceability, release artifacts and runbooks. | MPOL tests, QG/packaging/docs, final checklist |

### 20.1 Required implementation-agent work record

For every vertical slice, the implementation agent shall provide:

- requirement IDs addressed;
- files/modules changed;
- architectural boundary used;
- tests added/updated and their results;
- documentation/traceability updates;
- migration/security/performance impact;
- known limitations or follow-up issues;
- confirmation that no source file exceeded 300 lines without an approved exception;
- confirmation that secrets and private data were not added to fixtures/logs.

---

## 21. Component completion checklists

A component is not complete until every applicable checkbox is satisfied.

### 21.1 Repository, build, and CI

- [ ] `pyproject.toml`, `uv.lock`, package layout, and supported Python versions are defined.
- [ ] Clean Ubuntu 26.04 installations pass.
- [ ] Format, lint, type, docstring, LOC, complexity, test, coverage, security, license, and SBOM gates run in CI.
- [ ] Test suites are separated by unit, contract, integration, acceptance, performance, security, and UI layers.
- [ ] Deterministic clocks, fixtures, and simulators are available.
- [ ] Release build produces wheel, sdist, units, migrations, assets, SBOM, checksums, and notices. (vakr ships the `.deb`, the field kit and the SBOM; no sdist: E.50 #26, E.52 #8. The release checks its contents: E.52 #14.)
- [ ] `README`, contributing, security, code of conduct, and license files exist.
- [ ] Traceability matrix exists and CI checks for unmapped mandatory requirements.
- [ ] No unapproved source file exceeds 300 lines.

### 21.2 Configuration and credential subsystem

- [ ] TOML schema covers all service/runtime settings and supported profiles.
- [ ] Precedence and effective-source inspection are implemented.
- [ ] Candidate validation is complete and field/location-specific.
- [ ] Reload is atomic and preserves healthy active config on failure.
- [ ] File-managed versus API-managed ownership is enforced.
- [ ] Pattern syntax and safety limits are implemented.
- [ ] Protected file credential provider resolves v2c/v3 credentials.
- [ ] Unsafe permissions are rejected/warned according to mode.
- [ ] Credential objects and errors are redacted by construction.
- [ ] `config validate`, `config show-effective --redacted`, and policy explain commands exist.
- [ ] Configuration documentation lists every key, default, scope, precedence, and reload class.

### 21.3 Metadata persistence

- [ ] Repository ports expose domain/read models rather than driver models.
- [ ] SQLite and PostgreSQL adapters pass the same contract suite.
- [ ] Unit-of-work transaction and conflict behavior are defined.
- [ ] Versioned migrations support fresh install and all supported upgrades.
- [ ] Separate database roles are documented and tested.
- [ ] UUIDs remain stable through backup/restore and migration.
- [ ] Soft lifecycle behavior preserves history.
- [ ] Audit events cover all configured administrative actions.
- [ ] No presentation/collector module imports DB drivers.

### 21.4 Telemetry persistence adapters

- [ ] SQLite, TimescaleDB, and ClickHouse implement the common writer/query/current-state ports.
- [ ] Observation IDs, nulls, sentinels, quality, and ordering are semantically equivalent.
- [ ] Lite 24-hour retention is implemented and tested.
- [ ] Timescale hypertables/policies/aggregates are migration-managed.
- [ ] ClickHouse schema, ordering, partitioning, codecs, and projections have benchmark evidence and ADR.
- [ ] Current state can be rebuilt where required.
- [ ] Native/rollup boundary queries have no duplicate/missing points.
- [ ] Read-only integration roles/views are documented.
- [ ] Backend outage errors are typed and do not masquerade as target failures.

### 21.5 Inventory, sites, tags, groups, and circuit metadata

- [ ] Device/site/tag/group entities and APIs are implemented.
- [ ] Device/admin state and management source are explicit.
- [ ] Interface high-priority, WAN, sticky, circuit (E.41), capacity override, and public eligibility fields exist.
- [ ] CSV/TOML import has validation, dry run, idempotency, and audit.
- [ ] Search and filters cover operational identifiers.
- [ ] Deletion defaults to disable/retire rather than historical erasure.
- [ ] Public identifiers are stable UUIDs/opaque IDs.
- [ ] Site/circuit metadata remains focused and does not grow into a general CMDB.

### 21.6 Collection policy

- [ ] Global, group/tag, site, device, and interface scopes are implemented.
- [ ] Specificity and priority/order tie-breaking are deterministic.
- [ ] Include/exclude lists support glob, exact, and bounded regex.
- [ ] Policies can set permitted interval, timeout, retry, strategy, stale, and adaptive fields.
- [ ] Explain output identifies every match and final decision.
- [ ] Suppressed interfaces remain inventoried.
- [ ] UI/API show suppression/collection reason.
- [ ] Policy evaluation is pure and comprehensively tested.

### 21.7 SNMP discovery

- [ ] SNMPv2c and SNMPv3 auth/noAuth/authPriv fixtures pass.
- [ ] Mandatory system and interface OIDs are collected.
- [ ] IPv4/IPv6 multi-address association works.
- [ ] Discovery completeness and per-subtable quality are retained.
- [ ] Unsupported capability memory and aging/re-probe work.
- [ ] Initial, scheduled, and manual discovery are supported.
- [ ] Manual discovery is an asynchronous operation with status/audit.
- [ ] Partial data remains available after subtable failure.
- [ ] OID catalog and vendor caveats are documented.
- [ ] No secrets appear in SNMP exceptions/logs.

### 21.8 Interface identity and lifecycle

- [ ] Persistent interface UUID is independent of `ifIndex`.
- [ ] Reconciliation uses the documented evidence set and deterministic scoring.
- [ ] Exact/confident/probable/ambiguous/new/missing outcomes exist.
- [ ] Only exact/confident outcomes auto-merge.
- [ ] Duplicate/invalid MAC values are not over-trusted.
- [ ] Prior `ifIndex` and evidence history are stored.
- [ ] Admin review/resolve workflow and audit exist.
- [ ] Disappearance/reappearance fixture passes.
- [ ] Active/inactive/stale/retired transitions and thresholds work.
- [ ] History persists across all lifecycle transitions.
- [ ] Versioned reconciliation corpus passes without unreviewed result changes.

### 21.9 ICMP collection

- [ ] Five probes and configurable spacing/deadline are implemented.
- [ ] Raw RTT sentinel and integer-microsecond semantics are correct.
- [ ] Loss, min/avg/median/max, and jitter calculations pass fixtures.
- [ ] IPv4/IPv6 and source binding work.
- [ ] `icmp_gated`, `snmp_fallback`, `icmp_only`, and `snmp_only` behavior is explicit.
- [ ] Raw-socket capability is isolated from API/web.
- [ ] Timeout/cancellation closes resources through context managers.
- [ ] Collector overload/not-attempted is not reported as packet loss.
- [ ] Teaching documentation explains each metric and sentinel.

### 21.10 SNMP Stage 1/Stage 2 collection

- [ ] Current asyncio PySNMP API is used.
- [ ] Stage 1 uses exact known OIDs, not minute-level full walks.
- [ ] Stage 2 is conditional on current up/up state.
- [ ] HC counters are preferred; fallback source is recorded.
- [ ] Packet components are summed but not individually persisted.
- [ ] Errors and discontinuity are collected.
- [ ] Request sizes and per-device concurrency are bounded.
- [ ] tooBig/fragmentation adaptation works.
- [ ] Partial results and retries preserve quality/attempt context.
- [ ] Event loop remains responsive under slow/timeouting targets.
- [ ] Transport options (port, family, context, source) validate.

### 21.11 Uptime, counters, and rate math

- [ ] Uptime continuity, reset, unknown, and TimeTicks wrap are tested.
- [ ] Documentation states management-uptime limitation.
- [ ] Actual elapsed time is used.
- [ ] Every baseline-invalidating condition produces unavailable rate and new baseline.
- [ ] Plausible 32-bit wrap is conservative.
- [ ] Traffic, packet, and error rates are calculated from raw deltas.
- [ ] Utilization denominator precedence and label are correct.
- [ ] Missing capacity leaves utilization unavailable.
- [ ] Implausible rates are flagged rather than silently clipped.
- [ ] Graph fixtures prove no artificial reset spikes.

### 21.12 Scheduler and workers

- [ ] All four phase/order modes pass deterministic tests.
- [ ] Monotonic due-time priority queue is implemented.
- [ ] Next due is anchored to intended schedule.
- [ ] Mixed intervals coexist in a worker.
- [ ] No overlapping same-device polls occur.
- [ ] Overruns/missed work are recorded separately from target state.
- [ ] Work is spread across the interval.
- [ ] Global/per-target concurrency is bounded.
- [ ] Worker affinity and controlled rebalance work.
- [ ] Estimated cost metrics are used where available.
- [ ] Clock changes do not create duplicate/drifting schedules.
- [ ] Capacity rejection produces not-attempted/unknown semantics.

### 21.13 Durable spool and ingestion

- [ ] Bounded memory queues enforce backpressure.
- [ ] Versioned MessagePack segment format and checksums are documented.
- [ ] Append/fsync policy is implemented and benchmarked.
- [ ] Torn/corrupt tails recover safely and visibly.
- [ ] Batch IDs/observation IDs provide idempotent replay.
- [ ] Time and row threshold flushes work.
- [ ] ClickHouse outage does not stop polling while spool capacity permits.
- [ ] Replay prioritization catches up without starving current data beyond bounds.
- [ ] Warning/critical/exhausted thresholds and actions work.
- [ ] Exhaustion pauses normal collection rather than silently dropping.
- [ ] Unavoidable loss creates an explicit incident.
- [ ] Spool health is present in API/web/TUI/metrics.

### 21.14 Query, current state, and rollups

- [ ] Latest-state selection is deterministic and includes age/quality/collector.
- [ ] Projections rebuild from authoritative observations.
- [ ] Native/rollup selection and disclosure work.
- [ ] Point caps and min/max-preserving downsampling work.
- [ ] Missing intervals remain gaps.
- [ ] Interface rollups contain max/p95 and coverage.
- [ ] ICMP loss aggregates from counts.
- [ ] Restart/outage events are not averaged away.
- [ ] Rollup jobs are restart-safe.
- [ ] Retention never deletes history solely due to lifecycle.

### 21.15 API

- [ ] `/api/v1` routes cover required inventory, state, history, dashboards, health, and admin operations.
- [ ] OpenAPI and stable error envelope are complete.
- [ ] Pagination, filtering, sorting, and query bounds work.
- [ ] Public IDs are UUID/opaque values only.
- [ ] Role checks occur in application/API logic.
- [ ] Long operations expose operation IDs and progress.
- [ ] SSE current-state updates are authorized and reconnectable.
- [ ] Exports are bounded and audited.
- [ ] Integration access is read-only and documented.
- [ ] Backend failures produce truthful typed API states.

### 21.16 Web UI and graphs

- [ ] Authenticated navigation and global search are implemented.
- [ ] Device list default ordering and filters match specification.
- [ ] Device detail shows all required evidence and freshness.
- [ ] High priority interfaces appear first, then Primary.
- [ ] Device detail offers a lazy-loaded/paginated compact graph card for every monitored interface after the summary.
- [ ] Traffic, packet, error, state, and latency/loss graphs are accurate.
- [ ] Gaps, resets, discontinuities, partial results, and collector outages are visible.
- [ ] Native/rollup resolution and timezone are shown.
- [ ] Loading/empty/stale/permission/backend-error states exist.
- [ ] Assets are local and pinned.
- [ ] Core workflows meet WCAG 2.2 AA.
- [ ] No state relies only on color.
- [ ] Page/query performance budgets pass.

### 21.17 Dashboards and public access

- [ ] High-priority and WAN dashboards exist.
- [ ] Top utilization uses documented p95/denominator/window.
- [ ] Top errors uses deltas/rates, not cumulative values.
- [ ] Carrier, WAN, site, tag, and group views work.
- [ ] Incomplete coverage is excluded/labeled.
- [ ] Public dashboards are globally disabled by default.
- [ ] Publication requires admin action and audit.
- [ ] Both dashboard and interface public eligibility are required.
- [ ] Public field allowlist and separate endpoints are enforced.
- [ ] Opaque slugs, rate limits, cache, and optional network restrictions work.
- [ ] Public negative-authorization tests pass.
- [ ] Kiosk refresh preserves focus and avoids flashing.

### 21.18 TUI

- [ ] `vakr tui` connects through query/API boundary.
- [ ] Default device order and state semantics match web.
- [ ] Search, filter, sort, paging, refresh, and help work.
- [ ] Device summary and interface metrics are complete.
- [ ] Interface ordering works (E.42).
- [ ] Health screen covers collector, DB, and spool.
- [ ] Stale/unavailable data is explicit.
- [ ] 120x30 layout is usable and narrower layout degrades gracefully.
- [ ] No secrets or ad hoc SQL are present.

### 21.19 Authentication and security

- [ ] Admin, operator/user, and anonymous authorization matrix passes.
- [ ] Argon2id password lifecycle and rehash work.
- [ ] Opaque session lifecycle, expiry, rotation, and revocation work.
- [ ] CSRF, rate limiting, secure headers, proxy trust, and CORS defaults pass.
- [ ] Public data isolation passes malicious enumeration tests.
- [ ] Target allow/deny guardrails work.
- [ ] Service privilege/capability separation is validated.
- [ ] DB roles enforce least privilege.
- [ ] Audit coverage is complete.
- [ ] Secret/redaction/support-bundle tests pass.
- [ ] Dependency/security/license scans have no unapproved release blockers.
- [ ] Threat model and security operations documentation are current.

### 21.20 Observability and adaptive polling

- [ ] Required metrics and p50/p95/p99 distributions are exported.
- [ ] Prometheus endpoint is protected by default.
- [ ] Health distinguishes target, protocol, collector, database, partial, stale, and unknown.
- [ ] Queue, event-loop, spool, replay, clock, CPU, memory, and DB pressure are visible.
- [ ] Adaptive polling is off by default.
- [ ] Ladder and recovery hysteresis are deterministic.
- [ ] Configured/effective interval and reason are visible.
- [ ] Collector overload cannot create false down states or target-specific penalties.
- [ ] Support diagnostic snapshot is useful and redacted.

### 21.21 systemd, operations, backup, and upgrade

- [ ] Top-level systemd contract works on Ubuntu 26.04 LTS (and on the RHEL family once PKG-006 is active).
- [ ] Startup preflight catches config/permissions/path/schema/connectivity issues before discovery.
- [ ] Graceful shutdown drains and spools within bound.
- [ ] Service restart policies do not create identity conflicts or restart storms.
- [ ] `vakr doctor` covers all documented checks.
- [ ] Structured journald events have stable IDs and safe context.
- [ ] Metadata and telemetry backup/restore are tested.
- [ ] Spool recovery and projection rebuild are tested.
- [ ] Credential rotation/rebind after restore is documented/tested.
- [ ] Upgrade and unsupported downgrade behavior is tested.
- [ ] Capacity, troubleshooting, disaster recovery, and rollback-limit runbooks are complete.

### 21.22 Performance and release readiness

- [ ] Enterprise schema benchmark/ADR is approved.
- [ ] TEST-001 through TEST-015 pass.
- [ ] No systematic schedule drift or same-target overlap exists.
- [ ] No silent telemetry loss or unintended logical duplication exists within tested capacity.
- [ ] No false target-down caused by overload/collector outage remains.
- [ ] 24-hour endurance has no unbounded resource growth.
- [ ] Storage/query sizing is documented from measured data.
- [ ] Requirements traceability is complete.
- [ ] All mandatory documentation and tutorials are complete.
- [ ] No known critical/high security issue or secret leak remains.
- [ ] Release artifacts install, self-update, and roll back on Ubuntu 26.04 LTS (and on the RHEL family once PKG-006 is active).
- [ ] Final product name and license are confirmed.

---
## 22. Previously overlooked or ambiguous areas and their resolution

The source drafts were strong on polling, identity, scheduling, ClickHouse durability, and core web navigation. The following areas required clarification to make an implementation agent less likely to guess incorrectly:

| Area | Why clarification was needed | Resolution in this blueprint |
|---|---|---|
| Multi-database telemetry | The original fixed architecture assigned telemetry exclusively to ClickHouse, while the added requirements requested SQLite and PostgreSQL time-series options. | Defined four deployment profiles and common repository contracts; only PostgreSQL + ClickHouse carries the enterprise scale commitment. |
| Configuration source of truth | Text configuration and admin-managed metadata can become competing writers. | Every record is explicitly file-managed or API-managed; conflicts fail rather than silently overwrite. |
| Site/circuit semantics | Site, ISP, WAN, high-priority, and sticky dashboards need structured metadata, not informal display logic. | Added Site and typed interface circuit metadata while retaining a narrow non-CMDB scope. |
| Public dashboard security | “No authentication” did not define what data may be exposed or whether private navigation remains available. | Added explicit publication, dual eligibility, public field allowlist, opaque slugs, rate limits, and negative authorization tests. |
| Device status colors | Red/green/gray alone can conflate target failure, unknown data, collector outage, and administrative offline. | Added Attention (red/amber), Active (green), and explicit Offline/Retired (gray) buckets with text/icons/freshness. |
| ICMP-filtered devices | Strict ICMP gating prevents SNMP collection from devices that intentionally block ping. | Preserved `icmp_gated` as default and added opt-in `snmp_fallback`, `icmp_only`, and `snmp_only` strategies. |
| Ranking definitions | “Top talkers” and “top errors” were not mathematically defined. | Defined 15-minute p95 directional utilization and valid error-delta/error-ppm ranking with coverage rules. |
| Utilization denominator | `ifSpeed`/`ifHighSpeed` may differ from contracted circuit capacity. | Defined override -> circuit rate -> circuit port speed -> `ifHighSpeed` -> `ifSpeed` precedence in each direction, and required labeling (E.41). |
| Interface ambiguity workflow | The sources prohibited ambiguous auto-merge but did not define operator resolution. | Added review, explicit map/new decision, evidence display, and audit. |
| Data freshness | A latest value can be old but look current. | Current-state models and UI/TUI always expose age, freshness, collector, and quality. |
| Storage exhaustion | The drafts required no silent loss but did not fully define collector behavior when spool is full. | Added capacity states and a fail-safe pause of normal polling with unknown/not-attempted semantics. |
| Front-end stack and accessibility | Framework choice, asset delivery, public kiosk behavior, and accessibility were open. | Adopted server-rendered FastAPI/Jinja/HTMX/ECharts, local assets, WCAG 2.2 AA, and kiosk requirements. The presentation layer was later replaced by a static SvelteKit app with uPlot, ECharts, and TanStack (ADR-035). |
| TUI data boundary | Direct database access would bypass application semantics and backend abstraction. | TUI uses application/query services or the local versioned API only. |
| Backup/restore and upgrades | Completion criteria mentioned docs but not executable recovery behavior. | Added backup, restore, spool recovery, projection rebuild, migration, and upgrade acceptance tests. |
| Open-source teaching outcome | Documentation rules did not define labs, examples, or learner acceptance. | Added Lite labs, simulators, tutorials, annotated concurrency/counter/identity material, and documentation acceptance tests. |
| License and naming | Open-source intent existed without a license or buildable package name. | Adopted working name `vakr` and recommended Apache-2.0, both requiring owner confirmation before public v1. |

No additional answer is required to begin implementation because this document supplies defaults. The owner confirmations in section 1.3 remain release decisions rather than initial blockers.

### 22.1 Corrections and clarifications in revision 1.1

| Area | Problem in 1.0-draft | Resolution in 1.1 |
|---|---|---|
| Naming | Working name `netperfmon` pending owner decision. | Renamed to `vakr` throughout; ADR-019 accepted. |
| License | Apache-2.0 only recommended. | Apache-2.0 confirmed; ADR-018 accepted. |
| Supported releases | Sections 21.21 and 21.22 referred to "both supported Ubuntu releases", but only 26.04 LTS was listed; PROD-005 grammar implied several. | Ubuntu 26.04 LTS is the single supported release; RHEL-family `.rpm` follows MVP (PKG-006). |
| Go policy | Section 1.2 allowed Go in a garbled sentence that contradicted section 24. | Go permitted where measured performance requires it, under section 24. |
| No operational milestone | Appendix D was scaffolding only and section 26 was enterprise v1, with nothing in between for running on a real network. | Section 27 defines the MVP, its scope, acceptance, and milestone order. |
| Small production retention | Every profile with long history needed ClickHouse or PostgreSQL; Lite kept 24 hours. | Added the Compact profile: SQLite with 30-day native and 400-day rollup retention, benchmark-gated (ADR-021). |
| ICMP privilege model | Section 15.3 isolated `CAP_NET_RAW` to an "ICMP component" that section 6.2 never defined, while ICMP gating needs ICMP and SNMP in one poll. | Unprivileged ICMP datagram sockets; no raw-socket capability by default (ICMP-012, ADR-023). |
| Process contract | Poll-plan distribution, spool ownership (6.2 vs 15.3), reload propagation, worker rebalancing, and rate-baseline ownership were unspecified. | Inter-process contract added to section 6.2. |
| Credentials example | Section 11.3 placed credentials in the main config, contradicting section 11.1. | Split into `/etc/vakr/secrets/credentials.toml`; DSN secrets use the same provider; v2c example added. |
| Unset defaults | ICMP impaired thresholds, the device status table, freshness, rate gap and plausibility limits, uptime tolerance, lifecycle triggers, rounding, and spool fsync were "configurable" with no defaults, so tests could not be written. | Appendix E. |
| Interface classes | High-priority, sticky, and WAN flags existed, but not the owner's "interfaces of interest" vs secondary distinction. | META-011, META-012, UI-017. |
| Delivery to a separate production site | No release, update, configuration-merge, or production-data feedback path. | Section 28. |
| Monitoring vakr itself | Alerting is external, but there was no way for the team's CheckMK/Nagios to watch vakr. | OPS-001 Nagios-format health check. |
| Hash determinism | Scheduler hashing did not name a function; Python's `hash()` is salted per process and differs from Go's. | SHA-256 named in Appendix E.11. |
| Compact sizing | 27.3 counted rollups for days 31–400 only, but each bucket is rolled up while its native rows still exist, so rollups cover days 1–400, and whole-month drops keep up to 431 days. | 27.3 uses the ADR-021 measurements; E.10 and E.21. |

---

## 23. Network simulator and performance harness

The repository shall include deterministic simulators so correctness and enterprise load do not depend on 4,000 physical devices.

### 23.1 Simulated device capabilities

The simulator shall support configurable:

- IPv4/IPv6 ICMP response, loss, RTT distribution, delay, and burst loss;
- SNMPv2c and SNMPv3 authentication/security levels;
- system OIDs and uptime progression/reset/wrap;
- interface count and table contents;
- HC and legacy counter support;
- counter rates, wraps, resets, and discontinuities;
- interface state changes;
- partial table/varbind responses;
- unsupported OIDs;
- tooBig responses and response fragmentation pressure;
- timeout, retry, late response, and connection/transport errors;
- ifIndex renumbering;
- interface disappearance/reappearance;
- changing names, aliases, descriptions, MACs, and IPs;
- slow/weak SNMP agent behavior;
- device restart and management-subsystem restart;
- DNS changes/failures where the harness controls resolution.

### 23.2 Load profiles

Provide at least:

- **Unit-small:** 5 devices / 50 interfaces.
- **Lite-reference:** 20 devices / 500 interfaces / 24-hour-retention behavior.
- **Standard-benchmark:** configurable, with published hardware and results rather than a fixed support claim.
- **Enterprise-reference:** 4,000 devices / 100,000 monitored interfaces / mixed intervals.
- **Failure-storm:** correlated ICMP loss and SNMP timeout across a large percentage of devices.
- **Database-outage:** telemetry backend unavailable with sustained spool growth and later recovery.
- **High-churn discovery:** renumbering/disappearance/reappearance and metadata changes.

### 23.3 Reproducibility

Every performance report shall record:

- source revision and schema versions;
- simulator seed/profile;
- host CPU, memory, storage, kernel, and Python version;
- database versions/configuration;
- process/worker/concurrency configuration;
- data volume and retention state;
- p50/p95/p99 results;
- CPU, memory, event-loop lag, queue/spool/database metrics;
- errors, drops, late/missed/not-attempted counts;
- test duration and warm-up period.

A performance result without this context is not an acceptance result.

---

## 24. Rules for a future Go component

Python is the required initial implementation. If profiling and an approved ADR authorize a Go collector or ingestion component:

- It shall consume/produce the same versioned observation and spool contracts.
- It shall not change public API, identity, quality, scheduling, retention, or data-loss semantics.
- Go code shall use current supported Go releases selected by ADR and a pinned module graph.
- `gofmt`, `go vet`, tests, race detection where applicable, vulnerability scanning, and a configured linter shall pass.
- Go files shall follow the same SRP/KISS and approximately 300-line decomposition goal.
- Exported packages, types, and functions shall have clear Go documentation explaining network context and invariants.
- Context cancellation and deadlines shall propagate through network and storage operations.
- Goroutines, channels, queues, and per-target concurrency shall be bounded and observable.
- Cross-language golden fixtures shall prove byte/schema and semantic compatibility.
- The Python implementation shall remain the reference semantics until an ADR explicitly changes that role.

---

## 25. AI implementation protocol

When an AI coding agent receives a task under this blueprint, it shall follow this sequence:

1. Identify requirement and test IDs.
2. Inspect current architecture, tests, and traceability before editing.
3. State any conflict or required ADR; do not silently reinterpret behavior.
4. Design the smallest vertical change at the correct layer.
5. Add/update tests first or in the same change.
6. Implement with typed boundaries, required docstrings, and why-focused comments.
7. Keep files under 300 lines by decomposing responsibilities.
8. Run the narrow test set, then all affected quality gates.
9. Update configuration reference, operator/developer docs, changelog, and traceability.
10. Report exact tests run and any limitation.

The agent shall not:

- bypass repository ports with direct SQL in feature code;
- add unbounded queues, retries, queries, exports, or concurrency;
- substitute zero for missing data;
- convert collector/storage failures to target-down state;
- weaken authentication/authorization because the UI hides an action;
- add a framework or distributed service without measured need and an ADR;
- use real network credentials or sensitive production data in tests;
- disable lint/type/security rules globally to make CI pass;
- leave a phase marked complete with stubbed persistence, fake auth, or untested failure paths;
- rewrite existing correct logic merely for stylistic preference.

### 25.1 Task definition of done

A task is done only when:

- behavior satisfies the cited requirement IDs;
- tests prove normal, edge, and applicable failure behavior;
- typing/lint/docstring/LOC/security gates pass;
- migrations and compatibility impact are addressed;
- logs/errors are safe and operator-meaningful;
- documentation and traceability are current;
- no known silent data loss, false state, or secret exposure was introduced.

---

## 26. Project completion criteria

The project may be declared v1 complete only when all of the following are true:

1. All mandatory requirement IDs are implemented or explicitly deferred by an approved owner decision/ADR.
2. TEST-001 through TEST-015 pass with retained reports.
3. PostgreSQL + ClickHouse passes the 4,000-device / 100,000-interface design point.
4. SQLite Lite mode and PostgreSQL/TimescaleDB Standard mode pass their functional contract suites.
5. Requirements traceability is complete.
6. There is no known secret leakage, silent telemetry loss within supported capacity, schedule drift, same-target overlap, artificial reset spike, or false target-down caused by collector overload/outage.
7. Public dashboard isolation and core authorization tests pass.
8. Core web and public workflows meet the accessibility acceptance criteria.
9. Installation, configuration, credential rotation, operations, troubleshooting, capacity, backup/restore, upgrade, API, TUI, web, security, and teaching documentation are complete.
10. Supported Ubuntu installation and upgrade paths pass.
11. Release artifacts, checksums, SBOM, license notices, and migrations are complete.
12. Final product name and open-source license are confirmed.
13. Known limitations and support boundaries for Lite, Standard, and Enterprise profiles are published.
14. The codebase remains modular, typed, comprehensively documented, and within the file-size policy except for approved exceptions.

---

## 27. MVP definition

### 27.1 Purpose

The MVP is the first release that NetOps runs in production alongside MRTG and SmokePing, and it must be good enough to retire them. Its scale is much smaller than the enterprise design point. It still uses the same architecture, ports, observation contracts, and quality semantics, so later capabilities extend it rather than replace it. MVP code shall not take shortcuts the full design would have to undo, such as SQL in request handlers, zero stored for missing data, or `ifIndex` used as identity.

### 27.2 Reference workload

| Item | MVP value |
|---|---|
| Devices | 100 Cisco IOS XE devices on recent releases: 80 routers, 20 switches |
| Active (up/up) interfaces | About 10 per router and 40 per switch, so about 1,600 |
| Discovered interfaces | More than the active count (unused switch ports, SVIs, tunnels, subinterfaces). All are inventoried (DISC-007) and status-checked per policy; counters are collected only for up/up interfaces. |
| Interest classes | High priority, Primary (uplinks, primary-path transit) and Other (META-011) |
| SNMP | v2c |
| Polling | 60 s default for ICMP and interfaces; rediscovery every 24 h |
| Positions | One required; two preferred (east and west, 55–70 ms RTT apart) |
| Retention | 30 days native; 15-minute rollups through day 400 |
| Profile | Compact (SQLite metadata and telemetry) |

The load per position is about 24,000 SNMP varbinds and 500 ICMP probes per minute. That is roughly 1/50 of the enterprise design point and well within one Python asyncio process.

### 27.3 Storage sizing (measured by ADR-021)

| Data | Rows per collector |
|---|---|
| Native interface observations, 30 days | 1,600 × 1,440 × 30 ≈ 69.1 million |
| Native ICMP and SNMP device observations, 30 days | 2 × 100 × 1,440 × 30 ≈ 8.6 million |
| Interface rollups, days 1–400 at 15 minutes | 1,600 × 96 × 400 ≈ 61.4 million |
| ICMP rollups, days 1–400 | 100 × 96 × 400 ≈ 3.8 million |
| **Total** | **≈ 143 million** |

Rollups cover days 1–400, not 31–400, because each bucket is rolled up while its native rows still exist (E.10). With two positions, each node also stores its peer's observations. Interface status records (telemetry schema 4) are not in the table: they hold changes only, about 73 MB per node at a pessimistic rate (E.35 decision 5), inside the margin of the figures below.

The [ADR-021 benchmark](docs/performance/adr021-compact-sqlite-benchmark.md) and the real adapter (its appendix B) measured the per-node worst case, just before a scheduled drop: 32 native day tables (about 24.8 GB at 799 MB a day) and up to 431 days of rollups (about 15.2 GB), because a month's rollup table is dropped only once all of it is past day 400. That is **40.1 GB per node**, with interface rollup values packed at float32 precision (ADR-021 amendment 3, relative error at most 6×10⁻⁸); lossless rollups would need about 52 GB. Dropped packets (E.57) add about 1.2 GB to it when no port drops, by calculation and not by a run of that size: the worst case is then about 41.5 GB with the ranking projection. Provision at least 100 GB of SSD-class storage for `/var/lib/vakr` on each node. The remainder holds the metadata database, the spool (at most 4 GiB by default, E.24), logs, and one `VACUUM INTO` or backup copy of the telemetry file. Self-update does not copy the telemetry file (E.14).

### 27.4 Scope

**In the MVP:**

- **Inventory:** manual device entry (web, CLI, TOML/CSV import); sites, tags, and groups; interface annotations (interest class, sticky, WAN circuit, the circuit fields of E.41, capacity override, comments); policy-assigned annotations (META-012); file/API ownership (META-008).
- **Discovery:** SNMPv2c system, IF-MIB, and IP-MIB; scheduled and manual rediscovery; capability memory.
- **Identity:** persistent interface UUIDs, reconciliation, and admin review of ambiguous cases. Weights are calibrated on IOS XE field captures (ADR-015).
- **ICMP:** five-probe reachability over IPv4, and IPv6 where management addressing uses it. `icmp_gated` is the default; `snmp_fallback` and `icmp_only` are opt-in.
- **SNMP collection:** Stage 1 and Stage 2, HC counters, rates, errors, and uptime continuity.
- **SNMPv3** (moved into the MVP on 2026-12-20, E.50 #24): USM authentication and privacy (SNMP-001, SNMP-003), with SNMP-016's context name and UDP port on the credential, and a source address for each collector.
- **Scheduler:** hostname phase, anchored cadence, no overlap, and poll-health diagnostics.
- **Storage:** spool, ingestion, the Compact profile, rollups, and retention.
- **API and auth:** the API v1 subset needed by the web UI, TUI, CLI, and replication; local auth with admin and operator roles; sessions, CSRF protection, and Argon2id.
- **Web UI:** overview; device list (Attention/Active/Offline); device detail; interface detail with traffic, packet, error, and state graphs; SmokePing-style latency/loss graphs; a primary-interfaces dashboard; WAN/carrier and site views; top utilization and top errors; collector health; global search.
- **TUI:** device list, device detail, and health.
- **CLI:** `setup`, `config validate|show-effective|upgrade|new-options`, `doctor`, `check health`, `self-update`, `field collect`, import/export, `policy explain`.
- **Two-position operation** (section 27.5), in milestone M5.
- **Delivery tooling** (section 28).
- **Self-metrics** endpoint and `vakr check health` (OPS-001).

**Deferred past MVP.** The design stays in this document, but these are not implemented in the MVP:

- PostgreSQL, TimescaleDB, and ClickHouse adapters. The ports and contract tests exist so these can be added without redesign.
- Public anonymous dashboards.
- Adaptive interval changes (poll-health diagnostics stay on).
- Server-Sent Events (the MVP web UI polls with TanStack Query, ADR-035).
- OIDC/SSO.
- Multiple worker processes per collector.
- Asynchronous bulk export.
- `.rpm` packaging.
- Go components.
- Enterprise scale and endurance acceptance (TEST-001 to TEST-005, TEST-009, TEST-012, TEST-013).
- A formal WCAG audit (TEST-015). Pages are still built to UI-011 from the start.

SNMPv3 left this list on 2026-12-20: it is in the MVP now (E.50 #24). The Architect approved the rest of the list as deferred (E.50 #25).

### 27.5 Two-position design (ADR-024)

Goal: during a network partition, each position keeps collecting from every device it can still reach. Once the partition heals, both positions end up with complete history.

1. Each position runs a complete vakr node: collector, Compact storage, API/web, and TUI. Each node polls the full inventory from its own vantage point under its own collector UUID. Every device is therefore watched twice; the extra SNMP load is a few PDUs per device per minute, which is negligible at MVP scale.
2. One node is the metadata primary (`[node] role = "primary"`). The peer (`role = "peer"`) pulls inventory, policies, annotations, and users from the primary's API every 60 seconds. If the primary is unreachable, the peer keeps polling with its last-known metadata. A peer refuses metadata edits with a message that names the primary. Promoting a peer is a documented manual command (`vakr node promote`); a returning old primary becomes a peer with `vakr node demote`, and two primaries are reported as node health (ADR-024 decisions 23 to 30, E.39).
3. Each observation belongs to the collector that made it, so replication has no write conflicts. Each node pulls the other's observations from `/api/v1/replication/observations` in bounded batches. The per-collector spool sequence serves as the cursor, and observation UUIDs make inserts idempotent. A partition only delays replication; after it heals, the backlog drains oldest-first without starving local ingestion.
4. Peer traffic uses HTTPS (directly or through the documented reverse proxy) with a dedicated replication credential. That credential can reach only the replication and metadata-read endpoints. ADR-024 and Appendix E.13 fix the credential (`vkr_` tokens), the metadata endpoints, and the bounds.
5. Views show per-position state side by side. The composite device status (Appendix E.2) is "Down" only when every fresh collector reports the device down. A device that is down from one position and up from the other shows amber "Reachable from <position> only", which is often the first sign of a partition.
6. Latency, loss, and jitter are never merged across collectors, because the 55–70 ms between positions makes a merged RTT meaningless; graphs show one series per position. Counter values from different collectors are never summed (MPOL-003). Traffic graphs default to the local collector and can switch to the peer.
7. Replication lag, backlog, and the last successful exchange are visible on the health page, in metrics, in `vakr check health`, and in the TUI header.
8. The collector name defaults to the short hostname (SCHED-001). `[node] position = "east"` sets the label shown in the UI.

| ID | Requirement |
|---|---|
| MPOS-001 | vakr shall run with one position and should support two positions running concurrently. |
| MPOS-002 | Each position shall operate as a complete node that keeps collecting, storing, and serving views while isolated from the other position. |
| MPOS-003 | A peer shall pull metadata from the primary, continue on last-known metadata during isolation, and reject local metadata edits with a clear message. |
| MPOS-004 | Nodes shall replicate each other's observations by idempotent, cursor-based pull; replays shall create no logical duplicates. |
| MPOS-005 | After a partition heals, replication shall backfill every peer observation the source still retains, oldest first, within documented time bounds. |
| MPOS-006 | Replication shall use HTTPS and a dedicated least-privilege credential. A replication or peer failure is reported as node health, never as target state. |
| MPOS-007 | Device views shall show per-position state and a composite status that preserves per-collector evidence (MPOL-004). |
| MPOS-008 | Latency, loss, jitter, and counter-derived values shall never be merged or summed across collectors. |

| Test ID | Layer | Scenario | Required pass condition | Primary requirements |
|---|---|---|---|---|
| MPOS-T01 | System | Two nodes in separate network namespaces. Cut traffic between the nodes, and between west and half the simulated devices, for 10 minutes (the Architect, 2026-12-11; 30 minutes before). | Each node keeps polling everything it can reach. West shows the cut-off devices as unreachable from west only, and the composite status reads "Reachable from east only". | MPOS-001, MPOS-002, MPOS-007 |
| MPOS-T02 | System | Restore connectivity. | Replication backfills in both directions, oldest first. Per-collector row counts match the source, with no duplicate observation UUIDs. | MPOS-004, MPOS-005 |
| MPOS-T03 | System | Primary unreachable; an operator edits metadata on the peer. | The peer keeps polling with last-known inventory and refuses the edit, naming the primary. | MPOS-003 |
| MPOS-T04 | System | 60 ms emulated inter-position RTT (netem). | Latency graphs show separate east and west series, with no merged statistics. | MPOS-008 |
| MPOS-T05 | System | The primary is lost: promote the peer (`vakr node promote`), edit metadata on both nodes, restore connectivity, then demote the old primary (`vakr node demote`). Added 2026-10-27 (ADR-024 decisions 23 to 30, E.39). | Promotion is refused while the primary answers. After healing, both nodes report two primaries as CRITICAL node health while every device keeps its state. After demotion, the old primary's replicated metadata equals the new primary's, and its partition edits are reported and backed up. | MPOS-003, MPOS-006 |
| MPOS-T06 | System | Two nodes on the previous release are updated one at a time: the primary first in one run, the peer first in another (`MPOS_OLD_DEB`, `MPOS_UPDATE_FIRST`). Added 2026-12-13 (E.42, decision 15). | Between the two updates the peer copies no metadata of another schema and says why, keeps its last copy, both nodes go on polling, and each goes on copying the other's observations (E.57 #12). After the second update the copies agree, and each stored value has its new form on both. | MPOS-003, E.13 decision 6 |

### 27.6 MVP acceptance criteria

| ID | Criterion |
|---|---|
| MVP-ACC-01 | Each position collects the reference workload at 60 s, with at least 99% of the counted polls starting within ±5 s of schedule, no same-device overlap, and no systematic drift over 7 days. *E.50 #28, built by E.51 #25: the counted polls are every poll of every device that vakr polls, except a slot skipped because the device's previous poll was still running. Until then this row said "healthy-device polls".* |
| MVP-ACC-02 | Every monitored interface has traffic, packet, and error graphs at the 1 h, 24 h, 7 d, 30 d, and 400 d ranges. Graphs show gaps for missing data and no spikes across device reloads or counter discontinuities. |
| MVP-ACC-03 | *Dropped on 2026-12-20 (E.50 #22): no longer an MVP criterion.* During the parallel run, vakr's 5-minute average traffic rates agree with MRTG's for the same interfaces within ±2%, after aligning sample windows. Differences outside that tolerance are explained, not tuned away. |
| MVP-ACC-04 | *Dropped on 2026-12-20 (E.50 #22): no longer an MVP criterion.* From the same vantage point, vakr's median RTT agrees with SmokePing's within ±1 ms or ±5% (whichever is larger), and its loss counts are consistent with SmokePing's. |
| MVP-ACC-05 | 30 days of native data and 400 days of rollups are retained within the storage budget measured by ADR-021, and 400-day graphs render in under 2 s. |
| MVP-ACC-06 | Collection survives a service restart, a host reboot, and telemetry-store unavailability with no silent loss. An abrupt power loss loses no more than the documented fsync window (Appendix E.8) and records a telemetry-loss incident. |
| MVP-ACC-07 | Using only the install guide, a clean Ubuntu 26.04 host goes from `.deb` to collecting in under 15 minutes. `vakr self-update` moves between consecutive releases, including config upgrades, without manual edits, and rollback works. |
| MVP-ACC-08 | If two positions are deployed, MPOS-T01 through MPOS-T05 pass. One position is enough to satisfy the MVP. MPOS-T05 (promotion and demotion) joined on 2026-10-27, when the owner chose to build `vakr node promote` for the MVP. |
| MVP-ACC-09 | CheckMK or Nagios monitors vakr itself through `vakr check health` (OPS-001). |
| MVP-ACC-10 | A parallel run of at least 14 consecutive days alongside MRTG/SmokePing shows no unexplained gaps, and NetOps confirms that vakr answers its routine questions: uplink utilization, errors, and latency/loss history. *E.50 #22: NetOps's confirmation is dropped; the gaps part passed on production on 2026-12-17.* |

Passing MVP acceptance allows the owner to retire MRTG and SmokePing and starts RPM packaging (PKG-006).

### 27.7 Post-MVP direction

After MVP, work continues toward full v1 in this order unless the owner reprioritizes:

1. SNMPv3 (moved into the MVP on 2026-12-20, E.50 #24).
2. RPM packaging.
3. PostgreSQL metadata and ClickHouse telemetry (the Enterprise profile), with the ADR-016 benchmark.
4. Public dashboards.
5. Adaptive polling.
6. Multi-worker collectors.
7. SSE.
8. Enterprise acceptance (section 19.9).

Compatibility hardening, which ends the ADR-031 policy, starts when the project moves toward third-party and enterprise readiness.

### 27.8 Milestones (ADR-022)

From M1 onward, each milestone ends with a signed GitHub release that the production operator installs with `vakr self-update`, so production always runs the latest increment.

| Milestone | Delivers | Exit gate |
|---|---|---|
| M0 — Foundation docs | Repository, license, `VERSION`, blueprint 1.1, `CLAUDE.md`, `tools/md2html`, and the GitHub Pages workflow | Pages build passes the link check |
| M1 — Delivery pipeline | `pyproject.toml` taking its version from `VERSION`; CI gates QG-001 to QG-005, QG-007, and QG-009; a minimal `vakr` CLI (`--version`, plus skeletons of `doctor` and `check health`); `.deb` build with nfpm and a bundled interpreter; the signed release tool; `vakr self-update` with verify, install, config upgrade, restart, and rollback, plus the optional timer; the config layering and upgrade framework; field kit v1 (host facts, IOS XE SNMP walks, position RTT, GitHub egress); `tools/check-updates` | The operator installs v0.1.x on a production host and self-updates to the next release, and the first field bundle is received and decrypted on the development host |
| M2 — Core | Domain model, ports, and observation envelope; configuration and the v2c credential provider; Compact SQLite metadata and telemetry adapters with contract tests; ICMP math, rate, uptime, and policy logic; the ADR-021 benchmark | Unit and contract tests pass, and the benchmark meets budget |
| M3 — Collection | Unprivileged ICMP adapter; SNMP discovery and Stage 1/2 (PySNMP); scheduler; spool and ingestion; simulator built from field captures (snmpsim) | The production node collects the real inventory headlessly, and `vakr tui` and the CLI show current state |
| M4 — Viewing | Query services, the API v1 subset, local auth, web pages and graphs, TUI, identity reconciliation and review, rollups and retention, `vakr check health` | The parallel run with MRTG/SmokePing begins |
| M5 — Second position | Node roles, metadata pull, observation replication, per-position views, partition tests | MPOS-T01 to MPOS-T04 pass (if two positions are deployed) |
| M6 — Acceptance | Fixes from the parallel run, documentation, and MVP acceptance evidence | MVP-ACC-01 to MVP-ACC-10 pass, except MVP-ACC-03 and MVP-ACC-04, which are dropped (E.50 #22) |

### 27.9 Compact (MVP) configuration example

```toml
config_version = 1

[profile]
name = "compact"

[node]
role = "primary"            # primary | peer
position = "east"           # label shown in the UI
# primary_url = "https://vakr-east.example.net"   # required when role = "peer"

[polling]
default_interval = "60s"
reachability_strategy = "icmp_gated"

[telemetry]
native_retention_days = 30
rollup_retention_days = 400
rollup_interval = "15m"

# Description keywords (META-012). The packaged defaults already cover ISP, WAN,
# and UPLINK; this adds a site-specific keyword.
[[interface_classification.keywords]]
keyword = "TRANSIT"
tag = "transit"
interest = "primary"

[network]
# https_proxy = "http://proxy.example.net:3128"   # or use HTTPS_PROXY in the unit environment
# Enterprise TLS-inspection CA: install with `vakr tls trust-ca` (EGRESS-003)

[update]
repository = "robert-patrick-texas/vakr"
channel = "prerelease"      # stable | prerelease; prerelease also takes -rc builds
# hold_version = "0.4.2"    # pin; the update timer will not go past it
```

Every omitted option takes its packaged default (CFGM-001). Options appear in the packaged catalog when the milestone that implements them lands. Until then, validation rejects them as unknown; `[polling]`, for example, arrived with M3.

---

## 28. Delivery, update, and lifecycle tooling

### 28.1 Separating development from production

Development happens on the development host, which holds this repository. Production runs at a separate site operated by NetOps. Only two things cross between them: signed releases go to production, and encrypted field bundles come back. Nothing in production depends on reaching the development host.

```text
development host                                   production site
----------------                                   ---------------
code -> tools/release -> GitHub Release  --HTTPS-->  vakr self-update -> apt install .deb
                         (.deb, SHA256SUMS, .sig)     (optional daily timer)

inbox/ <- field_inbox.py <---- HTTPS URL or scp <--  vakr field collect -> bundle.tar.gz.p7m
```

### 28.2 Single version source

| ID | Requirement |
|---|---|
| VER-001 | The project version shall be defined only in the repository-root `VERSION` file. Python package metadata (dynamic version), `vakr --version`, Go builds (`-ldflags -X`), package versions (nfpm), release tags (`v<version>`), and documentation footers all derive from it. |
| VER-002 | `VERSION` holds a Semantic Versioning string, `MAJOR.MINOR.PATCH`, optionally followed by a `-rc.N` pre-release suffix. The release tool derives the PEP 440 form (`1.4.0rc1`) and the Debian/RPM form (`1.4.0~rc.1`) mechanically. |
| VER-003 | CI shall fail when a version string is hard-coded anywhere other than `VERSION`. Changelog headings and migration identifiers are allowlisted. |
| VER-004 | Before MVP acceptance, minor releases may contain breaking changes (ADR-031). The changelog marks each one and names the automatic migration that handles it. |
| VER-005 | Release notes open with a summary of one to three sentences, followed by the topics New, Changed, Fixed, and Additional Notes, in that order. A topic with nothing in it is left out, so a release with a single bug fix shows only Fixed. Additional Notes names every dependency held back on a known-good version (TOOLS-004) and what failed. `tools/release` stops a release whose changelog section breaks this layout (owner, 2026-11-14). |
| VER-006 | After the topics, release notes carry a lines-of-code table by language, generated with cloc over the files git tracks at the release commit. Only first-party content counts, and generated files are excluded: lockfiles and hash pins that record third-party packages, and generated JSON such as the OpenAPI document and benchmark digests. A statement under the table says that cloc produced the counts and that no dependencies or external components are included (owner, 2026-11-14). |
| VER-007 | After the lines-of-code table, release notes carry a versions table listing Python and the prominent components and dependencies, each with its version in the release. Once a previous release has a table, the table shows the old and new versions in two columns, with each changed version in bold. Versions come from what the release contains: the built package, the lockfiles, and the pins (owner, 2026-11-14; the latest release at that date was the first with the tables). |

| ID | Level | Scenario | Pass criteria | Requirement |
|---|---|---|---|---|
| VER-T01 | Unit | Changelog sections with a valid one-topic and a skipped-topic layout; a missing, long, or split summary; unknown, unordered, repeated, and empty topics; a held dependency named elsewhere; a full dry run with a good layout and a real release with a bad one | Valid layouts pass; every problem is reported; a bad layout stops a real release before it builds; published notes are the section, then the lines-of-code table, then the versions table | VER-005, TOOLS-004 |
| VER-T02 | Unit | A repository with first-party files, tracked lockfiles, and an untracked dependency; real and failing cloc | Only tracked, non-excluded files are counted; a failing cloc stops the notes instead of publishing zero; the table has a bold total and the first-party statement | VER-006 |
| VER-T03 | Unit | Versions from a pin, `uv.lock`, `package-lock.json`, and a `.deb` member; missing sources; a first and a later table; release ordering with a release candidate | Each version is read from its source; a missing one is an error; the first table has one column, later ones old and new with changed, added, and removed rows in bold; the previous release is the newest older one | VER-007 |

### 28.3 Self-update

| ID | Requirement |
|---|---|
| UPD-001 | `vakr self-update`, run as root, shall find the newest release in the configured repository and channel and download its `.deb`, `SHA256SUMS`, and `SHA256SUMS.sig`. It verifies the signature against the release signers file shipped in the installed package, then the checksum. Any failure stops the update before the system changes. |
| UPD-002 | After verification, self-update shall: <br>1. back up the metadata database, operator configuration, and unit drop-ins; <br>2. cache the currently installed package for rollback; <br>3. install the new package with `apt-get install`, so dependencies resolve; <br>4. run `vakr config upgrade` (section 28.4) and the database migrations; <br>5. restart services and run post-update health checks; <br>6. print a summary with a changelog excerpt and the new configuration options. |
| UPD-003 | An optional `vakr-update.timer`, disabled by default and enabled with `systemctl enable --now vakr-update.timer`, shall run `vakr self-update --yes --if-newer` daily with a randomized delay of up to 4 hours. |
| UPD-004 | Other modes: <br>• `vakr self-update --check` only reports whether an update exists. <br>• `--version X` installs a specific release. <br>• `--file PKG --sums SUMS --sig SIG` installs verified artifacts that were transferred by hand to a host without GitHub access. <br>Proxies and extra trusted CAs follow EGRESS-001 and EGRESS-002. |
| UPD-005 | `vakr self-update --rollback` shall reinstall the cached previous package and restore the pre-update metadata backup and configuration. Telemetry migrations during the MVP shall be additive, so rollback needs no telemetry restore. Any exception is flagged in the release notes and blocks timer-driven updates. |
| UPD-006 | If post-update health checks fail, self-update shall: <br>• leave services in their previous state where possible; <br>• report the failure clearly and exit non-zero; <br>• record the outcome where `vakr check health` reports it. <br>The timer shall not retry a failed version until a newer release appears or an operator intervenes. |
| UPD-007 | A lock prevents concurrent updates. Every step emits structured journald events with stable IDs, and secrets never appear in update logs. |
| UPD-008 | `[update] hold_version` pins the deployment; timer-driven updates will not go past it. |

| Test ID | Layer | Scenario | Required pass condition | Primary requirements |
|---|---|---|---|---|
| UPD-T01 | Packaging | Install release N on a clean Ubuntu 26.04 container, then self-update to N+1 | Services restart healthy, configuration is upgraded, and the summary is printed | UPD-001, UPD-002 |
| UPD-T02 | Security | Tampered `.deb`, tampered `SHA256SUMS`, or a bad or missing signature | Update refused before any system change | UPD-001 |
| UPD-T03 | Failure | Forced post-update health failure | Previous package, metadata, and configuration are restored; exit is non-zero; the timer does not retry the same version | UPD-005, UPD-006 |
| UPD-T04 | Offline | `--file` install of verified artifacts with no network | Succeeds | UPD-004 |
| UPD-T05 | Timer | Timer enabled; newer release present, then absent, then beyond `hold_version` | Updates exactly once, then no-ops, and respects the hold | UPD-003, UPD-008 |
| UPD-T06 | Failure | An update after which a service that ran before does not run: it never starts, it dies after each start, or systemd's start limit refuses it; several updates and rollbacks in ten minutes | The update fails, names the service, and is rolled back; a rollback whose services stay down is reported as failed; the start limit never keeps a service down; a service that was stopped before is not looked at | UPD-006, SVC-009 |
| UPD-T07 | Failure | A mistake in a file that a service reads at its start, saved while the services run, or left by a refused `apt install`; then self-update, by hand or by the timer, `--rollback`, or `vakr db migrate`; the same after the correction, with the installation still unfinished | Self-update downloads and changes nothing, and says what to correct or run; with no service running it goes on, because the update may be the cure; a rollback does not restart onto files or a schema that the release refuses; `vakr db migrate` refuses too, unless told to go on; a service that had failed keeps that state | UPD-006, CFGM-003, MIG-001 |

### 28.3.1 Outbound HTTPS, proxies, and enterprise TLS inspection

Production hosts reach GitHub either directly or through an enterprise proxy. Some enterprises decrypt outbound traffic and re-sign it with their own CA, so vakr must be able to trust that CA. Verification is never turned off.

| ID | Requirement |
|---|---|
| EGRESS-001 | All outbound HTTPS shall use one shared client configuration. That covers release checks and downloads, the field kit's reachability test, and peer replication. Proxies come from `[network] https_proxy` and `no_proxy`, falling back to the standard `HTTPS_PROXY` and `NO_PROXY` environment variables. Proxy credentials come from the credential provider and never from plain configuration. |
| EGRESS-002 | The trust store shall be the OS store plus every PEM certificate in `/etc/vakr/tls/ca.d/`. The OS store is `/etc/ssl/certs/ca-certificates.crt` on Ubuntu and `/etc/pki/tls/certs/ca-bundle.crt` on the RHEL family. The bundled interpreter shall not rely on its compiled-in CA paths. |
| EGRESS-003 | `vakr tls trust-ca FILE [--name NAME] [--system]` shall: <br>• check that the file is a PEM X.509 certificate with `basicConstraints CA:TRUE` that is within its validity period; <br>• check that it meets the strict X.509 profile that Python 3.13+ enforces through OpenSSL (`VERIFY_X509_STRICT`): a version 3 certificate with critical `basicConstraints`, `keyUsage` including `keyCertSign`, a subject key identifier, and an authority key identifier unless self-signed. A CA that fails is refused by default. The message lists each missing item and asks the enterprise to reissue the CA. If that isn't possible, it names the `network.tls_strict_x509 = false` fallback (EGRESS-007). A CA whose `keyUsage` is present but omits `keyCertSign` is refused in both modes, because OpenSSL rejects it whether or not the strict profile is on; <br>• print its subject, SHA-256 fingerprint, and expiry so the operator can compare them with an out-of-band source; <br>• after confirmation (or `--yes`), install it into `/etc/vakr/tls/ca.d/` as root-owned, mode `0644`. <br>`--system` also adds it to the OS store (`update-ca-certificates` or `update-ca-trust`). `vakr tls list` and `vakr tls remove NAME` manage installed CAs. Every change is audited. |
| EGRESS-004 | There shall be no configuration key, flag, or environment variable that disables certificate or hostname verification. Relaxing only the strict-profile checks (EGRESS-007) does not count as disabling verification. |
| EGRESS-005 | `vakr doctor` and `vakr self-update --check` shall diagnose egress step by step: DNS, proxy connect, TLS handshake, and the GitHub API and release-asset hosts. When the presented certificate's issuer is untrusted, the output names that issuer and suggests `vakr tls trust-ca`. |
| EGRESS-006 | A trusted CA expiring within 30 days shall make `vakr check health` report WARNING; an expired one reports CRITICAL. |
| EGRESS-007 | `network.tls_strict_x509` (default `true`) controls the strict X.509 profile for outbound HTTPS. Setting it to `false` clears only OpenSSL's strict-profile flag. Chain signatures, validity periods, certificate purpose, and hostname checks still apply. While it is `false`: <br>• `trust-ca` installs a non-compliant CA with a warning that lists the missing items; <br>• `vakr check health` reports WARNING; <br>• `vakr doctor --network` names the setting. <br>When a handshake fails only because of strict-profile rules (for example, an inspection proxy issuing leaf certificates without an authority key identifier), the EGRESS-005 diagnosis says so and names this fallback. |

| Test ID | Layer | Scenario | Required pass condition | Primary requirements |
|---|---|---|---|---|
| EGRESS-T01 | Integration | A TLS-intercepting proxy re-signs traffic with a test CA | Update check fails with an issuer-naming diagnosis, then succeeds after `vakr tls trust-ca` | EGRESS-002, EGRESS-003, EGRESS-005 |
| EGRESS-T02 | Security | Leaf, expired, or non-PEM certificate given to `trust-ca` | Rejected with a clear reason; nothing installed | EGRESS-003 |
| EGRESS-T03 | Unit | Proxy settings from config, environment, and `no_proxy` | Precedence and bypass match documentation | EGRESS-001 |
| EGRESS-T05 | Integration | CA missing `keyUsage`, and a server chain whose leaf lacks an authority key identifier | Refused by default, with each reason listed and EGRESS-007 named. With `tls_strict_x509 = false`: installed with a warning, handshake succeeds, health reports WARNING. A wrong hostname still fails in both modes. | EGRESS-003, EGRESS-005, EGRESS-007 |
| EGRESS-T04 | Static | Search for code that disables verification (`CERT_NONE`, `check_hostname = False`, `verify=False`) | None found outside tests that prove rejection | EGRESS-004 |

### 28.4 Configuration layering and upgrade merge

| ID | Requirement |
|---|---|
| CFGM-001 | Every option's default shall ship in `/opt/vakr/share/defaults/` as documented, read-only, package-owned TOML. Operator files under `/etc/vakr/` hold only overrides, so options added in a new release take effect with their documented defaults without operator action. |
| CFGM-002 | Operator files carry `config_version`. Each release ships ordered, declarative config migrations: rename, move, remove, change type or units, split, and value transforms. `vakr config upgrade` applies them in order, keeps the operator's comments and formatting, writes a timestamped backup, and prints a diff. Self-update runs it automatically. |
| CFGM-003 | `vakr config upgrade --dry-run` shows the diff without writing. Any migration or validation failure leaves operator files untouched and aborts the update before services restart. |
| CFGM-004 | `vakr config new-options [--since VERSION]` lists options added since the deployment's previous version, with defaults and descriptions. `--annotate` appends them as commented-out entries to the relevant operator file, so operators find them where they edit. |
| CFGM-005 | The package shall not ship operator-edited files as dpkg conffiles, because that causes interactive upgrade prompts. `postinst` creates `/etc/vakr/config.toml` from a template only when it does not exist. |
| CFGM-006 | After an upgrade, an unknown key is a validation error. The error names the file, line, and key, and suggests the closest valid key or the migration that removed it. |
| CFGM-007 | Inventory, policy, and dashboard records managed as files (META-008) use the same `config_version` and migration mechanism. |

| Test ID | Layer | Scenario | Required pass condition | Primary requirements |
|---|---|---|---|---|
| CFGM-T01 | Integration | Upgrade to a release that adds options | New options apply their defaults with no operator edits | CFGM-001 |
| CFGM-T02 | Unit | Rename and move migrations | Values and operator comments are preserved; a backup and diff are produced | CFGM-002 |
| CFGM-T03 | Failure | A migration or validation fails | Operator files are byte-identical to before; the update aborts before restart | CFGM-003 |
| CFGM-T04 | CLI | `new-options` and `--annotate` | The output lists exactly the added options; annotation is idempotent | CFGM-004 |
| CFGM-T05 | Integration | Skip several releases in one upgrade | Every intermediate migration applies in order | CFGM-002 |
| CFGM-T06 | CLI | An older file of records, `inventory.toml` or `policies.toml`, without or with a `config_version` | Every reader, the collector included, reads it the same before and after the upgrade and writes nothing; the upgrade keeps comments, mode, and a backup; a second run changes nothing | CFGM-007, CFGM-002 |
| CFGM-T07 | Failure | A file of records does not migrate, or fails its own checks or size bound afterwards | Every operator file is byte-identical to before, `config.toml` included | CFGM-007, CFGM-003 |
| CFGM-T08 | CLI | `--dry-run` with an older file of records, and with none | The diff names the file; nothing is written; a missing file is no error | CFGM-007, CFGM-003 |
| CFGM-T09 | CLI | A file of records from a newer release | Every reader and the upgrade refuse it, naming its version and the one this release reads | CFGM-007 |
| CFGM-T10 | Unit | `vakr inventory export --format toml` | The export states the current `config_version` and reads back unchanged | CFGM-007, META-010 |
| CFGM-T11 | Unit | `scale` with `decimals`; `rename`, `scale`, and `split` in lists of tables | Half up in decimal arithmetic, and a positive value never becomes 0; comments stay with their keys; a rename onto a key that is set is refused, naming the entry | CFGM-007, CFGM-002 |
| CFGM-T12 | CLI | An inventory outside the configuration directory, or a link to a file inside or outside it | The upgrade does not open or change a file outside, says so in one line, and the collector starts on the old file; `--include-outside` rewrites it; a link stays a link | CFGM-007, UPD-005 |
| CFGM-T13 | Unit | Generated files: tables of every kind in any order, comments, odd spacing, strings that look like headers, LF or CRLF | Only the lines of a migrated key and of the version change; region texts add `[[regions]]` tables above the first site, and a code that is another site's code or name goes with its line; every other byte stays in place, but headers of one kind that are spelled in two ways, such as `[[sites]]` and `[[ sites ]]`, all take the first spelling; the new text reads as the old one did in memory, or the file is refused by name | CFGM-002, CFGM-007 |
| CFGM-T14 | Failure | A write fails before or after the rename, a restore fails, or a person saves the file meanwhile | Every restore is tried; each file not put back is named, with the backup; the person's edit stays; "unchanged" is said only when it is true | CFGM-003 |
| CFGM-T15 | Packaging | `apt install` of a release that refuses a file: one in an older format, one at the current version with a bad value, and one on a first install; on a host with needrestart, with the services running | `apt` succeeds; no database is made or migrated, and no service is restarted, by the package, by needrestart, or by a later `apt` run; the message names the file, the key, and the count of problems, and gives the command that finishes the installation; after the correction that command migrates and restarts. The same for a migration that fails, but there `apt` fails too. Only a refusal (exit 78) is called a refused file | CFGM-003, CFGM-006, PKG-003 |
| CFGM-T16 | CLI | `vakr config edit` of each operator file, with an editor that saves a mistake, corrects it, gives up, changes nothing, or fails; with a mistake in another file; with a file that somebody else saves meanwhile | Only content that the services take replaces the file, which keeps its mode, its owner, and a link to it; after a refusal it is byte-identical; a mistake elsewhere is named and blocks nothing, but a new conflict with another file blocks; what another broken file makes uncertain is named too; no pair of mistakes in two files keeps either from being corrected; the next step starts a service that is down; a new file can be read by the services; no copy stays, also after a lost connection; no secret is in a message, and `credentials.toml` gets no backup | CONF-011, CFGM-003, SEC-003 |

### 28.5 Field data from production

Whenever development needs information from production, a collection tool is built or extended first, so the operator runs one command instead of following manual steps.

| ID | Requirement |
|---|---|
| FIELD-001 | `vakr-fieldkit` shall use only the Python standard library and run on a production host without vakr installed. It ships as one self-contained zipapp (`vakr-fieldkit.pyz`) attached to every GitHub release, and runs on the project's Python version (3.15), obtained independently of the system Python. Before vakr is installed, the operator runs it with `uv run --python 3.15 vakr-fieldkit.pyz`. Once vakr is installed, `vakr field collect` runs it with the bundled interpreter. External commands such as `snmpwalk` and `journalctl` are called with argument lists only, never through a shell. |
| FIELD-002 | The data-driven collection profiles are: <br>• `host`: OS, kernel, CPU, memory, disks, time sync, `ping_group_range`, Python version, and HTTPS reachability to GitHub; <br>• `snmp`: bounded walks of the system, IF-MIB, IP-MIB, ENTITY-MIB's physical table, CISCO-STACKWISE-MIB's stack tables, and any named extra subtrees for listed devices, each walk bounded in records and in time, rate-limited to protect device control planes; <br>• `paths`: ICMP RTT and loss to the peer position and to sample devices; <br>• `vakr`, when installed: version, redacted effective configuration, `doctor` output, health snapshot, recent journald events, schema versions, and storage statistics. <br>• *Removed by E.51 #26 (E.50 #22):* `mrtg`, `smokeping`, and `acceptance`, for the parallel run (MVP-ACC-03, MVP-ACC-04): MRTG's and SmokePing's targets and recent data without any credential, and the application's comparison export (Appendix E.34). <br>A new need adds a profile, not a new tool. |
| FIELD-003 | The output shall be one bundle, `vakr-field-<host>-<time>.tar.gz`, the time in the master time zone with its offset, such as `20261020T061500-0400` (ADR-039). Its `manifest.json` lists the tool version, profiles, non-secret parameters, timings, and errors, plus a SHA-256 for every member. |
| FIELD-004 | SNMP communities and other credentials shall be read from a protected local file or an interactive prompt, never from command-line arguments, and shall never be written into the bundle. A redaction test corpus proves this. |
| FIELD-005 | `--pseudonymize` shall replace IP addresses, MAC addresses, hostnames, serial numbers, `sysContact`, `sysLocation`, and free-text descriptions with consistent pseudonyms. It uses a keyed HMAC whose key belongs to one collection: every production host that pseudonymizes for it, primary or secondary platform, uses the same key, which never leaves those hosts and never travels in a bundle (owner, 2026-10-27; Appendix E.34 decision 7). It preserves structure so captures remain valid simulator fixtures. |
| FIELD-006 | Bundles are encrypted by default to the development host's recipient certificate, which ships with the tool. The output is a standard CMS AuthEnvelopedData file (RFC 5083) named `*.tar.gz.p7m`, using AES-256-GCM content encryption (RFC 5084) and an RSA-3072 recipient key with RSA-OAEP/SHA-256 key transport. Encryption runs `openssl cms`, called with an argument list; OpenSSL 3.0 or newer is required and preflight checks for it. Only the development host can decrypt the bundle, so the transfer location doesn't need to be trusted, and GCM authentication means a modified bundle fails to decrypt. `--no-encrypt` exists only for bundles that stay on the production host. |
| FIELD-007 | For transfer, the operator either places the encrypted bundle at any HTTPS URL this host can reach (`tools/fieldkit/field_inbox.py fetch <url>`) or copies it with `scp` into `~/vakr-inbox/` on this host. |
| FIELD-008 | `tools/fieldkit/field_inbox.py` shall decrypt with the recipient private key stored outside the repository (`~/.config/vakr-field/recipient-key.pem`, mode `0600`), verify the manifest checksums, extract into the git-ignored `inbox/<bundle-id>/`, and print a summary. It rejects archive members with absolute paths, `..` components, or links. |
| FIELD-010 | The field kit's GitHub reachability test (FIELD-002 `host` profile) shall accept the same proxy and CA options as vakr (`--proxy`, `--ca-file`). It shall report the issuer of the certificate presented for `github.com`, so the development side learns whether an enterprise TLS-inspection proxy is in the path before vakr is installed. |
| FIELD-009 | The field kit shall change nothing on the production host, finish within bounded time, and end by printing one line that names the output file and the next step. |

### 28.6 Packaging

| ID | Requirement |
|---|---|
| PKG-001 | The MVP shall ship as `vakr_<version>_amd64.deb` for Ubuntu 26.04 LTS, built with nfpm from a packaging spec that will also produce the later `.rpm`. |
| PKG-002 | The package installs its files under `/opt/vakr`: a relocatable CPython build of the project's pinned Python version (`python/`), a locked virtual environment (`venv/`), defaults (`share/defaults/`), release signers (`share/release-signers`), unit-file sources (`share/systemd/`), and documentation (`share/doc/`). The only files outside `/opt/vakr` are the integration points the OS requires to be in system paths: systemd units in `/usr/lib/systemd/system/`, `sysusers.d` and `tmpfiles.d` entries in `/usr/lib/`, and the `/usr/bin/vakr` symlink. Operator configuration (`/etc/vakr`), state (`/var/lib/vakr`), and cache (`/var/cache/vakr`) are created by the package but never overwritten by it. |
| PKG-003 | Maintainer scripts create the `vakr` system user and group, the `vakr-admin` and `vakr-view` groups (E.12), `/var/lib/vakr`, `/var/cache/vakr`, and `/etc/vakr` with `secrets/` at mode `0750`. On first install, collection does not start until `vakr setup` has created the first admin and set the node role and position. On upgrade, only services that were running are restarted. |
| PKG-004 | Package builds are reproducible from the lockfile in a clean `ubuntu:26.04` container. They produce no `lintian` errors except tags overridden with a written justification in the package's lintian overrides, such as `dir-or-file-in-opt` (the owner chose `/opt/vakr`) and bundled-interpreter tags. |
| PKG-005 | `apt remove` keeps configuration and data. `apt purge` removes configuration but keeps the telemetry history in `/var/lib/vakr`, and prints a notice. Deleting that history requires `vakr data purge`. |
| PKG-006 | RHEL-family `.rpm` packaging (AlmaLinux, Rocky Linux, RHEL) starts only after the MVP reaches production-level robustness and can replace basic MRTG and SmokePing functionality (MVP-ACC-10). |

### 28.7 Release process

1. Check for the latest version of every component and dependency with `tools/check-updates` (TOOLS-001), and apply every update, whatever its age. Hold one back on its known-good version only when it fails vakr's tests and there is no simple fix, as a recorded exception that the release notes name under Additional Notes; test it again when that component publishes its next release (TOOLS-002, TOOLS-004).
2. Bump `VERSION`, and write the release's `CHANGELOG.md` section in the release-notes layout (VER-005), with breaking changes, migrations, and new options.
3. Confirm CI is green on `main`.
4. Run `tools/release`. Its preflight runs `tools/check-updates --gate` again, so a dependency released since step 1 stops the release until it is applied or held (TOOLS-005). It also checks the changelog section's layout (VER-005). It builds the `.deb`, the field kit and the SBOM in a clean container, writes `SHA256SUMS`, signs it with the release SSH key (`ssh-keygen -Y sign -n vakr-release`), checks that every asset is there and the `.deb` holds what it must (QG-011, E.52 #14), and appends the lines-of-code and versions tables to the notes (VER-006, VER-007). Then it tags `v<version>` and creates the GitHub release. No release is marked pre-release on GitHub unless the owner asks for it: every packaged version must be available as a normal download, and GitHub's latest links skip pre-releases (owner, 2026-10-28; until then every 0.x release was marked).
5. Smoke-test a self-update from the previous release in a container (UPD-T01).
6. Documentation publishes to GitHub Pages automatically.

**Release trust (ADR-026).** The release signing key:

- is passphrase-protected and held on the development host, not in GitHub secrets;
- is listed in the package in `allowed_signers` format, so verification needs only `ssh-keygen`, which is present on every supported host;
- is rotated by shipping the new signer in a release signed with the old key.

CI may build artifacts for testing but cannot sign releases.

### 28.8 Tool and dependency currency

| ID | Requirement |
|---|---|
| TOOLS-001 | `tools/check-updates` shall report newer versions of Python, Go, uv, ruff, ty, nfpm, locked Python dependencies, Python packages pinned in requirements files outside the lockfile (the package build's hash-pinned build backend), Go modules, pinned GitHub Actions, and the web UI's npm packages and Node release (ADR-035), with links to release notes. |
| TOOLS-002 | Each release runs `tools/check-updates` and applies every available update, whatever the release's age: a release published the same day is adopted like any other, and no tool may impose a minimum release age (Dependabot's cooldown is turned off, npm's `min-release-age` is 0, and uv's `exclude-newer` is overridden by the check). The only accepted reason to stay behind is a failed vakr test (TOOLS-004). Automated update PRs (Dependabot or Renovate) may supplement this but do not replace it (ADR-036). |
| TOOLS-003 | Moving to a new Python minor version is a normal release change. `.python-version`, `requires-python`, the bundled interpreter, and the CI matrix change together, and the release notes say so. |
| TOOLS-004 | When a new release of a dependency fails vakr's tests, vakr stays on the last-known-good version and records an exception in `tools/check-updates/update-exceptions.toml`: the item, the failing version, what failed, and the date. The release's changelog lists every hold under Additional Notes (VER-005). `tools/check-updates` shows the item as `held` while the failing release is the newest, and as `update available` again once a newer release is published, so the hold is retested with every new release of the dependency. An exception that no longer matches the report is an error. |
| TOOLS-005 | `tools/release` runs `tools/check-updates --gate` in preflight, when the release starts, and stops unless every item is current or held. An item that could not be checked (`unknown`) also stops it; an item the repository does not pin (`reference`) does not. |

| Test ID | Layer | Scenario | Required pass condition | Primary requirements |
|---|---|---|---|---|
| TOOLS-T01 | Unit | Version parsing and pre-release ordering | Stable, pre-release, and mixed forms compare correctly | TOOLS-001 |
| TOOLS-T02 | Unit | Each source parser on recorded API responses | Current, latest, and status are correct with no network access | TOOLS-001 |
| TOOLS-T03 | Unit | Workflow `uses:` lines, including SHA pins with `# vX.Y.Z` comments | Pins are compared with the latest releases correctly | TOOLS-001 |
| TOOLS-T04 | Integration | End-to-end table and JSON output, exit codes, network outage | An outage yields `unknown` rows and never a crash; `--fail-on-outdated` exits 1 | TOOLS-001, TOOLS-002 |
| TOOLS-T05 | Unit | Configuration errors and failure containment | Bad config exits 2; `uv.lock` is never modified | TOOLS-001 |
| TOOLS-T06 | Unit | Recorded exceptions against latest releases equal to, newer than, and older than the failed one; an item with nothing pending or not in the report; a malformed exceptions file | `held` only while the failed release is the newest; `update available` with a retest note once a newer one exists; every stale exception is a problem; a malformed file exits 2 | TOOLS-004 |
| TOOLS-T07 | Integration | `--gate` with current, held, outdated, unknown, and stale-exception reports | Exits 1 for an update, an unknown row, or an exception problem, and 0 for current, held, and reference rows; the last line names what blocks | TOOLS-005 |
| TOOLS-T08 | Unit | Release preflight with a passing, failing, and missing `update_check` command | A non-zero exit or a missing command blocks the release with the command's last line; vakr's `release.toml` runs the gate | TOOLS-005 |
| TOOLS-T09 | Unit | `@types/node` against the Node pin's major line; a builder image's Go tag; an unpinned tool | The newest stable release of the pinned major is the latest; the image tag is compared with go.dev; the unpinned tool is `reference` | TOOLS-001 |
| TOOLS-T10 | Unit | Repository settings that could delay a release by its age | Every Dependabot entry excludes all dependencies from its cooldown, `web/.npmrc` sets `min-release-age=0`, and the lockfile check overrides `exclude-newer` | TOOLS-002 |
| TOOLS-T11 | Unit | Requirements files with hashes, continuations, markers, extras, ranges, and options; a missing file and one with no exact pin | Every exact `name==version` pin is compared with PyPI and an outdated one stops `--gate`; a missing or pin-less file is `unknown`, never absent | TOOLS-001 |

### 28.9 Documentation publishing

| ID | Requirement |
|---|---|
| DOCPUB-001 | Every `.md` file in the repository shall be published as HTML to GitHub Pages on each push to `main`, using `tools/md2html`. |
| DOCPUB-002 | The Pages build shall fail on broken internal links or anchors (`md2html --check`). This also implements QG-009 for Markdown. |
| DOCPUB-003 | Generated HTML shall be self-contained (no CDN), readable at phone width, and support light and dark themes. Each page links to its source on GitHub. |
| DOCPUB-004 | Every page shall show a link to the GitHub repository at the top. Every page shall also have a navigation index down the left side that lists all published pages, grouped by directory, with the current page marked. At phone width the index collapses behind a toggle and works without JavaScript. |

---

## 29. Portable scaffolding tools

### 29.1 Rule

Tools that support development and operations, rather than network monitoring itself, shall be built so another project can reuse them with configuration changes only. Each such tool shall:

1. import nothing from vakr's domain, application, or adapter packages;
2. take project-specific values (names, repository, paths, key files, profiles) from arguments or a small config file, never from constants;
3. have its own README, its own tests, and an Apache-2.0 header;
4. be a small self-contained directory that another project can vendor by copying it: one entry-point script, plus sibling modules and templates where the 300-line limit (section 17.2) requires them. Development tools declare dependencies with PEP 723 inline metadata in the entry point. Tools that run on production hosts use only the Python standard library. All tools target the project's Python version and get it from `uv` or the bundled interpreter, never from the OS, so no tool supports an older Python;
5. move to its own repository once a second project adopts it (ADR-030).

An import-boundary test in CI enforces rule 1 for code under `src/vakr/lifecycle/` and `tools/`.

### 29.2 Inventory

| Tool | Purpose | Runs on | Location | Form |
|---|---|---|---|---|
| md2html | Markdown → HTML site with link checking | Development host, CI | `tools/md2html/` | Entry script, render module, and template |
| check-updates | Reports newer toolchain and dependency versions | Development host | `tools/check-updates/` | Entry script plus sibling modules, config-driven |
| check-version | Enforces the single version source (VER-003) | CI | `tools/check-version/` | Single file |
| check-docstrings | Enforces docstring sections and `Args` consistency (QG-003) | CI | `tools/check-docstrings/` | Entry script plus rules module |
| check-loc | Enforces the 300-line file limit (QG-004) | CI | `tools/check-loc/` | Single file |
| check-coverage | Holds each critical module to a branch-coverage floor (QG-006, E.52 #16) | Development host, CI | `tools/check-coverage/` | Single file, configured in `[tool.check-coverage]` |
| release | Builds, checksums, signs, tags, and publishes | Development host | `tools/release/` | Entry script plus sibling modules, config-driven |
| sbom | Checks the licences of the Python packages a build ships, and writes the release's SBOM, with the bundled interpreter and its libraries (QG-008, SEC-017, E.52 #12 and #13, E.55 #12 to #14) | Development host, CI, package build | `tools/sbom/` | Entry script plus sibling modules, standard library only |
| fieldkit | Collects production data into one encrypted bundle | Production | `tools/fieldkit/`, also `vakr field collect` | Entry script plus sibling modules, standard library only, shipped as the single-file zipapp `vakr-fieldkit.pyz` |
| field-inbox | Fetches, decrypts, verifies, and extracts bundles | Development host | `tools/fieldkit/field_inbox.py` | Entry script plus sibling modules |
| acceptance | *Removed by E.51 #26 (E.50 #22).* Compared parallel-run bundles with MRTG and SmokePing into acceptance evidence (MVP-ACC-03, MVP-ACC-04) | Development host | `tools/acceptance/`, removed | Entry script plus sibling modules, config-driven |
| testrun | Runs pytest on as many workers as the host has free, and between releases fewer tests when only a tool, a document or a test file changed (QG-013, QG-014) | Development host, CI | `tools/testrun/` | Entry script plus sibling modules, configured in `[tool.testrun]` |
| self-update | Verified GitHub-release updater with pre- and post-install hooks | Production | `src/vakr/lifecycle/update/` | Library plus CLI, parameterized by repository, package, signers, and hooks |
| config-upgrade | Overrides-only layering, versioned TOML migrations, new-option reporting | Production | `src/vakr/lifecycle/configmerge/` | Library; migrations are data |

---

## Appendix A. Terminology

| Term | Meaning |
|---|---|
| Collector | A monitoring host or logical observation point with stable identity. |
| Worker | A process that schedules and performs polling within a collector. |
| DevicePoll | One scheduled attempt to observe one device. |
| Stage 1 SNMP | `sysUpTime` plus exact interface admin/oper state checks. |
| Stage 2 SNMP | Counter collection for interfaces confirmed up/up. |
| Native telemetry | Full-resolution observations retained during the native window. |
| Rollup | Aggregated historical observation for a longer bucket. |
| Current state | Latest derived operational state, including age and quality. |
| Stale data | Data older than the freshness threshold; not equivalent to down. |
| Stale interface | Interface lifecycle state after prolonged inactivity, distinct from data staleness. |
| Quality flag | Explicit evidence about completeness, baseline validity, collector/storage condition, or confidence. |
| Circuit interface | An interface explicitly annotated as a WAN/service-provider circuit endpoint for monitoring views. |
| Sticky interface | An interface intentionally displayed at the top of a device’s interface list. |
| Observation point | Logical network vantage point represented by a collector identity. |
| Not attempted | Work the collector did not execute; it is unknown, not a target failure. |

## Appendix B. Requirements traceability template

```markdown
| Requirement | Status | Code/module | Tests | Documentation | ADR/notes |
|---|---|---|---|---|---|
| ICMP-004 | Implemented | src/vakr/... | ICMP-T03, ICMP-T04 | docs/... | — |
```

Statuses: `Not started`, `In progress`, `Implemented`, `Verified`, `Deferred-approved`, `Not applicable-approved` (extended by Appendix E.50 #20).

## Appendix C. Initial ADR backlog

| ADR | Decision | Initial status |
|---|---|---|
| ADR-001 | Focused MRTG/SmokePing successor; not a full NMS | Accepted baseline |
| ADR-002 | Python asyncio initial implementation; Go only after profiling | Accepted baseline |
| ADR-003 | Persistence profiles and repository abstraction | Accepted by this consolidation; owner review recommended |
| ADR-004 | Immutable device/interface UUIDs; `ifIndex` observed only | Accepted baseline |
| ADR-005 | Two-stage SNMP status then conditional counters | Accepted baseline |
| ADR-006 | Aggregate packet components; persist only total packet counters/rates | Accepted baseline |
| ADR-007 | Scheduler phase/order modes | Accepted baseline |
| ADR-008 | Durable append spool; volatile memory not sole durability | Accepted baseline |
| ADR-009 | Enterprise 30-day native and 15-minute rollup through day 400 | Accepted baseline |
| ADR-010 | Local auth with admin and operator/user roles | Accepted baseline |
| ADR-011 | Alerting remains external | Accepted baseline |
| ADR-012 | Adaptive diagnostics always on; interval changes opt-in | Accepted baseline |
| ADR-013 | FastAPI/Jinja/HTMX/ECharts web stack and Textual TUI | FastAPI and Textual accepted; the Jinja/HTMX presentation layer is superseded by ADR-035 (2026-10-21) |
| ADR-014 | MessagePack append-segment spool envelope | Proposed default; validate in Phase 10 |
| ADR-015 | Interface reconciliation weights and auto-match thresholds | Required before Phase 6 completion |
| ADR-016 | ClickHouse physical schema, ordering, partitioning, codecs, projections | Required from benchmark before Enterprise release |
| ADR-017 | `snmp_fallback`/`snmp_only` reachability strategies | Proposed extension; included opt-in in MVP; owner confirmation before v1 |
| ADR-018 | Apache-2.0 license | Accepted 2026-10-19 |
| ADR-019 | Product name `vakr` | Accepted 2026-10-19 |
| ADR-020 | Public dashboard exposure posture and optional network restrictions | Owner decision before production publication; deferred past MVP |
| ADR-021 | Compact profile: SQLite telemetry with time partitioning for 30/400-day retention | Accepted on benchmark evidence (layout C+H, every pass criterion met at 2× the MVP workload); owner sign-off pending |
| ADR-022 | MVP walking-skeleton milestone order (section 27.8) supersedes the phase order until MVP acceptance | Accepted 2026-10-19 |
| ADR-023 | Unprivileged ICMP datagram sockets; no `CAP_NET_RAW` by default | Accepted 2026-10-19 |
| ADR-024 | Multi-position: independent full nodes, metadata primary, pull replication of observations | Accepted for implementation 2026-10-22 (M5 part A: roles, `vkr_` tokens, metadata pull); owner to confirm |
| ADR-025 | Packaging with `nfpm`; all installed files under `/opt/vakr` (bundled relocatable interpreter, venv, defaults, signers), with only OS integration points outside it | Accepted 2026-10-20 (owner: install under `/opt/vakr`); validate in milestone M1 |
| ADR-026 | Release trust: `SHA256SUMS` signed with an SSH signing key held off GitHub, verified with `ssh-keygen -Y verify` | Proposed; validate in milestone M1 |
| ADR-027 | Configuration layering and upgrade merge (overrides-only operator files, packaged defaults, versioned config migrations) | Accepted 2026-10-19 |
| ADR-028 | Field data bundles: stdlib-only collector; CMS AuthEnvelopedData with AES-256-GCM and RSA-OAEP via `openssl cms`; transfer over HTTPS or scp. The Python `cryptography` module was evaluated: its PKCS#7 API (50.0.2) supports only AES-CBC EnvelopedData, so it cannot produce or read GCM CMS. vakr uses it for certificate inspection (EGRESS-003) instead. | Accepted 2026-10-20 (owner: openssl cms / cryptography instead of age) |
| ADR-029 | Single `VERSION` file as the only version source | Accepted 2026-10-19 |
| ADR-030 | Portable scaffolding tools and their reuse boundary (section 29) | Accepted 2026-10-19 |
| ADR-031 | Compatibility policy: breaking changes accepted until post-MVP enterprise readiness; config and data migrations remain mandatory | Accepted 2026-10-19 |
| ADR-032 | Outbound HTTPS through enterprise proxies and TLS-inspection CAs; verification never disabled (section 28.3.1). Non-compliant CAs are refused by default; the opt-in `network.tls_strict_x509 = false` relaxes only the strict profile (EGRESS-007). | Accepted 2026-10-20; strict-profile policy accepted by the owner 2026-10-20 |
| ADR-033 | Interface classification from description keywords, with vakr-side tags for the rest (META-012, META-013) | Accepted 2026-10-20 |
| ADR-034 | SNMP library (PySNMP v1arch asyncio), adapter guards, and simulators ([ADR-034](docs/adr/ADR-034-snmp-library-and-simulator.md)) | Proposed; implemented in milestone M3, awaiting owner review |
| ADR-035 | Web presentation layer: static SvelteKit app, uPlot default charts, lazy ECharts for specialty charts, TanStack for server data and tables ([ADR-035](docs/adr/ADR-035-web-presentation-stack.md)) | Accepted 2026-10-21 (owner) |
| ADR-036 | Dependency currency: the newest release of everything with no minimum age; a recorded exception only after a failed vakr test, revisited at the dependency's next release; the release gate runs when the release starts ([ADR-036](docs/adr/ADR-036-dependency-currency.md)) | Accepted 2026-10-27 (owner's direction); details for owner review |
| ADR-037 | Inventory from hirdir: hirdir's HID as the key of a site, a device, an operator and a circuit; shared fields under hirdir's names; regions as records, with devices rolled up to sites and locations left in hirdir; a circuit's IDs and rates as hirdir and sunstone hold them; inventory pulled from hirdir and what vakr sees reported back; who decides what, alone and with hirdir; an integration reader ([ADR-037](docs/adr/ADR-037-inventory-from-hirdir.md)) | Proposed 2026-11-26 (the owner's direction; details for review); revised 2026-12-12 and 2026-12-13; agreed tentatively 2026-12-13; built in two parts: the first is done (Appendix E.41), and Appendix E.43 holds the rules of the second |
| ADR-038 | Observed hardware (ENTITY-MIB serial numbers and models), a copy of hirdir's catalog, a device's form (stack, cluster), and object sets matched by model and form ([ADR-038](docs/adr/ADR-038-observed-hardware-and-object-sets.md)) | Accepted 2026-12-17 (the Architect). Phase 1a, vakr alone, is built (Appendix E.46); phase 1b, the catalog and the model recognized, is built in part (Appendix E.47) |
| ADR-039 | One master time zone for the whole application, as in hirdir and sunstone: `time.timezone`, `America/New_York` by default; every shown time and every file name in it, named; storage, the API, and machine output in UTC ([ADR-039](docs/adr/ADR-039-master-time-zone.md)) | Accepted 2026-12-10 (the Architect's decision) |
| ADR-040 | Device state as a running status: vakr's own state open on every device, the source's state a second layer, state in two parts (what is polled, a Maintenance mark), and the roles viewer, operator and admin ([ADR-040](docs/adr/ADR-040-device-state-runtime.md)) | Accepted 2026-12-17 (the Architect's decision) |
| ADR-041 | Custom pages from the sections of the standard pages: a dashboard record with widget schema 4, pages for a set of devices or for any device, selections worked out by the server, and operators as their makers ([ADR-041](docs/adr/ADR-041-custom-pages.md)) | Accepted 2026-12-24 (the numbers of E.61 are proposed, from a measurement) |

## Appendix D. Recommended first implementation milestone

> **Revision 1.1:** For the MVP, this milestone's content is distributed across milestones M1 and M2 in section 27.8. M1 additionally ships an installable, self-updating `.deb` before any monitoring feature exists. The list below remains the foundation checklist.

The first milestone shall produce a repository that:

- installs with `uv` on Ubuntu;
- passes format, lint, type, docstring, LOC, unit, security, and docs gates;
- loads and validates the reference TOML;
- resolves a protected example credential without exposing it;
- creates/migrates a Lite SQLite database through repository ports;
- imports a small simulated inventory;
- starts a minimal authenticated API/web health page and `vakr doctor`;
- includes the requirements traceability skeleton and first teaching tutorial.

It shall not claim network-monitoring completion until the later collection phases pass their tests.

## Appendix E. Default values and decision tables

These are the initial defaults for behavior the requirements call "configurable". Tests are written against them. Changing a default is a normal reviewed change: update this appendix, the packaged defaults (CFGM-001), and the affected tests together.

### E.1 ICMP reachability state (five probes)

| Replies received | Default state | SNMP under `icmp_gated` |
|---|---|---|
| 5 | `REACHABLE` | Eligible |
| 4 | `REACHABLE`, quality flag `PARTIAL_LOSS` | Eligible |
| 3 or 2 | `IMPAIRED` | Eligible |
| 1 | `IMPAIRED`, quality flag `SINGLE_REPLY` | Skipped |
| 0 | `UNREACHABLE`; `UNKNOWN` if the poll was not attempted or the collector was unhealthy | Skipped |

Keys: `icmp.impaired_loss_percent = 40` (loss at or above this is `IMPAIRED`), and `icmp.impaired_rtt_ms`, which is unset by default. When set, a median RTT above it makes the state `IMPAIRED`.

Rationale: Cisco IOS XE Control Plane Policing commonly rate-limits ICMP to the route processor, so losing one probe in five is routine and should not turn a device amber. `UNREACHABLE` is reserved for zero replies, because a single reply proves the device is reachable.

### E.2 Device status (first matching row wins)

| # | Condition | Bucket and color | Label |
|---|---|---|---|
| 1 | Admin state `DISABLED` or `RETIRED` | Offline, gray | Disabled / Retired |
| 2 | Admin state `MAINTENANCE` | Offline, gray | Maintenance (collection continues) |
| 3 | No fresh observation (E.3), last poll `NOT_ATTEMPTED`, or collector `DEGRADED`, `OVERLOADED`, or `UNAVAILABLE` | Attention, amber | Unknown — reason |
| 4 | ICMP `UNREACHABLE` and SNMP not `RESPONDING` | Attention, red | Down |
| 5 | ICMP `UNREACHABLE` and SNMP `RESPONDING` (`snmp_fallback`) | Attention, amber | ICMP lost, SNMP OK |
| 6 | ICMP `IMPAIRED` | Attention, amber | Packet loss / High latency |
| 7 | ICMP `REACHABLE` and SNMP `TIMEOUT` or `ERROR` | Attention, amber | SNMP failing |
| 8 | SNMP `PARTIAL`, incomplete discovery, or pending identity review | Attention, amber | Partial data |
| 9 | Uptime `RESET_DETECTED` within `status.recent_restart_window = "60m"` | Attention, amber | Restarted |
| 10 | Otherwise | Active, green | OK |

Rows referring to ICMP are skipped for `snmp_only` devices, and rows referring to SNMP are skipped for `icmp_only` devices.

**Composite status across positions (MPOS-007):**

- Red "Down" only when every collector with a fresh observation evaluates to row 4.
- Amber "Reachable from <position> only" when at least one collector evaluates to row 4 and another evaluates to a reachable state.
- Otherwise, the most severe per-collector result.

### E.3 Freshness

An observation is stale when its age exceeds `max(2.5 × effective_interval, effective_interval + 30 s)`, which is 150 s at the 60 s default. A single late or missed poll does not make data stale; two do.

The multiplier and the margin are settings: `freshness.stale_multiplier = 2.5` and `freshness.min_margin = "30s"` (replaced in part by E.51 #15).

### E.4 Counter baselines and plausibility

- Maximum baseline gap: `5 × effective_interval` for 64-bit (HC) counters. For 32-bit counters it is the smaller of that and half the wrap time at line rate (E.17 #8). A longer gap invalidates the baseline (RATE-003).
- Plausibility: a derived rate above `1.10 ×` what the port can carry (the capacity override, else the reported speed) is kept and flagged `RATE_EXCEEDS_CAPACITY` (RATE-009).
- Packet totals: the sum of the unicast, multicast, and broadcast counters is taken modulo 2^64 for HC counters and 2^32 for 32-bit ones. A total that went down is a wrap at that width when the wrapped change is possible at the line rate, as for a 32-bit counter (E.44 decision 20).
- Per-device SNMP request sizing: start at 30 varbinds per PDU and halve after a `tooBig` or a timeout that suggests size trouble, down to 5 (SNMP-017).

### E.5 Uptime continuity

With `prev` and `curr` in TimeTicks (hundredths of a second) and `elapsed` the wall-clock seconds between the two successful observations:

- `expected = (prev + 100 × elapsed) mod 2^32`
- `tolerance = max(10 s, 1% of elapsed)`, expressed in ticks
- If `|curr − expected| ≤ tolerance`, the result is `CONTINUOUS`. This also covers a legitimate wrap, every ~497 days.
- Otherwise, if `curr < expected − tolerance`, the result is `RESET_DETECTED`, with the evidence recorded.
- Otherwise the result is `UNKNOWN` with quality flag `UPTIME_AHEAD`, which points to a device or collector clock problem.

### E.6 Interface lifecycle triggers

| State | Entered when |
|---|---|
| `ACTIVE` | Present in the latest discovery, and admin up and oper up at the last Stage 1 poll |
| `INACTIVE` | Present but not up/up (admin down, or oper `down`, `lowerLayerDown`, `notPresent`, or `dormant`), or missing from the latest discovery (reason `NOT_DISCOVERED`). Stage 1 status checks continue per policy. |
| `STALE` | `INACTIVE` continuously for `lifecycle.stale_after = "10d"`. Status checks drop to the discovery cadence (LIFE-004). |
| `RETIRED` | Admin action only in the MVP. Automatic retirement is off. |

An interface returns to `ACTIVE` on the first up/up Stage 1 result, or when rediscovery reconciles it to an existing identity.

Rules adopted when lifecycle began to follow each Stage 1 poll (M6, owner approval 2026-10-27). Until then only discovery wrote lifecycle, so a link that went down stayed `ACTIVE` until the next rediscovery (up to 24 h).

| Rule | Value |
|---|---|
| Evidence | Each Stage 1 status change the collector records (E.35 status records), applied with the discovery rules (`vakr.logic.lifecycle`, source `stage1`) by `vakr.inventory.stage1_lifecycle` |
| Batching | The collector keeps the newest change per interface (bounded by the interfaces planned) and hands at most 500 to the inventory every 5 s, in a worker thread; a failed batch is kept and retried |
| Writes | Only interfaces whose state changes, in one transaction per batch; `RETIRED` never changes here |
| Identity | By persistent UUID only; `ifIndex` plays no part (invariant 6) |
| Order | Evidence is not compared with the record's `updated_at`, which annotation and tag edits also move (an edit between Stage 1 and the flush lost the change for good; M6 review). The collector hands over only its newest reading per interface, in order. If discovery decided in the seconds before a batch arrived and saw another status, the next Stage 1 differs from the batch and corrects it within one poll. An interface discovery found missing (no current `ifIndex`) keeps that decision; Stage 1 evidence never revives it |
| Peers | A peer never writes lifecycle (ADR-024): its inventory wrapper (`PeerInventory`) offers an allow-list of reads, the reload's policy swap, and the plan-only `record_discovery`, so `record_stage1_status` does not exist there. The peer still records its own status observations (telemetry) and takes lifecycle from the primary, `inactive_since` included: the column is part of the replicated `interface` rows and of the snapshot digest |
| Stale clock | The interface stores `inactive_since`, the start of its unbroken `INACTIVE`/`STALE` period (metadata schema 7, LIFE-003; fix approved 2026-10-27). Only lifecycle writes (`InterfaceRepository.set_lifecycle`) change it, with the value `vakr.logic.lifecycle`'s record holds: the evidence time on the move into `INACTIVE` (Stage 1 read time, discovery time, or the administrator's decision when a review takes an `ifIndex` away), kept through `INACTIVE` to `STALE` and while the interface stays inactive (a new cause such as admin down does not restart it), cleared on the move back to `ACTIVE`. Annotation, tag, comment, ownership, and discovery-refresh writes move `updated_at` but never `inactive_since`, so they never restart the ten days. The domain refuses an `INACTIVE` or `STALE` interface without it and an `ACTIVE` or `RETIRED` one with it |
| Retire and restore | Decision (2026-10-27): `RETIRED` has no stale clock, so retiring clears `inactive_since`. Restoring starts a new inactive period at the restore time, as `vakr.logic.lifecycle.restore` does, so a restored interface that stays down goes `STALE` ten days after the restore, not ten days after it first went down. The MVP has no interface retire command yet; the port and domain already hold to this |
| Upgrade | Migration `0007_interface_inactive_since` fills `inactive_since` from `updated_at` for interfaces already `INACTIVE` or `STALE`, the best evidence schema 6 kept (it had used `updated_at` as the clock start), and leaves every other row `NULL`. An edit made before the upgrade can leave such an interface's clock running late once; it never restarts again. `version` is not bumped, so the upgrade does not make collectors re-plan |
| Shown state | The interface table says "not up/up" only when the interface is `inactive` and its newest Stage 1 status record from the shown collector, newer than its newest sample, says so; the text is that record's status (such as "not up/up (up/down)"). `stale`, `retired`, and rows without evidence keep their own wording (invariant 1). E.56 adds one word for the state of every row, with its own reading of the record |

Reading of this table (decision for the owner): "present in the latest discovery" is satisfied by Stage 1 evidence, because Stage 1 reads only interfaces in the device's plan, which discovery built. `NOT_DISCOVERED` and `STALE` stay discovery and timer decisions; a `STALE` interface, checked only at the discovery cadence (LIFE-004), returns to `ACTIVE` on its next up/up check. Each lifecycle change moves the inventory change counter, so the collector re-plans within 5 s; at MVP scale that is cheap, and status changes are rare.

### E.7 ICMP summary rounding

Summary values (min, average, median, max, jitter) are computed in floating point from integer-microsecond samples and stored as integer microseconds, rounded half to even. Loss percent is stored to one decimal place, also rounded half to even.

### E.8 Spool durability

- Group commit: `fsync` every `spool.fsync_interval = "1s"` or every 1,000 records, whichever comes first.
- An observation counts as durably handed off only after the `fsync` that covers it.
- Segments rotate at 64 MiB.
- Replay acknowledges whole batches by batch UUID.
- An abrupt power loss can therefore lose at most about one second of completed observations. Recovery detects the lost range and records a telemetry-loss incident (STORE-007).

### E.9 Collection timing

| Setting | Default |
|---|---|
| ICMP probes / spacing / per-probe timeout | 5 / 200 ms / 1 s (cycle completes within about 2 s) |
| SNMP timeout / retries | 2 s / 1 (SNMP-011) |
| Per-device outstanding SNMP PDUs | 1 (SNMP-012) |
| Discovery walk GETBULK max-repetitions | 25 |
| Rediscovery interval | 24 h (DISC-002) |
| Capability re-probe interval | 7 d (DISC-009) |

### E.10 Rollups and retention

- Bucket width: 15 minutes, aligned to UTC.
- A bucket is complete once its end is more than 10 minutes in the past.
- Native rows expire only after a complete rollup covers them (ROLL-T04).
- Compact native partitions are dropped one UTC day at a time, after day 30.
- Compact rollup partitions are dropped one UTC month at a time, once the month's last bucket is more than 400 days old. Up to about 430 days are therefore kept (RET-002).
- `telemetry.native_retention_days` and `telemetry.rollup_retention_days` are at most 3653 days: ten years with three leap days (the owner's decision, 2026-12-15). Without a limit, a number from about 740,000 made every retention pass fail, so nothing expired, and one from 1,000,000,000 stopped the start. No migration lowers a larger number: the update names it and waits for a person, and collection goes on with the previous release (E.14 decision 8).

Rules adopted with the M4 rollup job (`vakr.app.collector.rollup_job`, RET-004 to RET-009). The operator guide is [docs/operations/rollups.md](docs/operations/rollups.md).

| Setting or rule | Default |
|---|---|
| When it runs | Hourly, in the collector's retention pass, before retention (E.27) |
| Completeness | The bucket ends more than 10 minutes in the past **and** more than 10 minutes before the append time of the oldest observation still waiting in the spool. Until the ingester's first write after a start, records left in the spool hold every bucket back |
| Resume point | The rollup frontier (`coverage_end`), or the oldest native observation when no rollup exists. Stretches with no native data are skipped |
| Per-pass bounds | At most 672 buckets (7 days); no new bucket after 120 s; at most 500 subjects per read. Constants, not options |
| Late results (E.60 #24) | A result that is stored more than 10 minutes after its time marks its bucket. Once the frontier has caught up, a pass rolls marked buckets up again, the oldest first, within the same bounds |
| Atomicity | One write transaction per bucket, for every subject. The frontier is therefore always a bucket every subject has finished, and a re-run bucket replaces itself (RET-009) |
| Expected count | The device schedule's slots in the bucket. The schedule is the latest poll record scheduled from 1 h before the bucket's start to its end: its scheduled time gives the phase and its effective interval the period. With no such record: `ceil(900 s / polling.default_interval)`, 15 at 60 s. If the interval changes inside a bucket, the latest interval counts for the whole bucket |
| Sample count | Observations in the bucket, one per instant (the larger UUID wins, DB-004) |
| Interface metrics | All eight (in and out bit, packet, error, and drop rates; the drops since E.57): minimum, mean (`math.fsum`), nearest-rank p95 (`vakr.logic.stats.p95`, E.17 #13), maximum |
| ICMP loss | Central value `100 × Σlost / Σsent`, never an average of percentages (RET-008); per-cycle minimum, p95, and maximum; each to one decimal place, half to even (E.7). Cycles flagged `NOT_ATTEMPTED` or `COLLECTOR_DEGRADED` count as samples but give no loss value (invariant 2) |
| ICMP RTT | Minimum, median (the central value, half to even), p95, and maximum over every reply in the bucket |
| ICMP jitter | Minimum, mean (half to even), p95, and maximum of the per-cycle jitter |
| Quality | Union of the members' flags. ICMP buckets add `BASELINE_UPTIME_RESET` when an SNMP observation in the bucket detected an agent restart (RET-006) |
| Incomplete buckets (RET-009) | Subject buckets with fewer samples than expected keep their counts and are counted in each pass's `telemetry.rollups` log line |
| Health `rollups` | WARNING when the frontier is more than 3 h behind the end of the newest complete bucket that holds native data. CRITICAL when native data older than `telemetry.native_retention_days` still waits for a rollup |

ADR-021 amendment 6 records what the existing rollup rows cannot hold without a schema change: probe totals, SNMP counts, and restart counts and times. The ranking projector (E.28 decision 1) uses the same completeness rule for the quarter-hours it projects.

### E.11 Scheduler hashing

Phase and order hashes use the first 8 bytes of SHA-256 over UTF-8 input (`collector_name` or `collector_name + "/" + device_uuid`), read as a big-endian integer, so Python and Go produce identical schedules. Python's built-in `hash()` shall not be used, because it is salted per process.

### E.12 Authentication and sessions

| Setting | Default |
|---|---|
| Password hashing | Argon2id using `argon2-cffi` `PasswordHasher` defaults (RFC 9106 low-memory profile). Parameters are stored in each hash, and a hash is rehashed on the next login after parameters change (SEC-009). |
| Session idle / absolute expiry | 30 minutes / 12 hours |
| Kiosk sessions | Separate viewer-role kiosk tokens (operator-role before ADR-040); idle expiry disabled; absolute expiry 30 days |
| Kiosk tokens (M4) | Created with `vakr kiosk create LABEL [--lifetime DURATION]` or `POST /api/v1/kiosk-tokens` (admin), shown once, revoked with `vakr kiosk revoke ID\|LABEL` or `DELETE`. Labels: 1 to 64 ASCII letters, digits, space, `.`, `_`, `-`, starting with a letter or digit, not ending with a space, unique. Lifetime per token: 1 to 365 days (the range of `auth.kiosk_token_lifetime`, the default). Audited as `kiosk.create`, `kiosk.revoke`, and `kiosk.setup` (a display exchanged its token; actor `kiosk:<label>`, with the client address). A display holds the token in an `HttpOnly` kiosk cookie (E.30 #17). |
| Login throttling | Progressive delay starting at the 5th consecutive failure per account and source address, capped at 30 s |
| Local TUI/CLI authorization | Unix socket `/run/vakr/api.sock` with `SO_PEERCRED`: root and members of `vakr-admin` get admin; members of `vakr` get operator and members of `vakr-view` get viewer (SEC-006, E.45 #6); everyone else is refused. `vakr-view` grants no file access, unlike the service group `vakr` (E.30 #16). |
| Throttle schedule (M4) | Delay after the *n*th consecutive failure (*n* ≥ `auth.login_throttle_after`, 5): 2^(*n*−5) s, so 1, 2, 4, 8, 16 s, then capped at `auth.login_throttle_max_delay` (30 s). The failed attempt's answer is delayed that long, and an attempt arriving before the wait is over is refused without checking the password and without an audit record. A run with no failure for `auth.login_failure_reset` (15 min) restarts at zero; a success clears it. Unknown usernames are throttled and answered exactly like real ones (AUTH-004). |
| Throttle state (M4) | Per (keyed HMAC-SHA-256 digest of the attempted username, client address), in `metadata.db`. At most 10,000 runs are kept; the quietest are evicted first. |
| Password policy (M4) | At least `auth.password_min_length` (15) characters (NIST SP 800-63B, single-factor), at most 256, after NFKC normalisation. No composition rules. Refused: the username, a single repeated character, control characters. |
| Password hashing bound (M4) | At most 4 Argon2 computations at once (64 MiB each); a caller waits at most 10 s for a slot, then fails as busy. |
| Usernames (M4) | 1–64 characters from `a-z 0-9 . _ @ -`, starting with a letter or digit; stored trimmed and lower case, so comparison is case-insensitive. Accounts are disabled, never deleted. The last enabled admin cannot be disabled or demoted. |
| Session tokens (M4) | 256 random bits, URL-safe base64, prefixed `vks_` (session) or `vkk_` (kiosk); only the SHA-256 digest is stored. Last use is written at most once per 60 s, so idle expiry can come up to 60 s early, never late. At most 20 sessions per account (the oldest ends first) and 100 kiosk tokens. Expired rows are purged at most 500 per table per pass. |
| Session rotation (M4) | Every login starts a new session and ends the one the client presented. A password change, role change, or disable ends every session of that account. Rotation of a live session keeps its absolute expiry. |
| CSRF tokens (M4) | `base64url(HMAC-SHA-256(csrf key, "vakr-csrf-v1" ‖ session UUID))`, compared in constant time. The CSRF and throttle keys are derived from the 256-bit installation key in `/var/lib/vakr/auth.key` (mode 0600, owner `vakr`), created on first use and refused if anyone else can read it. Losing it only invalidates open forms and failure counts. |

### E.13 Replication (two positions)

| Setting | Default |
|---|---|
| Observation pull interval / batch | 30 s / at most 10,000 observations |
| Metadata pull interval | 60 s |
| Replication lag warning / critical | 5 minutes / 30 minutes |
| Backfill pacing | Uses no more than 50% of ingestion capacity while local ingestion has a backlog |
| Replication token (`vkr_`) | 256 bits, SHA-256 digest stored; lifetime 1 to 730 days, 365 by default; at most 10 per node; scopes `metadata_read` and `replication_read` only, on `/api/v1/replication/*` only |
| Token file on the pulling node | `/etc/vakr/secrets/replication.token`: one line, strict mode (owner root or `vakr`, group read at most, no symlink); re-read at every pull |
| Partner client | HTTPS only, egress trust and proxy settings, 20 s timeout, answers up to 8 MiB, no redirects |
| Metadata page / pull / set | 1 to 1,000 rows per page (500 by default); at most 1,000 page requests per pull; at most 500,000 replicated rows in all |
| Metadata pull record | `/var/lib/vakr/replication/metadata-pull.json` (mode 0640): newest attempt and success, error, counts by result; the `replication` check warns 5 min and is critical 30 min after the newest success |
| Observation cursor | `repl_log.seq` (telemetry schema 3): an `AUTOINCREMENT` ingestion sequence of this node's own observations, never reused; one log row (about 40 bytes) per local observation, purged with native retention, at most 1,000,000 rows per retention pass |
| Observation page / pass | 1 to 10,000 observations per page (2,000 by default) and at most 6 MiB of envelopes, the interface status records attached to them included (E.35); at most 50,000 observations per 30 s pass |
| Backfill pacing (detail) | While the local spool holds more than 10,000 unacknowledged records, a pass stores at most half of what local ingestion stored since the previous pass, and nothing while it stored nothing |
| Partner URL | A peer pulls observations from `node.primary_url`; a primary from `node.peer_url` (`https://` only; empty replicates nothing) |
| Observation pull record | `/var/lib/vakr/replication/observation-pull.json`: newest attempt and success, error, and per partner collector the cursor, its newest seq, the backlog, the newest observation's time, gaps, and counts. The `replication` check warns when the newest partner observation is 5 min old, on gaps, or on a failing pull, and is critical at 30 min |

Decisions taken with M5 part A (ADR-024, [two positions](docs/operations/two-positions.md)):

1. **A single node is a primary.** `node.role` defaults to `primary`; with no peer it behaves as before. A peer needs an `https://` `node.primary_url` and a `node.position`; a primary must not set the URL.
2. **Rows, not edits.** The peer copies the primary's replicated tables row for row, UUIDs, versions, and ownership kept, and applies a pull in one transaction only if it hashes to the digest the primary's state advertised (`vakr.adapters.sqlite.metadata.replica`).
3. **What replicates.** 27.5 item 2 names inventory, policies, annotations, and users. Dashboards and identity reviews replicate too, so both positions show the same dashboards and history; sessions, kiosk and replication tokens, login failures, audit, and operations stay node-local, and so do lifecycle transitions (E.51 #16). **Interpretation recorded:** 27.5 item 4's "metadata-read endpoints" are the replication metadata endpoints (`/api/v1/replication/metadata*`), not the operator reads; a `vkr_` token reaches nothing else.
4. **Identity belongs to the primary.** A peer's discovery writes no metadata; it polls with the replicated interfaces, and manual rediscovery is refused there.
5. **The peer refuses metadata writes** (409 `peer_read_only` in the API for every state change but sign-in and kiosk tokens; the CLI's write commands), naming the primary (MPOS-003).
6. **Same release on both nodes.** A peer refuses metadata from another schema version, and a partner that reports itself as a peer.

Decisions taken with M5 part B, observation replication (2026-10-22; ADR-024 decisions 15 to 22):

7. **Cursor: an ingestion sequence, not the spool's.** 27.5 item 3 names the per-collector spool sequence, but stored observations do not keep it, and a recreated spool starts its sequence again. **Contradiction recorded; choice:** `repl_log` in telemetry schema 3 (compat `additive`, E.14) gives every locally ingested observation a durable `seq` in spool order, logged in the transaction that first inserts it.
8. **Serve only one's own collector; pull the other's.** Each node serves its own collector's log, `GET /api/v1/replication/observations` (`replication_read`), and its collector pulls the other node's every 30 s, storing each verified page with its cursor in one transaction. Replicated rows are ordinary rows of the partner's collector, never logged or served onward.
9. **Gaps and restarts are reported.** What the partner no longer holds is counted as a gap (MPOS-005). A partner log shorter than the cursor is read again from its start.
10. **Visibility.** The `replication` check, five metrics (E.33), `HealthView.replication` (the health line of `vakr status`, the TUI header, and the web UI health panel), and `vakr replication status` show lag, backlog, last exchange, and gaps. A replication failure never changes a device's state (MPOS-006).
11. **A month-long partition** takes at least 14 hours to backfill at this pace; a 30-minute one at the MVP workload, about 57,000 observations a direction, one or two passes.

### E.14 Updates

| Setting | Default |
|---|---|
| Update timer | Disabled; when enabled, runs daily with `RandomizedDelaySec=4h` |
| Channel | `prerelease` until MVP acceptance, then `stable` |
| Cached previous packages for rollback | 2 |
| Pre-update backup | configuration plus `metadata.db`; 5 kept, in `/var/lib/vakr-update/backups` (root only, decision 6). `telemetry.db` is not copied: it reaches about 40 GB per node (27.3), and five copies would not fit the volume. |
| Services after an update or a rollback | A new run of each service that ran before must be active for 5 s in a row, asked every second (systemd has 10 s for an answer). One that is down once `update.health_settle_seconds` (30 s) is over is a failure; one whose start is still under way may take 180 s in all (decision 7) |
| Problems in the package's message | All of them up to 10 lines, else the first 8, the line with the count, and the command that shows the rest. A key is cut at 120 characters, a problem at 1,000 (decision 8) |

Because rollback cannot restore `telemetry.db`, a release that migrates the telemetry schema must leave it readable by the previous release (additive changes only, with read-compatible versioning) or carry the `manual-update-required` marker. Telemetry schema 2 (the ranking projection, E.28 decision 1) takes the marker.

Read-compatible telemetry versioning (decisions of 2026-10-22):

1. **Compat header.** Every telemetry migration from 0003 on declares `-- compat: additive` or `-- compat: breaking`; a missing or unknown value fails the build (`SchemaFamily.compat_from`). 0001 and 0002 count as breaking. Metadata has no compat header: self-update backs it up and restores it on rollback, so it keeps refusing any newer schema (MIG-004).
2. **What additive means.** An older release can keep reading and writing the file. Allowed: `CREATE TABLE`, `CREATE VIEW`, `CREATE INDEX` (a `UNIQUE` index only on a table the same migration creates), `ALTER TABLE ... ADD COLUMN` (`NOT NULL` only with a `DEFAULT`), and triggers or rows only on tables the same migration creates. Everything else is breaking: `DROP`, `RENAME`, `UPDATE`, `DELETE`, `PRAGMA`, and rows, triggers, or uniqueness on existing tables. `vakr.adapters.sqlite.migrations.compat.additive_problems` checks this statically, and a unit test runs it on every shipped migration that declares `additive`. Additive migrations are never destructive.
3. **Partition templates are breaking.** A new template version, an `INSERT INTO partition_template`, is breaking, because `partitions.ensure` reads a family's template without choosing a version, so an older release would build partitions from DDL it does not know. This is stricter than the database guide's description of column changes as template updates: such a change ships with the marker. Teaching older code to pick its own template version, so templates can grow additively, is a recorded gap.
4. **Reader floor.** Each migration that declared `compat` gets a row in `schema_compat`, written in the transaction that marks it applied; the journal's own shape does not change. The floor is the newest applied migration that is not additive (no row counts as breaking). A release that runs schema N accepts a file at schema M > N when the floor is at most N, every migration in it finished, and its own history matches. It then reports `CURRENT` ("schema M (readable by schema F and later)"): services start and ingest, `vakr db status` exits 0, and `vakr db migrate` does nothing and says so. It never runs a migration down and never touches tables it does not know. Any other newer schema is still refused (MIG-004, exit 2), naming the breaking migration. **Contradiction recorded:** MIG-004 says an older binary refuses an unsupported future schema; a read-compatible one is now supported, so MIG-004 keeps applying to breaking ones only.
5. **When an additive migration may skip the marker.** Releases before this one have no floor logic and refuse every newer telemetry schema. So the release that ships an additive migration still needs `manual-update-required` until every release self-update may still upgrade from has the floor logic. The tripwire test reads the first published release with the floor logic from the changelog (its entry starts "Read-compatible telemetry versioning"). It compares it with `OLDEST_UPGRADE_SOURCE`, the oldest release self-update must still upgrade from. Raising that constant is an owner decision. It was 0.1.0, every published release, until 2026-10-27, when the owner confirmed that no earlier release is in operation and it was raised to the release published that day. Every supported upgrade source now has the floor logic (0.4.0), so an additive telemetry migration ships without the marker; a breaking one always needs it. The next version number is not chosen yet, so it is read from the changelog rather than written into the test.
6. **Self-update keeps its own files where only root may write (UPD-005, 2026-10-22).** Rollback runs as root and restores the newest pre-update archive into the configuration directory and `metadata.db`. Those archives and `update-state.json` lived in `/var/lib/vakr`, which the `vakr` service account owns, so a compromised service could have planted an archive, newer by name or date, for root to restore. They now live in `/var/lib/vakr-update` (0755 root:root: health checks run by other accounts read the state) and its `backups/` (0700 root:root), created by tmpfiles; so does the update lock, opened with `O_NOFOLLOW`, which in `/run/vakr` let the service swap in a link or hold the lock to stop updates. The updater refuses either directory if root does not own it or others may write it. Rollback restores only a regular archive root owns, with one link, that others may not write (`vakr.lifecycle.update.private`). An older release's root-owned archives and record are moved in at the first self-update of the new release, under the update lock, and never at package installation, because during that installation the older release's updater is still running and may need its archive to roll back. `vakr db` backups stay in `/var/lib/vakr/backups`, which the service writes. Purge removes `/var/lib/vakr-update`, since its archives copy the configuration and its secrets.
7. **A service that ran before an update must run after it, or the update is undone (UPD-006, SVC-009, 2026-12-12).** The test of the update from the last published release found both services in `failed (start-limit-hit)` while self-update said "health check: ok" and "updated". systemd allows five starts in ten minutes. An update makes one, a refused update or a rollback two more, so two refused updates in a row were enough. The health check did not see it. Its first sign would be a warning after about 30 minutes, for the lag of the staging move (E.21): a node may run without the API, so a missing socket is no fault, and the `spool` check reports a silent collector only when it did not stop cleanly. Two changes:
   - **The counters are cleared before each restart** (`systemctl reset-failed`): by `postinst`, and by the updater before each install, because an older release's `postinst` does not do it, and before the restart that ends a rollback. Clearing also ends the state `failed`, and with it the CRITICAL of `vakr check health`. So both services are cleared only directly before a restart; before an install, only those that are up.
   - **The updater asks systemd** which units are active before the install, and waits for the same ones after the hooks, as the table says. Five seconds in a row catch a service that starts and dies, because systemd waits 10 s before the next try. Each must be a new run (systemd's `InvocationID`): a process that nobody restarted is still the previous release. So `postinst` restarts a service that runs without `vakr.target` too. A rollback is checked too, and ends as `failed` when a service stays down. A service that was stopped or failing before holds no update back. The cause does not matter: a host setting, which `check health` forgives in an update, counts here, because the service ran on that host before. An older release's updater does none of this, and it runs the first update to a release that does. But it runs the new release's `vakr check health`, which is CRITICAL for a `failed` service (E.27 decision 19). So it takes back an update after which a service has failed. It does not see a service that starts and dies again and again, and it cannot tell one that had failed before. This release's updater tells the check that it watches the services itself (`VAKR_HEALTH_SERVICES_WATCHED`); a failed one is then a warning in its gate, so a service that had failed before holds no update back.
8. **Nothing restarts the services, or migrates their databases, before the check that they make at their own start has passed (CFGM-003, CFGM-T15, UPD-T07, 2026-12-12).** A running service read its files at its start. It does not notice a mistake that somebody saves later, nor a new release that refuses an old value. The first restart then stops collection, and no rollback brings it back, because the previous release reads the same files. `vakr config validate` is that check: the options, the rules between them, the inventory, the credentials file, and the collection rules, read as the `vakr` user. It exits with 78 when a service would. An inventory under `/home`, `/root`, or `/run/user`, links included, is refused while systemd says `ProtectHome=yes` for the service, because both services exit with 78 there. What the files alone can't decide is a note, never a refusal: the same file without that answer, one under `/tmp` or `/var/tmp`, with which the services start, and the API's address, port, and socket folder (replaced by E.49 #25: checked while systemd says that `vakr-api` runs or is enabled). A drop-in or the host may make it right. The check never blocks an update for a service that does not run: in the four places below it asks only what a running service needs, and nothing when none runs. A service that is enabled but down counts only when a person runs the command. Five places make it first:
   - **The package's script,** before it writes a file, migrates, or restarts. After a refusal it does none of these. Its message says what is wrong, that a restart would stop collection, and the one command that finishes the installation, `dpkg-reconfigure vakr`. `apt` still succeeds, unless a migration failed (E.20): a failed script leaves the package half-configured, which blocks every other `apt` run on the host. What stays is the previous release's processes, on their own schema, over files that are already replaced. They hold nearly all their code in memory: in the test, the last published release's collector went on polling and storing. They cannot start again.
   - **Self-update,** with the installed release, before the download. For a service that is down, the update may be the cure.
   - **A rollback,** with the reinstalled release, after the restore and before its restart. Then it runs that release's `vakr db migrate`, because the restored database may be older, and restarts nothing if that fails.
   - **`vakr db migrate`,** because the previous release still needs the old schema. `--no-start-check` goes on anyway, so the check never blocks a recovery.
   - **`vakr node promote` and `demote`,** before they change anything, because they restart both services (E.39; 2026-12-14). The check is made as the `vakr` user, in a child process, as the audit write is. A refusal exits with 78 and changes nothing. `--no-start-check` goes on anyway, for an emergency or a check that is wrong. `--no-restart` makes no check, because nothing restarts; its message says to run `vakr config validate` before the restart.

   **An installation that is not finished leaves two marks,** which the package's script writes first and removes last. `/var/lib/vakr-update/unfinished` holds the command that finishes it. It keeps self-update from starting: if that update failed, its rollback would put the installed release on the database of the one before. And `vakr check health` is WARNING while it is there. An older release's updater does not see a refusal that only this check makes, and says "updated"; CRITICAL would make that updater roll back, and its restart would stop collection. A rollback removes the marks before its restart, so a service that was dead before cannot leave them behind. `/etc/needrestart/conf.d/vakr-unfinished.conf` holds needrestart back for vakr's units, because on most Ubuntu servers it restarts services after every `apt` run. Found by the Reviewer on such a host: both services stopped right after `apt`. A failed migration leaves the marks too, and its message gives `dpkg --configure vakr`, because `dpkg-reconfigure` refuses a half-configured package.

   An older release's updater makes no such check. If a mistake is saved while the services run, its update is refused, and the restart that ends its rollback stops them. The release notes say to run `vakr config validate` first.
9. **`vakr config edit FILE` saves only a file that the services take at their start (CONF-011, CFGM-T16, 2026-12-15).** Decision 8 finds a mistake before a restart that vakr makes. It can't stop a reboot. So the mistake is refused where it is made, as `visudo` does for `sudoers`. The files are `config.toml`, a drop-in, the inventory (also where `inventory.file` puts it), `policies.toml`, and `credentials.toml`.
   - **The new content is checked before it is written.** A bad file that is there for a moment could meet a restart.
   - **Which mistake blocks.** With mistakes in two files, neither could be corrected if each blocked the other. A wrong value is its file's own mistake, and blocks that file. A rule between options reads several files. Its problem blocks when the rule passed before the edit, or when the problem goes away without the edited file. So a conflict between two files can block either one, and can be solved in either one. Any other problem is another file's: it is named after the save. A place in a list, such as `keywords[3]`, is not compared, because another file's edit moves it.
   - **No mistake is saved in silence.** While another option file has a wrong value or can't be read as TOML, a rule between options judges a default in its place. What it finds is then not certain: it is named after the save and blocks nothing. The same holds for a device's address while the configuration has a mistake. A credential that the inventory or `inventory.source.default_credential` names can't be taken out or renamed, also when the inventory has another mistake. If nobody can read who uses it, that is said. An inventory is saved before the credentials that it names exist. A test tries every pair of 15 mistakes in two option files.
   - **At the end, the check of `vakr config validate` runs** as the `vakr` user, also when nothing was changed. It covers both services, also when nobody enabled them yet, because a person writes the files first. It names the mistakes in other files, and finds a file that the services can't read. The command exits with 0 only when both services would take the files, so `&& systemctl restart` is safe. It exits with 78 when one would not, or when the new content was refused, with 1 when the editor, the write, or this check fails, and with 2 for a file that is not vakr's.
   - **There is no "save anyway".** A person who must can use a plain editor.
   - **The copy is in a folder of its own in `/run`,** which only root can open and which is in memory. `/run/vakr` belongs to the service account, so it won't do. The folder goes away at the end, with what the editor left in it, also when the connection is lost (SIGHUP, SIGTERM) or somebody types Ctrl-\ (SIGQUIT). Only SIGKILL leaves it, until the next boot. The editor is `SUDO_EDITOR`, `VISUAL`, `EDITOR`, or Ubuntu's `editor`, in that order, started without a shell.
   - **Modes and backups.** A file keeps its mode and owner. A new one gets `root:vakr` 0640, as the package gives `config.toml`. The old file goes to `/var/lib/vakr/config-backups`, but never `credentials.toml`: no second copy of the secrets is made.
   - **Nothing is restarted.** The command names the next step. When an enabled service is down, that is `systemctl restart vakr.target`: a service that refused a file stays down (`RestartPreventExitStatus=78`), and no reload starts it. Otherwise it depends on what changed: a restart, or for options of the class `live` a reload of the collector and a restart of the API, which reads its options only at its start; a reload for `policies.toml`; `vakr inventory plan` and `apply`. The collector takes new credentials by itself.
   - **A file that somebody else saved meanwhile is not replaced.** The person's own changes are printed, without a password in an address, but not those of `credentials.toml`.
10. **`vakr check health` warns of a mistake that waits for the next start (OPS-001, OPS-T02, 2026-12-15).** Decision 9 refuses a mistake in vakr's own editor. A plain editor, a deployment tool, or a wrong file mode goes past it, and the services run on until a reboot. Before this check, the line said OK for a bad inventory, for bad collection rules, and for a file that only root can read. The new check is `next_start`.
    - **It is the check of `vakr config validate`,** with the same answer: for the services that run or are enabled. So the two never disagree.
    - **WARNING, never CRITICAL.** Collection still works. Self-update takes an update back after a CRITICAL, and the restart of an older updater would then stop collection (decision 8).
    - **The line gives the kind of mistake and the count, never text from a file (SEC-003).** It goes to a monitoring system. A community typed in place of a credential's name would go there too, and so would one typed as a key. `vakr config validate` names the file and the mistake, on the host.
    - **A mistake in an option or in `credentials.toml` is told twice,** by the `config` or `credentials` check, which stays CRITICAL, and by `next_start`. If it were silent there, it would need a rule for when to speak, and each gap in that rule would hide a mistake.
    - **When root asks, a child process makes the check as the `vakr` user,** because root can read a file that the services can't. The child has 10 s, so a file on a share that hangs leaves no process behind each minute.
    - **An account that can't read the files gets UNKNOWN,** with the name of the file. "Can't read" is no mistake in the file. The collector keeps no record for such an account: most of the other checks read vakr's files too, so the command needs root, or a member of the `vakr` group, for a full answer.
    - **The cost** is about 0.05 s with 100 devices and 1,600 interfaces, so it runs each time.
11. **A file that can't be looked up is never taken for a missing one (CONF-006, CONF-009, OPS-001, 2026-12-15).** In Python, `Path.glob`, `Path.is_file`, and `Path.exists` answer "nothing there" for a folder that the account can't open.
    - **The operator's files.** With a closed `conf.d`, both services started without its drop-ins, and `vakr config validate` said that all was well. A node could so lose its role or its retention without a word. Now this stops the start, as an unreadable `config.toml` always did. The same holds for a `config.toml`, a drop-in, or a `policies.toml` that links into a closed folder. What is surely no file stays skipped: a link that leads nowhere, such as an editor's lock, and a folder with such a name.
    - **The databases.** An account outside the `vakr` group got WARNING on a healthy node, with the advice to run `vakr db migrate`. The checks `metadata_db` and `telemetry_db` now give UNKNOWN for such an account, and so do `rollups` and `rankings`. For root, a database that can't be read stays CRITICAL.

### E.15 Interface description keywords (META-012)

| Keyword | Tag | Interest | WAN circuit |
|---|---|---|---|
| `ISP` | `isp` | primary | yes |
| `WAN` | `wan` | primary | yes |
| `UPLINK` | `uplink` | primary | no |

Operators add keywords in `[[interface_classification.keywords]]`. Setting `interface_classification.use_default_keywords = false` replaces the defaults instead of extending them. Keywords match whole tokens case-insensitively; `re:`-prefixed keywords follow POLICY-005. Admins also keep keywords in the database, on the Keywords page, and a keyword there may match by contains (E.48 #18, #19).

### E.16 Field kit (FIELD-002, FIELD-009)

| Setting | Default |
|---|---|
| Total time budget for one collection | 1800 s |
| Per-walk timeout / net-snmp timeout and retries | 60 s / `-t 2 -r 1` |
| Pause between devices | 1 s |
| Gap between the two `sysUpTime` samples | 5 s |
| Maximum devices per run / devices pinged by the `paths` profile | 500 / 5 |
| Maximum bundle size / maximum member size | 256 MiB / 32 MiB |
| Journal lines collected by the `vakr` profile | 5000 |
| Egress test timeout | 15 s |

### E.17 Interpretations adopted with the M2 measurement logic

Building `vakr.logic` exposed edge cases the text above doesn't settle. The decisions below were accepted by the architect on 2026-10-20 and are explained in operator language in `docs/architecture/quality-states.md`. Each has a test.

| # | Rule | Decision |
|---|---|---|
| 1 | E.7 rounding | ICMP summaries are computed with exact arithmetic and rounded once, half to even. This is deterministic even for near-ties where float64 differs. |
| 2 | E.1, one reply | A single reply is always `IMPAIRED`, whatever the loss threshold, because SNMP is skipped and a green device without SNMP data would mislead. |
| 3 | E.5 wrap edges | Continuity is judged on the 2^32 circle. An uptime no longer than the gap is a restart even if the expected value has wrapped. A wall clock that steps backwards gives `UNKNOWN` with `CLOCK_UNSYNCED`. |
| 4 | E.2 rows 4–5 | A `PARTIAL` SNMP reply counts as answered (SNMP-013), so it is never Down. |
| 5 | E.2 row 3 | Also covers "no reachability result at all": a device is never green without evidence (UI-015). |
| 6 | E.2 strategy skips | For `icmp_only` and `snmp_only`, the other protocol's *conditions* are dropped rather than whole rows, so an unreachable `icmp_only` device is still Down. Under `snmp_only`: TIMEOUT is Down, ERROR is "SNMP failing", SKIPPED or UNKNOWN is Unknown. |
| 7 | Composite (MPOS-007) | A position whose own status is Unknown is ignored for "most severe" whenever another position has evidence, so a collector outage cannot turn every device amber. If admin states disagree, row 1 wins. |
| 8 | E.4 wrap window | The 32-bit wrap check uses the *line rate* (the largest of the override, `ifHighSpeed`, and `ifSpeed`), not a circuit's smaller rate. Accepting a wrap requires a known line rate. For packet counters the bound is one octet per packet. For the counters of errors and of dropped packets it is 84 octets per frame, and less than 2^31 (E.57 #2, #17). RATE-009 flagging uses what the port can carry: the override, else the reported speed (E.41 decision 14). |
| 9 | RATE-008 normalisation | A saturated `ifSpeed` (4,294,967,295) or a speed of 0 is never a denominator. Below 20 Mb/s an unsaturated `ifSpeed` is preferred over the whole-Mb/s `ifHighSpeed`, so T1/E1 utilization is exact. |
| 10 | RATE-003 | A discontinuity-time value that appears or disappears counts as a change. `UNKNOWN` uptime continuity, including a missing `sysUpTime`, invalidates the baseline. Non-positive elapsed time sets `BASELINE_ELAPSED_INVALID` (quality bit 23). |
| 11 | Missing counters | A missing counter blanks only its own metric. The sample-level `BASELINE_*` flags are set only when every metric is unavailable. |
| 12 | E.6 lifecycle | An oper status of `unknown`, or a missing one, changes nothing. `testing` counts as not up/up. Rediscovery without status reactivates only interfaces that had gone missing. A restored interface starts `INACTIVE`. Evidence older than the current state is ignored. `STALE` keeps the reason it became inactive. |
| 13 | Rankings | In and out p95 are computed separately; on a tie the inbound direction is reported. Errors per million packets is shown only when every counted sample has packet deltas. Interfaces with zero errors still rank, at the bottom. p95 is nearest-rank (`vakr.logic.stats.p95`), and rollups (RET-004) must use the same function. Neither of SQLite's `percentile_cont` (interpolated) or `percentile_disc` matches nearest-rank, so rollups compute p95 in Python (ADR-021 amendment). |
| 14 | E.3 freshness | A negative age (a future timestamp) is not stale and gets no flag. A clock-skew threshold would be a new default and is deferred. |
| 15 | RATE-008 denominators | A reported speed is a utilization denominator only on a physical port (an E.23 port type whose `ifName` has no dot) or a port-channel (`ieee8023adLag`, the sum of its members), or when the agent reported no type. Tunnels, loopbacks, VLAN interfaces, subinterfaces, and other logical types report a configured or nominal speed (IOS XE: 100 kb/s on many tunnels), so their traffic is shown without a percentage, `CAPACITY_UNKNOWN` is set instead of `RATE_EXCEEDS_CAPACITY`, and rankings leave them out, unless a person states a capacity: `capacity_override_bps`, or a circuit's rate or port speed (E.41 decision 13). The collector's flags know only the override. Line rate for 32-bit wrap checks still uses the reported speed. Owner decision 2026-10-20 (`vakr.logic.capacity.reports_link_capacity`). |

`icmp.impaired_loss_percent` and `icmp.impaired_rtt_ms` arrived with the M3 ICMP adapter (E.22). These keys arrive with M3, when the collector uses them. Until then the defaults above apply in code:

- `status.recent_restart_window`;
- `lifecycle.stale_after` (arrived with E.51 #17);
- the freshness multiplier and minimum margin (arrived with E.51 #15: `freshness.stale_multiplier`, `freshness.min_margin`);
- the rate maximum-gap multiplier and plausibility factor.

M3 validation must also require at least 2 ICMP probes under `icmp_gated`; otherwise SNMP would never run.

### E.18 Collection policy limits and rules (POLICY-002, POLICY-005, POLICY-007)

| Setting or limit | Allowed range |
|---|---|
| `polling_interval` | 30 s – 1 h |
| `discovery_interval` | 30 s – 30 d |
| `snmp_timeout` | 1 s – 30 s |
| `snmp_retries` | 0 – 5 |
| `stale_after` | 1 d – 365 d |
| Rule `priority` | −1000 – 1000 |
| Rules per policy file / keywords / patterns per list | 2,000 / 256 / 256 |
| Facts per explain file / policy or facts file size | 10,000 / 4 MiB |
| `re:` pattern length / matched value length | 256 / 512 characters |

Rules adopted with the M2 policy engine:

- **Precedence.** A site rule shares the group/tag tier, because POLICY-002 doesn't name site. Within a tier, higher priority wins, then the later rule in the file. Each setting resolves independently.
- **Matching.** Globs and `re:` patterns match the whole value, case-insensitively, on every text field. `exact:` is case-sensitive. Addresses match in canonical `address/prefix` form. An unknown fact matches no pattern.
- **Default and tag scope.** The default is to monitor. A `tag` scope matches device tags, vakr tags, and description tags. Suppressed interfaces stay inventoried (DISC-007).
- **Keywords.** A plain keyword is one word of letters and digits; a `re:` keyword matches one whole token. When keywords disagree on interest, the later one wins, so operator keywords override the packaged ones. Keywords only ever set `wan_circuit` and `sticky` to true.
- **Regex safety.** `re:` patterns are checked when they load, by analysing CPython's own regex parse tree. The check rejects overlapping nested quantifiers, overlapping alternatives inside a repeat, repeats of something that can be empty, more than 2 overlapping open-ended repeats, more than 1,024 overlapping choices, an estimated step count above 2^21, backreferences, conditionals, and any parse node it doesn't recognise. The slowest pattern the limits allow takes about 8 ms on 512 characters. It relies on the private `re._parser` module: re-verify it with each Python minor upgrade (TOOLS-003). `vakr config validate` and `vakr policy validate` both apply these checks.

### E.19 Query, paging, and envelope bounds (API-005, API-006, 10.6, STORE-011)

| Bound | Value |
|---|---|
| Page size default / maximum | 100 / 500 |
| Points per series (before downsampling) | 1,200 |
| Paging cursor length | 1,024 characters |
| Envelope payload JSON nesting depth | 32 |
| Observations per write batch | 50,000 (the STORE-011 upper target) |

Decisions taken with the M2 domain model:

- **Envelope checksum.** The checksum is SHA-256 over the canonical bytes of the whole envelope minus its `checksum` key, written `sha256:<hex>`. Covering the header too catches header corruption in the spool.
- **Repository split.** Tags and groups get separate repositories, so the unit of work exposes both `tags` and `groups`. `DuplicateError` (a natural-key collision) is separate from `ConflictError` (a stale version only).
- **Error precedence.** Ownership is checked before version: editing a file-managed record with a stale version reports ownership, because retrying can't help.
- **Gaps in native series.** A native series has one point per stored observation. The M4 query layer shall insert an explicit `None` point wherever consecutive points are more than 1.5 × the effective poll interval apart, so graphs break the line instead of drawing across an outage (STORE-012, UI-010). Rollup series already emit every bucket.
- **Gaps at the ends of a window** (STORE-012, UI-010, invariant 2). The stretch before the first sample and the one after the last are gaps when they are longer than 1.5 × the effective poll interval. This holds for every graph, and not only for a native series. A bucket begins at a round time and a poll does not, so the newest bucket is empty until the next poll is stored. That is no gap: such a bucket has no point and no marker, and neither has the first one when the window begins right after a poll. A bucketed read therefore says when its first and its last sample were taken. A poll that got no answer is a sample, so it stays. A graph that ends in 15-minute rollups has a gap at its end only 90 minutes after the newest rollup. That is 15 minutes for the rollup, 10 until it counts as complete and an hour until the job runs (E.10), with some time to spare.
- **Claiming interfaces from files.** Discovered interfaces start API-managed. A file-managed annotation for an existing interface needs an explicit, audited ownership-transfer operation (META-008). This lands with the M3 inventory loader.

### E.20 SQLite connection and writer bounds (5.3, DB-008)

| Setting | Default |
|---|---|
| `busy_timeout` | 5,000 ms |
| In-process wait for the single-writer gate | 10,000 ms, then a retryable `StorageError` |
| Writers waiting at the gate | at most 32 |
| Pooled connections per process and database | 8 |
| Journal mode / synchronous / foreign keys | WAL / NORMAL / ON (the telemetry database uses `FULL`; see E.21) |

Decisions taken with the M2 SQLite metadata adapter:

- **No deletes, append-only history.** The schema has no rowids, and triggers block deletes and history edits, so META-009 and SEC-018 are enforced by the database as well as by the code.
- **Migrations run as the service user.** The package's postinst runs `vakr db migrate` on every install and upgrade, and `vakr db` switches to the `vakr` service user when invoked as root, so database, WAL, and shared-memory files stay vakr-owned.
- **A failed migration fails the install**, so a self-update rolls back (UPD-002, UPD-005). A destructive migration can't run unattended: its release must carry the `manual-update-required` marker.
- **A newer schema only warns during install.** A self-update rollback reinstalls the older package *before* it restores the pre-update database backup, so failing there would block the rollback. Services still refuse to start on a newer schema (MIG-004).

### E.21 Compact telemetry storage (ADR-021, STORE-010, STORE-011)

| Setting | Default |
|---|---|
| Layout | C+H: one table set per UTC day (native) and per UTC month (rollups), plus one time-ordered staging table per observation type |
| Writer flush interval | 10 s, one `BEGIN IMMEDIATE` transaction (about 600 rows at the MVP workload) |
| Staging move interval / move lag | every 15 min / rows older than 2 min |
| Journal mode / synchronous | WAL / `FULL`; the spool is acknowledged only after `COMMIT` returns |
| Checkpoint | `PRAGMA wal_checkpoint(TRUNCATE)` after every move; `wal_autocheckpoint` 1,000 pages; `journal_size_limit` 64 MiB |
| Page size / cache / auto-vacuum / temp store | 4,096 B / 64 MiB per connection / `NONE` / `MEMORY` |
| Idempotency | primary key `(series_key, collector_key, ts_us, observation_uuid)` with `INSERT OR IGNORE`; no separate UUID index (ADR-021 amendment 2) |
| Health: WAL size | warning above 256 MiB |
| Health: mover lag | warning when the oldest staged row is older than 2 move intervals (30 min) |
| Health: integrity | `PRAGMA quick_check` of the fixed tables (dictionaries, catalog, templates, state, staging) every run; `vakr db status --full` checks every partition |
| Rollup p95 | nearest-rank, computed in Python with `vakr.logic.stats.p95` (E.17 #13) |
| Stored native rates | full precision; rounding to whole bit/s is deferred (it would save about 7% of native space) |
| Stored rollup values | one packed row per subject, collector, and bucket holding every metric; interface values that need more than 4 bytes exactly are kept to float32 precision (relative error at most 2^-24); ICMP values exactly (ADR-021 amendment 3) Approved by the owner 2026-10-20. |
| ICMP probes | `rtt_1_us` .. `rtt_5_us` (`-1` = no reply, `NULL` = not sent) plus `sent_count`; probes beyond five packed in `rtt_more` |
| Retention pass | hourly; any interval works because each pass is idempotent and expires exactly by policy |
| Downsampling ladder | 60 s, 2, 5, 10, 15, 30 min, 1, 2, 3, 4, 6, 8, 12 h, 1 d; the narrowest that fits the point cap, at least 15 min over rollups |
| Interface-state poll lookup | the sample's poll is searched from 24 h before to 5 min after the sample |
| Interface status records (schema 4) | one unpartitioned table, `obs_ifstat_hot`, never moved by the staging mover; retention deletes rows behind the native horizon, at most 100,000 per pass; about 170 bytes a record, about 73 MB per node at a pessimistic MVP rate (E.35 decision 5) |

Decisions taken with the ADR-021 benchmark:

- **One writer moves the boundary.** Moving staged rows, deleting them from staging, and advancing the boundary happen in one transaction, so a row is in staging exactly when its timestamp is at or after the boundary. Readers never see a row twice or miss one.
- **Rollup counts use `COUNT(CASE …)`**, never `SUM(condition)`, so a bucket whose polls all failed records 0 available samples, not `NULL`.
- **Dictionary keys are node-local.** Replication and the API carry UUIDs. Vocabulary codes are pinned in a `vocab_code` table and are append-only, like `Quality` bits.
- **HC counters at or above 2^63** are stored as signed 64-bit integers (`v - 2**64`) and mapped back on read.

Decisions taken with the M2 telemetry adapter (ADR-021 amendments 2-5):

- **Retention expires exactly; disk frees whole partitions.** Each pass moves a native horizon (`now - native`, bucket-aligned, never past rollup coverage) and a rollup horizon (`now - rollup`); reads ignore everything before them. Day and month partitions wholly behind a horizon are dropped in the same transaction. Disk therefore holds up to 31 days of native data and 431 days of rollups, while queries see exactly 30 and 400.
- **Polls and collector health are partitioned like ICMP** (`obs_poll_d*`, `obs_health_d*`), so current state, freshness, and retention treat every observation type alike.
- **Partition DDL is versioned with the schema.** Migrations record each family's `CREATE TABLE` template and version in `partition_template`; the catalog records the version that built each partition. A column change updates the template, applies to new partitions, and older partitions read the column as `NULL` until they age out.

### E.22 ICMP adapter (ADR-023, ICMP-001..012)

| Setting | Default |
|---|---|
| Socket | One unprivileged ping socket (`SOCK_DGRAM`, `IPPROTO_ICMP`/`IPPROTO_ICMPV6`) per address family and pinned source, shared by all targets; a raw socket only when the collector-only `CAP_NET_RAW` drop-in is installed |
| `icmp.probes` | 5, allowed 2–5: at least 2 for `icmp_gated` (E.17), at most the 5 RTT columns of Compact storage (ADR-021) |
| `icmp.spacing` / `icmp.timeout` ranges | 20 ms–5 s / 100 ms–5 s, so a cycle always fits the 30 s minimum polling interval (E.18) |
| Per-cycle deadline | (probes − 1) × spacing + timeout + 200 ms, 2.0 s by default; a probe is sent only if its whole timeout fits before it |
| `icmp.max_in_flight` | 1,024 (16–16,384): 100 unreachable devices need 500 |
| Pending-reply table | per socket, at most `icmp.max_in_flight`; finished probes remembered for late and duplicate detection: twice that |
| Open sockets | at most 8; an idle socket is closed to make room |
| Receive buffer | 1 MiB requested (`SO_RCVBUF`, capped by `net.core.rmem_max`) |
| Datagrams read per wakeup | 256 |
| Echo payload | 12 bytes: `vakr` plus an 8-byte random token |
| Send retries after a stale queued ICMP error | 2 |
| `vakr icmp probe` bounds | 1–100 probes, spacing 0–60 s, timeout 1 ms–60 s, name resolution 2 s |
| `ping_group_range` fix | widen the range just enough to include the `vakr` GID, in `/etc/sysctl.d/99-vakr-icmp.conf`, then `sysctl --system`; never applied automatically |

Decisions taken with the M3 ICMP adapter:

- **Matching.** A reply counts only if its sequence number, payload token, and source address match a waiting probe, because ping sockets rewrite the Echo identifier. Late, duplicate, and foreign replies are counted and dropped.
- **RTT.** Monotonic time from just before `sendto` to the kernel's arrival stamp (`SO_TIMESTAMPNS`), or to the read when no stamp is available. A reply arriving after its timeout is late, so no RTT exceeds the timeout.
- **Collector evidence.** Some probes are `NOT_SENT` or `ABORTED` with a collector fault. The causes are local: `EACCES`/`EPERM` from `socket()`, a missing route or a firewall refusal at `sendto()`, a full buffer, no in-flight slot before the deadline, or kernel receive drops during the cycle. Such probes are left out of the summary, and any fault adds `COLLECTOR_DEGRADED`, so 0 replies is `UNKNOWN`. A cycle with nothing sent has no ICMP observation. Router unreachables are target-path evidence: the probe is lost (`-1`), with the reason and reporter.
- **`icmp.impaired_rtt_ms = 0` means off**, because the option catalog has no unset value.
- **A host that cannot ping is a hard stop** (owner decision 2026-10-20). The collector refuses to start when it can open neither an unprivileged ping socket nor, with the `CAP_NET_RAW` drop-in, a raw socket (exit 78, which systemd does not restart), and it stops the same way if the host withdraws permission while it runs (`PERMISSION_DENIED`). The `icmp` check is CRITICAL for monitoring. It is a host setting, not a fault of the release: when self-update runs `check health` (it always sets `VAKR_HEALTH_RETRY_FOR`), CRITICAL from a host check (`HOST_CHECKS`, since 2026-12-12 the credentials file too) counts as a warning, because a rollback cannot fix a sysctl (UPD-006).

### E.23 SNMP adapter (ADR-034, SNMP-011, SNMP-012, SNMP-017, SNMP-018, DISC-008, DISC-009)

| Setting | Default | Allowed |
|---|---|---|
| `snmp.port` | 161 | 1 – 65535 |
| A credential's `port` and SNMPv3 `context` in `credentials.toml` (E.51 #9) | none: `snmp.port`, and the default context | 1 – 65535 / 1 – 32 octets |
| `snmp.source_ipv4` / `snmp.source_ipv6`, this collector's source address for each family (E.51 #10) | empty: the kernel chooses | one unicast address of the family |
| `snmp.timeout` / `snmp.retries` | 2 s / 1 (E.9) | 1 – 30 s / 0 – 5 (E.18) |
| `snmp.max_varbinds`, at the start of each session | 30, halving after `tooBig` down to 5 (E.4) | 5 – 100 |
| `snmp.max_repetitions` (discovery GETBULK) | 25 (E.9), never above the current varbind limit | 1 – 100 |
| `snmp.max_walk_rows`, rows one column walk may return | 10,000 | 100 – 100,000 |
| `snmp.rediscovery_interval` | 24 h (E.9) | 30 s – 30 d (E.18) |
| `snmp.capability_reprobe_interval` | 7 d (E.9) | 1 h – 90 d |
| Consecutive unanswered requests before the rest of one GET, or of Stage 2, is abandoned | 2 | 1 – 10 (not an operator option) |
| Size halvings after a timeout that suggests size trouble | 1 per GET, and only after the agent has answered in the session | — |
| Varbinds excluded after error-status answers | 3 per GET | — |
| DNS lookup of an SNMP target | 5 s | — |
| Extra wait past `snmp.timeout` before vakr stops waiting for PySNMP | 1 s | — |
| `vakr snmp poll --rate-after` | none | 1 – 300 s |

Decisions taken with the M3 SNMP adapter:

- **Complete-attempt retries.** PySNMP's own retries are off. Each retry is a new request with a new request ID, and every attempt is counted (SNMP-018).
- **tooBig reductions last for the session.** `SnmpSession.max_varbinds` reports the current size, so a caller can remember it per device.
- **Discovery liveness check.** After two consecutive column walks of one table time out without a row, one GET of `sysUpTime.0` asks whether the agent is still there. If it answers, only the rest of that table is skipped. If not, all remaining walks are.
- **Stage 2 packs whole interfaces into each request**, stamped at send time with UTC and monotonic time. When both HC octet counters answer `noSuchObject`/`noSuchInstance`, `hc_octets = False` is learned and the 32-bit counters are fetched in the same cycle. When only the HC packet components are absent, packet totals are left unavailable rather than mixing counter widths. A counter of the wrong SNMP type is missing.
- **A failed capability probe is unknown, not unsupported**, and the interface is still tried with HC counters.
- **Physical interfaces by ifType.** Physical: 6, 7, 18, 19, 22, 30, 39, 62, 69, 71, 117, unless `ifName` contains a dot (a subinterface). Logical: 24, 53, 131, 135, 136, 150, 161, 166. Any other type is unknown.
- **Device SNMP state** (10.2): no answer is `TIMEOUT`. A collector-side failure (credential, DNS, socket, unsupported version) is `UNKNOWN` with `COLLECTOR_DEGRADED`. An answer with no usable value is `ERROR`. An answer with any unanswered request is `PARTIAL`. Otherwise the state is `RESPONDING`; `MISSING_FIELDS` alone does not make it partial.
- **An unknown IP prefix** (a `zeroDotZero` pointer) is stored as a host prefix, with `address_prefix` recorded as a missing field.
- **Communities are never accepted on the command line.**

### E.24 Spool and ingestion (STORE-004 to STORE-011, 6.4, E.8)

| Setting | Default |
|---|---|
| Spool location | `spool.directory`, default `/var/lib/vakr/spool`; each collector writes `<root>/<collector UUID>/` (6.2) |
| Size limit | `spool.max_size_mib` = 4,096 MiB, quarantined files included. The MVP workload writes about 1,900 observations a minute at about 1,090 bytes a frame, roughly 120 MB an hour, so the default rides out about 36 hours of telemetry-database outage (before E.57: 990 bytes and 40 hours). |
| Segment size | `spool.segment_size_mib` = 64 MiB (E.8). The limit must hold at least four segments. |
| Group commit | `spool.fsync_interval` = 1 s, `spool.fsync_records` = 1,000 (E.8) |
| Timed-fsync lead | The timed fsync starts 10% of the interval plus twice the recent fsync duration early, at most half the interval, so the fsync *completes* within the interval |
| Memory queue | `spool.queue_capacity` = 10,000 observations: about 5 minutes of the MVP workload and about 20 MB of memory. A full queue makes producers wait. |
| Capacity thresholds | `spool.warning_pct` / `critical_pct` / `exhausted_pct` = 70 / 85 / 95 (6.4) |
| Ingest batches | `spool.ingest_interval` = 10 s (E.21); `spool.ingest_max_rows` = 50,000 (E.19), lowered to the backend's `max_batch_rows` |
| Write retries | At most 5 attempts per ingest cycle, backoff doubling from 1 s to a 60 s cap with ±20% jitter. A failed batch stays in memory and in the spool and is retried in the next cycle; it is never abandoned. A stop ends the backoff and the retries at once, from its start (16.4 step 1, E.36 decision 11). A write already in flight finishes, then the stop makes one last attempt (16.4 step 7); what stays unstored waits in the spool for the next start (E.36 decision 10). |
| Record bound | 1 MiB per envelope; a frame header is 40 bytes |
| Incident log | `incidents.jsonl`, rotated at 1 MiB with one older generation kept; up to 100 incidents held in memory when the disk is full |
| Loss estimate without data | 1,064 bytes per record (a 40-byte frame header and about 1 KB of envelope) |
| Health: recent loss | WARNING for 24 h after a telemetry-loss incident |
| Health: ingestion behind | WARNING when the oldest unacknowledged record is older than 6 ingest intervals (60 s) |
| Health: collector silent | WARNING when `status.json` is older than max(3 ingest intervals, 60 s) and the last stop was not clean |

Decisions taken with the M3 spool:

- **Record payload: the M2 envelope, not MessagePack.** Section 6.3 and ADR-014 call for length-delimited MessagePack records. The spool instead stores the envelope's canonical JSON bytes (`vakr.domain.envelope`) unchanged inside a binary length-delimited frame. That keeps one envelope format for golden fixtures, cross-process transport, and the spool (ARCH-002), and adds no dependency. MessagePack would save some bytes per record. ADR-014 remains "Proposed; validate in Phase 10", and changing the payload needs a segment format version bump and a reader for version-1 segments (6.3).
- **Frame checksum: CRC-32 (IEEE).** CRC-32C is in neither the standard library nor `cryptography`, so each frame carries `zlib.crc32` over its length, header fields, and payload. Go reads it with `hash/crc32.ChecksumIEEE`. The envelope's SHA-256 (E.19) remains the end-to-end check.
- **Sequence numbers and append times.** Besides the batch UUID, each frame carries a sequence number that is contiguous across the spool, and its append time. Contiguity is what makes a lost range detectable and its count exact.
- **Durable hand-off.** `Spool.append()` is a coroutine that returns only after the fsync covering all of its records returns. File I/O runs in a dedicated writer thread fed through the bounded queue, and the event loop never blocks on disk.
- **A full spool.** At EXHAUSTED `admits_new_work()` turns false and the scheduler stops new normal polling. Appends still succeed up to 100%, so observations already in flight are kept. Past 100%, or on `ENOSPC`, `append` raises `SpoolFullError`, any partial write is truncated away, and a `rejected_full` incident records the exact count, classes, and time range.
- **Torn or damaged.** Only in the newest segment, a bad final frame that is incomplete, zero-filled, or one complete frame ending exactly at the end of the file counts as a torn write: it is truncated and reported. Anything else is damage. The file is renamed `.damaged`, the records before the damage are still ingested, the rest are reported lost (exactly, when the next segment shows where numbering resumed), and the file moves to `quarantine/` once its good records are stored. vakr never deletes a damaged file.
- **Unclean stop.** A missing clean-stop marker means the last run died. The loss is at most one fsync interval's records, estimated by the busiest fsync interval among the newest `spool.fsync_records` records, and its range runs from the last durable record to the recovery that found it, because when the process died is not known. Poll results reach the spool in bursts, so the final interval before the last durable record can be nearly empty while the lost one was full; the resilience harness found the first rule (that interval alone, ranged one interval past the record) reporting 13 records for a lost burst of 43, outside its range (E.36 decision 4). Records that reached the page cache before a process kill survive, and recovery fsyncs them.
- **Whole-batch acknowledgement.** The durable consumer offset advances only to the last record whose append batch is entirely stored. The `batch_id` passed to `write_batch` is the first record's batch UUID; it is used for diagnostics only.
- **Records that cannot be stored.** An envelope that fails to decode, or a batch the backend rejects as invalid (`ValidationError`), is copied verbatim into `quarantine/` in spool format with an exact incident and then acknowledged, so one bad record never stalls ingestion.
- **Open waits for the first segment.** `Spool.open()` returns only after the writer thread has created the first segment and fsynced its header (at most 30 s), and a reader never renames a segment the writer may still be appending to. Without this, an ingester starting at once could read a header-less newest segment, judge it damaged, and quarantine live records (found at the M3 merge under CPU load).
- **No write timeout of its own.** The ingester relies on the adapter's bounds (E.20: 5 s busy timeout, 10 s writer-gate wait) instead of abandoning a database call in a worker thread.

### E.25 Scheduler (SCHED-001 to SCHED-018, 9.2, 9.9, 16.4)

| Setting | Default | Allowed range |
|---|---|---|
| `polling.default_interval` | 60 s | 30 s – 1 h (the E.18 `polling_interval` limits) |
| `polling.reachability_strategy` | `icmp_gated` | `icmp_gated`, `snmp_fallback`, `icmp_only`, `snmp_only` |
| `scheduler.collector_name` | short hostname, lower-cased, DNS suffix removed | 1–63 of `A-Z a-z 0-9 . _ -`, starting with a letter or digit |
| `scheduler.phase` / `scheduler.fixed_phase` | `hostname` / 0 s | `hostname` or `fixed` / 0 s – 1 h, taken modulo each interval |
| `scheduler.device_order` | `common` | `common` or `hashed` |
| `scheduler.workers` (concurrent polls) | 32 | 1 – 1,000 |
| `scheduler.queue_capacity` (finished records awaiting the spool) | 1,000 | 16 – 100,000 |
| `scheduler.late_after` | 5 s | 1 s – 5 min, and not above `max_start_delay` |
| `scheduler.max_start_delay` | 30 s | 1 s – 10 min |
| `scheduler.poll_deadline` | 90 s | 5 s – 1 h |
| `scheduler.shutdown_grace` | 15 s | 0 s – 60 s (E.27 decision 18) |
| Wall-clock step threshold (relabel `scheduled_at`) | 1 s | constant |
| Event-loop lag probe interval / `DEGRADED` above | 1 s / 1 s | constants |
| Latency percentile window (lateness, duration, completion) | last 4,096 started polls, nearest rank | constant |

Rationale: 32 workers is about six times the ~5 concurrent polls the MVP workload needs on average (100 devices × ~3 s / 60 s). A 30 s start limit is half the default interval. A 90 s deadline means a hung poll costs at most one missed slot at 60 s. A 15 s grace covers the healthy p95 poll and leaves most of the collector unit's 120 s stop timeout for flushing the spool.

Decisions taken with the M3 scheduler:

1. **Offsets.** `offset_us = (phase_us + hash64(order_input) mod I) mod I` with `I` the interval in microseconds; `phase_us` is `hash64(collector_name) mod I` (`hostname`) or `fixed_phase mod I` (`fixed`). E.11 names only the hashed-order input, so `common` order hashes the device UUID alone: every collector then visits devices in the same relative order. Slot `k` of a device is `k × I + offset_us` microseconds after the Unix epoch, so a device polls at the same offset past every interval boundary, and adding or removing other devices never moves it. Golden vectors for a Go collector are in `tests/unit/scheduler/golden_phase_vectors.json`.
2. **Configuration names.** Section 11.3's enterprise example uses `[poller]` (`name`, `schedule_strategy`, `global_concurrency`); section 27.9 uses `[polling] default_interval` and `reachability_strategy`. The scheduler keeps `[polling]` for the per-device defaults, as 27.9 and the policy engine expect, and uses `[scheduler]` for its own controls. `schedule_strategy` becomes two keys, `phase` and `device_order`, because SCHED-002 makes them independent. Section 11.3 now uses these names.
3. **Plan timeline.** Waits, deadlines, lateness, and durations use the monotonic clock. The timeline's UTC origin is fixed when the scheduler starts. When the wall clock drifts from it by more than 1 s (an NTP step or `date -s`), later `scheduled_at` labels move with the wall clock once, while cadence is untouched: no burst, gap, or duplicate poll (SCHED-018). `completed_at` is `started_at` plus the monotonic duration, so it can never precede `started_at`.
4. **Execution states.** `COMPLETE`: every step the strategy and gate called for answered fully; ICMP with 0 replies is a complete measurement. `PARTIAL`: some step produced evidence and a later one did not finish cleanly. `FAILED`: no step produced evidence. `CANCELLED`: shutdown cut a running poll short; the evidence its finished steps produced is kept, and status reads it as unknown, never down (owner decision 2026-10-20; telemetry code 8). Misses: the previous poll still running is `MISSED_OVERRUN`; no worker within `max_start_delay`, a slot superseded by the device's next one while waiting, or a slot the scheduler itself reached too late is `NOT_ATTEMPTED`; shutdown before the start is `NOT_ATTEMPTED`. Every miss carries `NOT_ATTEMPTED` and no observations. Capacity misses and collector-side step errors add `COLLECTOR_DEGRADED`. A device that is disabled or removed while a slot waits loses that slot without a record, because it is no longer scheduled (9.2).
5. **`snmp_fallback`.** After 0–1 replies, or a collector-side ICMP failure, one Stage 1 request is made without retries and Stage 2 does not follow (`SnmpPlan.STAGE1_FALLBACK`, ICMP-013). Under `icmp_gated` a transient collector-side ICMP failure (overload, a socket or send error, so nothing was sent) gives no reply count, so SNMP runs normally: the gate spares unreachable devices, not devices vakr failed to probe. The ICMP result stays unknown and the poll carries `COLLECTOR_DEGRADED`. A host that refuses ping altogether is not polled at all: the collector stops (E.22, owner decision 2026-10-20).
6. **Backpressure.** A worker stays busy until the output queue accepts its record, so a full queue slows admission and turns later slots into recorded capacity misses instead of growing memory (6.4). Records are never dropped.
7. **Collector state from the scheduler.** `OVERLOADED` when the period had capacity misses or producers are blocked on a full queue; `DEGRADED` when event-loop lag exceeded 1 s, a step failed on the collector side, or the scheduler is draining; otherwise `HEALTHY`.
8. **Shutdown (16.4).** Stop admitting; give in-flight polls the grace period; cancel the rest and record them as `CANCELLED` with the evidence their finished steps produced; then record waiting slots, slots that came due during the drain, and a slot that a failed dispatch step still held (decision 11) as `NOT_ATTEMPTED`.
9. **Deferred.** Worker affinity and rebalancing (SCHED-014) wait for multiple worker processes; estimated-cost ordering (SCHED-015) and adaptive interval changes (ADAPT-002 to ADAPT-007) are post-MVP (27.4). Poll-health diagnostics are on.
10. **Device-level intervals only (Option A, owner decision 2026-10-20).** Each device is polled as a whole at one interval: its `interval` in `inventory.toml`, else `polling.default_interval`. Every interface collected on that device is sampled at each poll, so ping, uptime, status, and counters come from the same moment and storage stays as 27.3 sizes it. A collection rule's settings (`polling_interval`, `discovery_interval`, `reachability_strategy`, `snmp_timeout`, `snmp_retries`, `adaptive_polling`, `stale_after`) are explained by `vakr policy explain` but not applied: `vakr policy validate` warns about each one and names the device-level field where one exists, and the collector logs `collector.policy_setting_unused` (`vakr.policy.scope`). Per-interface intervals, polling the device at the shortest and sampling only due interfaces, are revisited past the MVP, when enterprise scale makes them pay.
11. **A crash drains as a stop does (2026-12-10).** An exception from dispatch (`tick` or `pause`) used to leave `Scheduler.run()` at once. Polls in flight then got no grace, were not cancelled, and were not recorded, and waiting slots were not recorded as `NOT_ATTEMPTED` (decision 8). Found on 2026-12-04; no data was lost. Now a stop and an exception both drain as decision 8 says, and the exception then goes on to the caller. A cancelled `run()` still ends at once, without a drain. `tick` takes a slot out of the plan or the wait queue before it decides what to do with it. The dispatcher keeps that slot in `held` until it is recorded, queued, or started. The drain records each held slot as `NOT_ATTEMPTED`, with the reason `DRAINING`, so a failure in the middle of `tick` loses no slot. The collector logs the exception once as `collector.component_failed`, stops in the 16.4 order, and exits 1, so systemd restarts it (E.27). That line comes after the drain, so up to the grace passes before it. A part that fails during a stop is logged the same way, and its line ends "during the stop" in place of "shutting down". Before, the stop gathered it with `return_exceptions=True`, logged nothing, and exited 0. Tests: SVC-T07, `test_sched_lifecycle.py::test_svc_t07_a_crashed_scheduler_still_drains`, `::test_svc_t07_a_crash_in_the_middle_of_tick_records_the_slot_in_hand`, `::test_svc_t07_a_cancelled_scheduler_ends_at_once_without_a_drain`, and `test_col_service.py::test_svc_t07_a_scheduler_crash_is_logged_once_and_exits_one`.

### E.26 Inventory and reconciliation

Added with the M3 inventory loader and discovery persistence (META-008, META-010, CONF-008, IFID-001 to IFID-008, DISC-001, DISC-007, 11.1–11.4, 15.5). Operator guide: `docs/operations/inventory.md`.

| Setting or bound | Value |
|---|---|
| `inventory.file` | `""`: `inventory.toml` in the configuration directory (11.1) |
| `security.allowed_target_cidrs` | `[]`: any unicast address but loopback (replaced in part by E.51 #19) |
| `security.allow_loopback_targets` | `false`: loopback is refused (E.51 #19) |
| `security.denied_target_addresses` | `169.254.169.254/32`, `fd00:ec2::254/128`, `100.100.100.200/32` (cloud metadata services) |
| `inventory.toml` size | 4 MiB (the E.18 file bound) |
| Sites / devices / interface annotations per file | 1,000 / 5,000 / 20,000 |
| Name / comment length | 255 / 4,096 characters |
| Tags and groups per entry | 256 (the E.18 list bound); names follow the E.15 tag rule |
| Devices or sites read per list / stored interfaces read per device | 10,000 / 200,000 |
| Evidence items kept per identity-history entry or review | 16 |
| Attempts for a discovery write that collides with another | 3 |

**Ownership.** Records created from the file are `managed_by = file:inventory.toml`; the owner names the file, not its directory, so `VAKR_ROOT` never changes it. An entry with `uuid` manages that record (a rename keeps the identity); otherwise its name does. An entry that lands on an API-managed record by name or UUID, or a device address an API-managed device already polls, fails validation (CONF-008). A file device removed from the file is disabled, never deleted. `vakr inventory apply` refuses to run when the file is missing, so a mistyped path cannot disable every device; an empty file disables them on purpose. Tags and groups named in the file are created file-managed when missing and only referenced when they exist.

**Claims (E.19).** Discovered interfaces start API-managed, including interfaces the file annotates before they are discovered. `vakr inventory plan` lists each annotation that waits, with the reason: not discovered yet, two interfaces with that name (a review is open), or API-managed and needing `vakr interface claim DEVICE IFNAME`. The claim transfers ownership (the new port operation `InterfaceRepository.transfer_owner`), writes the annotation, and audits both in one unit of work. An interface whose annotation leaves the file is released: its annotation returns to the defaults and it becomes API-managed again.

**MVP reconciliation rule (`mvp-1`).** ADR-015's weights and margins remain open until IOS XE field captures exist, so the MVP never weighs evidence. For one device, against stored state as it was before this discovery, so the result never depends on visiting order:

1. **EXACT**: a stored interface has the row's `ifIndex` and the same name. The name is `ifName`, or `ifDescr` when the row has no `ifName`; names are trimmed of whitespace and NUL padding and compared case-insensitively (9.8 step 2).
2. **CONFIDENT_RENUMBER**: the row's name belongs to exactly one stored interface and to no other row, no stored interface holds the row's `ifIndex`, and no strong MAC contradicts it. The same rule reconnects an interface that returns after going missing (LIFE-005). The old `ifIndex` is recorded in identity history.
3. Otherwise the row's *candidates* are the unmatched stored interfaces sharing its name, its `ifIndex`, its strong MAC, or one of its unique addresses. None: **NEW**. One candidate that no other row names: **PROBABLE**. Anything else, including swapped ports and names reported twice: **AMBIGUOUS**. Neither merges (IFID-004). A review is opened; the row is planned with no interface UUID and its candidates leave the poll plan, so neither identity receives observations until an administrator decides. The collector flags such samples `BASELINE_IDENTITY_UNRESOLVED`.
4. **MISSING**: stored interfaces neither matched nor held as candidates, only when `ifTable` was read completely (DISC-008). They release their `ifIndex` and become `INACTIVE` (`NOT_DISCOVERED`, E.6); nothing is deleted.

A MAC is strong only when it is a six-octet unicast address, not all zeros or ones, seen once among the rows and at most once among stored interfaces (IFID-008); IOS XE shares base MACs across SVIs, subinterfaces, and port-channels. Addresses count only when IP-MIB answered completely. A shift such as 1, 2, 3 becoming 2, 3, 4 is therefore mostly AMBIGUOUS: conservative on purpose, and the first thing ADR-015 should revisit with field data. `vakr interface review list|map|new` resolves cases (IFID-007); each decision writes `ADMIN` history with the administrator's name and an audit event.

**History and audit.** History is written for every change of identity state: creation, renumber or return, missing, a case opened for review (on each candidate), an exact match whose description or MAC changed, and every administrator decision. An unchanged exact match is not re-recorded on every rediscovery, which keeps history bounded (about 1,600 rows a day would otherwise accrue for the MVP fleet). Scores are left empty because `mvp-1` does not score. One `discovery.reconcile` audit event (actor `system`) summarises each discovery that changed an identity; quiet rediscoveries write none. Each inventory change and claim has its own audit event naming the operator (`cli:<login>`).

**Lifecycle.** The record `vakr.logic.lifecycle` needs is rebuilt from the stored interface: its state, its `inactive_since` (the start of the stale clock, stored since metadata schema 7), and a reason inferred from the state and `ifIndex` (an interface without an `ifIndex` went missing). Discovery and Stage 1 then store the state and `inactive_since` of the rules' own record (E.6 "Stale clock"). The clock never reads `updated_at`, so an annotation or tag edit to a down interface no longer restarts its ten days; until schema 7 it did, because `updated_at` stood in for the start. A new identity is `ACTIVE` only when discovery saw it up/up; one seen down, or created by an administrator's review decision, starts its clock then.

**Poll plans.** `collect` is the policy decision on stored facts; Stage 2 still requires live up/up (SNMP-006). Admin and oper status are not stored, so policy rules that match on them never match while planning. `STALE` interfaces drop status checks (LIFE-004); `RETIRED` ones leave the plan. Counter capabilities come from the latest discovery the process saw and otherwise default to trying 64-bit counters. `InventoryService.change_counter()` is `MetadataUnitOfWork.change_counter()`, the sum of `1 + version` over devices, interfaces, sites, tags, groups, policies, and reviews, plus a per-process policy epoch; records are never deleted and versions only grow, so it is monotonic and seen by every process.

**Port extension.** `MetadataUnitOfWork.reviews` (`IdentityReviewRepository`), `MetadataUnitOfWork.change_counter()`, and `InterfaceRepository.transfer_owner` (since E.43 also for regions, sites and devices) were added, with the domain record `IdentityReview` and SQLite migration `0002_identity_review`; both adapters pass `tests/contract/contract_metadata_identity.py`. `Interface.inactive_since` and the matching required `inactive_since` argument of `InterfaceRepository.set_lifecycle` came with migration `0007_interface_inactive_since` (LIFE-003); both adapters pass `tests/contract/contract_metadata_lifecycle.py`.

**Decisions on text that disagrees.**

1. Section 11.3 shows `[[sites]]`, `[[devices]]`, and `[[interface_annotations]]` inside `config.toml`, while 11.1 lists `/etc/vakr/inventory.toml`. Inventory lives only in `inventory.toml`; `config.toml` rejects these tables as unknown keys. Section 11.3 now shows them in an `inventory.toml` example.
2. Section 11.3's enterprise example allows only RFC 1918 targets. The packaged default allows any unicast address until a site narrows it (owner agreed 2026-10-20), because management addresses differ by site; operators narrow it with `security.allowed_target_cidrs`. Replaced in part by E.51 #19: loopback is refused unless `security.allow_loopback_targets` allows it, and each poll checks the address it sends to (E.51 #20).
3. IFID-005 asks for every decision in history and 9.8 for a scored pipeline; until ADR-015, history omits steady-state exact matches and scores (above), and IFID-006's margin is met by requiring that no runner-up exists.
4. A stored annotation cannot say "explicitly secondary" (the domain's `InterfaceAnnotation` has no unset state), so a file's `interest = "secondary"` or `sticky = false` cannot override a description keyword. Closed for `interest` by E.42, decision 2; `sticky` and `wan_circuit` stay so.
5. **`vakr config validate --config-dir DIR` checks the inventory file of `DIR`** (2026-12-16): `inventory.toml` in `DIR`, or the file that `inventory.file` in `DIR`'s options names. `inventory.file` must be an absolute path (its pattern), so only its empty default resolves against `DIR`, and the installed inventory is never read in place of `DIR`'s. Credential names come from the installed node, as for `vakr inventory validate --config-dir`. Until then the rule read the installed inventory, because the cross-option rules received only the effective configuration; now `cross_checks.rules` takes the directory. The rule checks the file, credential names, and guardrails, but no region, no site, and no storage conflict, which `vakr inventory validate` adds (E.41, "Policies and the peer").

### E.27 Collector service (SVC-001 to SVC-009, 6.2, 16.3, 16.4, M3)

`vakr-collector.service` runs `vakr collector run` (`vakr.app.collector`). Its own cadences are constants, not options, because none of them is a site decision; the operator guide is [docs/operations/collector.md](docs/operations/collector.md).

| Setting | Default | Notes |
|---|---|---|
| Rate-baseline checkpoint | Every 60 s and at stop, to `/var/lib/vakr/collector/<collector UUID>/rate-baselines.json`: temporary file, fsync, rename, directory fsync | 6.2, RATE-004; also holds each device's last `sysUpTime` reading |
| Checkpoint bounds | 200,000 interfaces, 20,000 devices, 64 MiB file | Twice the enterprise interface count (4.1) |
| Collector identity | `/var/lib/vakr/collector/identity.json` plus the metadata `Collector` record; one UUID for both, the spool, and every observation | MPOL-006 |
| Collector-health observation | At start, then every min(60 s, `polling.default_interval`, the shortest effective interval scheduled) | OBS-001; the views read a report older than its E.3 threshold as collector unavailable |
| Inventory change-counter read | Every 5 s, in a worker thread | 6.2 |
| Discovery concurrency | 2 at once, outside the scheduler's workers | DISC-001 |
| Manual rediscovery | Claimed only into a free discovery slot, ahead of every scheduled discovery; picked up within one `change_poll_s` (5 s) pass | DISC-003, E.32 |
| First discovery | Within 60 s, placed by the E.11 hash of `collector_name/device UUID/discovery` | DISC-001 |
| Rediscovery after a success | One full interval later: the device override or `snmp.rediscovery_interval`, clamped to E.18's 30 s to 30 d, even when inventory still has no poll plan for the device (an agent with no interfaces). A changed interval puts the device on its new grid at once (amended by E.55 #5) | DISC-002 |
| Rediscovery after a restart | Slot `k × interval + (hash mod interval)` after the Unix epoch, for devices with a plan; outcomes are not persisted | DISC-002 |
| Discovery after a new address or a new hirdir key | Within 60 s, placed as a first discovery, ahead of the slot; also when a walk was running at the change (E.46 #60), and after a change made while the collector was stopped (E.48 #7) | DISC-002 |
| Discovery retry after a failure | Bounded exponential backoff: 60 s after the first failure, doubling after each consecutive one (60 s, 2, 4, 8, 16, 32 min), at most 1 h; reset by a success | No answer, no session, or an inventory error |
| Telemetry upkeep | Staging move every 15 min; rollup hook, then retention, hourly; first passes at start. From the start of a stop, upkeep starts no pass; the pass in progress finishes | E.21, E.36 decisions 10 and 11 |
| Spool append | At most 2,000 observations, and never more than `spool.queue_capacity` | 6.4 |
| ICMP name lookup | 2 s | E.22, as `vakr icmp probe` |
| `rates.max_gap_intervals` | 5.0 (2 to 20) | E.4, RATE-003; arrives with M3 as E.17 planned |
| `rates.plausibility_factor` | 1.10 (1 to 10) | E.4, RATE-009 |
| Shutdown budget | `scheduler.shutdown_grace` (15 s, at most 60 s) plus 45 s: 105 s at the largest grace, below the unit's `TimeoutStopSec` of 120 s | 16.4, decision 18, SVC-T06. The stop is planned for this budget and logged against it (`collector.stopped`, a warning when over). Nothing cuts a stop short at the budget |
| Failed preflight | Exit 78 (`EX_CONFIG`), with `RestartPreventExitStatus=78` | 16.3, SVC-T05 |
| Restart policy | `Restart=on-failure`, `RestartSec=10s`, at most 5 starts in 10 min | SVC-009 |
| Health question to systemd | 2 s for the answer, which takes about 0.01 s; no answer is said, but is no alarm | OPS-001, decision 19 |
| Unit limits | `MemoryMax=2G`, `TasksMax=512`, `LimitNOFILE=16384`; no capabilities | SVC-009, 15.3 |
| Test-only poll interval | `ServiceTimings.poll_interval_override_s`, settable from code only, never from configuration | E.18 keeps its 30 s minimum in production |

Decisions taken with the M3 collector:

1. **Shipped disabled.** The package installs the unit and never enables it (PKG-003). Started with an empty inventory it runs, reports health, and idles. It joins `vakr.target` with `WantedBy=` and `PartOf=`, and `prerm` names it as well, in case it was started alone.
2. **Identity.** `identity.json` is the source of truth, because the spool and baselines on this disk belong to it. Without it, the metadata record of `scheduler.collector_name` is adopted, or a new UUID is made and registered (owner `api:collector`). The same name under another UUID is refused at startup (`identity`), so two histories are never merged.
3. **Spool backpressure reaches the scheduler.** `Scheduler(admits=Spool.admits_new_work)`: while it is False, due slots are recorded as `NOT_ATTEMPTED` with `COLLECTOR_DEGRADED` and the new capacity reason `MissReason.STORAGE_FULL` (6.4, SCHED-017). This is the only change to `vakr.scheduler`.
4. **The SNMP device observation describes Stage 1.** It is returned when Stage 1 ends, so a Stage 2 cut short by the deadline or shutdown never loses it (9.2). Its request, response, timeout, and retry counts therefore cover Stage 1. Stage 2's effort and gaps show on the interface observations and in the poll's execution state. Section 10.2 does not say which stages the counts cover; this is the reading adopted.
5. **One session per stage.** Each stage opens its own short session. Stage 2 starts at the request size where Stage 1 ended (SNMP-017).
6. **Stage 2 eligibility.** Stage 2 samples an interface only if policy collects it, the current Stage 1 found it up/up (SNMP-006, ADR-005), and it has a persistent UUID. An up/up interface without one is counted and skipped, and the poll carries `BASELINE_IDENTITY_UNRESOLVED`. No observation is ever keyed by `ifIndex` (invariant 6).
7. **No status-only interface observations.** Interfaces that are not up/up get no `InterfaceObservation`, because 27.3 sizes storage for active interfaces only. Their state reaches the views through lifecycle (E.6) in M4. The owner agreed on 2026-10-20: down interfaces get no traffic records.
8. **`snmp_fallback`'s single attempt** is one GET of `sysUpTime.0` without retries (ICMP-013).
9. **ICMP.** A cycle that sent nothing raises, so the gate sees no reply count and `icmp_gated` runs SNMP (E.25 #5); a refusal because ping is not permitted stops the collector instead, with exit 78 (E.22). The ICMP capability is the first startup check after configuration, so a host that cannot ping stops before any database or spool is opened. With fewer than 2 replies under `icmp_gated`, the collector writes a `SKIPPED` SNMP device observation (9.2).
10. **"Collector unhealthy" in E.1** means overload or event-loop lag above 1 s, the conditions that distort every measurement. One device's DNS or credential failure does not turn another device's lost probes into `UNKNOWN`.
11. **Baselines.** Elapsed time is monotonic within one kernel boot (`/proc/sys/kernel/random/boot_id`), so it stays monotonic across a service restart (RATE-001), and is wall-clock time across a reboot. A baseline taken from another `ifIndex` is not used (`BASELINE_MISSING_PRIOR`). A sample with no counter at all does not replace the baseline; the E.4 gap rule still bounds the older one. Each device's last `sysUpTime` reading is checkpointed too, so continuity (E.5, E.17 #10) is judged across a restart instead of invalidating every rate.
12. **Capacity** comes from the metadata interface records (override, `ifHighSpeed`, `ifSpeed`), read per device at each re-plan and after each discovery. A device without records gets absolute rates with `CAPACITY_UNKNOWN`, and no 32-bit wrap is accepted (RATE-010, E.17 #8). A circuit's rate is not among them: only views use it (E.41 decision 14).
13. **Rollups.** The hourly pass runs the rollup job (`vakr.app.collector.rollup_job`, built by `collector_job` when the service starts) and then retention, so native data expires only behind rollup coverage (E.10, ROLL-T04). A `TelemetryUpkeep` given no job uses `NoRollups`, which keeps every native row.
14. **Collector health** is the worst of the scheduler's state (E.25 #7), the spool's (E.24), and `DEGRADED` when any step failed on the collector side during the period.
15. **Inventory seam.** The collector depends on the four-method `InventorySource` protocol only, and calls it in worker threads. `vakr.app.collector.inventory.INVENTORY_FACTORY` builds `InventoryService`, and `INVENTORY_RELOAD` hands it a reloaded policy on SIGHUP (`replace_policy`); until they are wired, `EmptyInventory` applies. `poll_plan` raising `NotFoundError` means the device was removed between two reads: it is left out of that re-plan, and a discovery whose recording raises it is dropped, neither counted nor logged as a failure.
16. **Discovery never loops.** Outcomes are kept per device in memory. Polling never waits for discovery: a device without a plan still gets ICMP under its strategy and a Stage 1 read of `sysUpTime.0`, so reachability shows up before, or without, interfaces.
17. **Test IDs.** Section 21 defines no end-to-end test IDs. The end-to-end test cites DISC-T01, RATE-T01, RATE-T02, SVC-T03, SVC-T04, and RATE-004.
18. **The grace is at most 60 s, so the longest stop fits the stop timeout (2026-12-10).** systemd kills the collector when its stop takes longer than the unit's `TimeoutStopSec` (120 s). A stop is planned to take `scheduler.shutdown_grace` plus a 45 s budget. The budget is not a hard limit: the collector logs each stop's time against it, as a warning when the stop took longer. The option allowed up to 300 s, so a valid configuration could get the collector killed in the middle of its drain (found 2026-12-04; no data was lost). The maximum is now 60 s, so the longest planned stop is 105 s. A longer `TimeoutStopSec` instead would let one stop hold up a restart, a reboot, or an update for almost six minutes. SVC-T06 (`test_col_stop_budget.py`) reads the timeout from the unit, the maximum from the option catalog, and the budget from `ServiceTimings`, so none of them can change alone. **An existing configuration above 60 s** fails validation after the upgrade. `vakr config validate` names the file, line, and limit, and `vakr check health` reports CRITICAL. The collector and `vakr-api` refuse to start (exit 78, no restart). `vakr self-update` warns and installs. Its `vakr config upgrade` hook then fails on the same value, so the update rolls back to the previous release, and the timer skips that version (UPD-006). Without a verified previous package the rollback cannot reinstall it, and both services stay down until the value is lowered. The operator lowers the value and updates again. No config migration lowers it: the migration operations (CFGM-002) have none that lowers a value only above a limit. E.25's rationale said "systemd's default 90 s stop timeout", but the unit has set 120 s since M3; the rationale now says 120 s.
19. **`vakr check health` asks systemd about the services (the Architect, 2026-12-12; OPS-001, OPS-T01).** With both services in `failed (start-limit-hit)`, the command named neither of them for as long as it was watched (400 s): the `spool` check stays quiet after a clean stop, and the `api` check accepts a missing socket. The new `services` check is CRITICAL when the collector or the API is `failed` and enabled. It names the service, systemd's reason, and the commands to run next (for exit code 78, the first command: replaced by E.50 #4).
    * **Only `failed` counts,** because systemd enters it only when it gave up. A restart, even one whose stop times out, and the 10 s between two tries show as `deactivating` and `activating`; a service that a person stopped is `inactive`. A disabled, masked, or missing service is one that nobody waits for. A crash loop becomes `failed` after five starts in ten minutes.
    * **No answer is no alarm.** A container without systemd, or a systemd that does not answer in 2 s, says nothing about the services. The line says so, and the result stays OK.
    * **The daily update belongs to the `update` check, as a WARNING.** It collects nothing, so it is never CRITICAL. But a run can fail without an update record, such as when GitHub cannot be reached, and the node would stay on its release unseen. It counts only while `vakr-update.timer` is on, and clears with the next good run.
    * **The API and the web UI do not run this check.** They show the collector's own last report: **Unavailable** at once after a clean stop, and once the report is 150 s old after a crash (E.3). They cannot show a dead `vakr-api`, so monitoring must run the command.
    * Self-update's gate: E.14 decision 7.

### E.28 History, rankings, and search queries (M4)

These are the bounds and choices of the M4 read services in `vakr.query`: `HistoryQueries`, `RankingQueries`, `CatalogQueries`, and `OverviewQueries`. [Query services](docs/architecture/queries.md) explains them. All of them are constants in `vakr.query.history_limits`, `vakr.ports.telemetry.rankings`, `vakr.ports.telemetry.ranking_projection`, and `vakr.app.collector.ranking_projector`; none is an operator option.

| Setting or bound | Default | Allowed range |
|---|---|---|
| Graph range presets | 1h, 6h, 24h, 7d, 30d, 90d, 400d (12.6); 24h when none is given | constant |
| Custom graph range | 1 min to 400 days, ending at most 5 min in the future | constant; outside it the request is refused |
| Points per series | 1,200 (E.19) | 1 to 1,200 per request |
| `auto` source | Rollups for windows longer than 30 days; otherwise one point per observation when the window holds at most `max_points` polls, else native downsampled on the ladder | `native` or `rollup` override |
| Native gap threshold | 1.5 × the effective poll interval (E.19) | constant |
| Ranking windows | 15 min (DASH-003 default), 1 h, 6 h, 24 h | at most 1 day |
| Ranking window end | UTC, aligned down to 1 min (15 min, 1 h) or 5 min (6 h, 24 h) | constant |
| Ranking scans kept per service | 8 | constant |
| Finished rankings, and reads of their drops, kept per service | 32 of each (E.65 #2) | constant |
| Rows per ranking | 10 by default | 1 to 100 |
| Interfaces one ranking read returns | 100,000 (E.64 #1) | 1 to 100,000 |
| Excluded interfaces listed per ranking | 100; the rest are counted | constant |
| Ranking projection kept | The last 25 h: 100 quarter-hours and the hours they make up, never before the native horizon | constant |
| Ranking projector pass | Every 15 min with the staging move; the complete quarter-hours of the last 25 h (E.10's rule), newest first; at most 100 and no new one after 60 s; the whole projection is rebuilt at each collector start | constant |
| Native intervals one ranking scans | At most 97 (the head, the tail, and any quarter-hour not projected); about 45 minutes at worst between two passes | follows the window |
| Ranking packet sums | Correctly rounded (`math.fsum`) on every backend and path | constant |
| `rankings` health check | WARNING when more than 1 h of complete native data of the last 25 h is not projected; never CRITICAL | constant |
| High-priority and WAN rows on the overview | 25 | constant |
| Event rows per overview feed | 50; loss incidents from the last 24 h; at most 5,000 open identity reviews read | constant |
| State timeline | The last 7 days of the request, at most 10,080 samples | constant |
| Per-probe "smoke" | Windows of at most 1,200 polls (the point cap) | follows `max_points` |
| Synchronous export | 20,000 rows and 4 MiB | constant; larger is refused (API-012) |
| Search | Plain case-insensitive substring, 256 characters (E.29), 50 hits per kind; a UUID is compared whole (E.54 #6) | 1 to 500 hits per kind |
| Global interface list page | 100 / 500 (E.19) | 1 to 500 |

Decisions taken with the M4 query services:

1. **Exact rankings, and the 24-hour window.** Rankings compute the nearest-rank p95 of every native sample in the window (E.17 #13). A 24-hour window holds about 2.3 million samples per collector at MVP scale; scanned natively it took 4.7 s at p95 (6 hours: 1.2 s), over the 2 s of 12.9. Ranking from rollup p95 values would not be the window's p95, so the collector keeps a **ranking projection** (ADR-021 amendment 7, telemetry schema 2): for each complete quarter-hour of the last 25 hours, and for each hour of four such quarter-hours, every interface's exact partial per collector: its sample, rate, and error counts, its error sums, every available rate value (so the window's p95 is still taken over all of them), and its packet sum as exact float parts. A ranking reads the whole hours and quarter-hours inside its window from the projection and scans the rest natively (the head, the tail newer than the projection, and any quarter-hour not projected), in one snapshot. Storing a sample into a projected quarter-hour unlists it and its hour in the same transaction, and retention removes units with the native data they summarise, so the values are exactly a native scan's. Measured p95 at MVP scale with the worst-case 45 minutes left to native scans: 148 ms (15 minutes), 242 ms (1 hour), 327 ms (6 hours), 836 ms (24 hours), against 151, 308, 1,186, and 4,727 ms before ([measurements](docs/architecture/queries.md#performance-129-mvp-acc-05)).
   - **Contradiction recorded, now resolved:** DASH-003 allows user-selected windows, and 12.9 gives dashboards 2 s. Every ranking window now meets 2 s with exact values. An aligned scan is still reused, so a dashboard refresh does not repeat it.
   - **Packet sums.** The port's packet sum was "summed", which float addition makes depend on order and on how the window splits. It is now the correctly rounded sum (`math.fsum`) everywhere, so projected and native parts join exactly. No rounded packet count changed in any test or benchmark (9,600 compared on the benchmark day).
   - **Costs.** The projector adds about 0.26 s per 15-minute pass at MVP scale (both positions; p95 0.44 s when it also merges an hour), and about 25 s to rebuild after a start. The projection holds about 220 MiB per node at any native retention, because it keeps 25 hours. Until it is built, or while the projector fails (the `rankings` check warns), rankings scan natively and read every sample's packet product for the exact sum: 1.65 s for 6 hours and 6.2 s for 24 hours.
   - **Rollback.** Schema 2 is the first telemetry migration after 0001, so its release carries `manual-update-required` (E.14). The projection is derived data: stepping back drops its two tables and its journal row ([rollups](docs/operations/rollups.md#ranking-projection)).
2. **Capacity over time.** Utilization graphs and rankings divide by today's capacity for the whole window, because capacity history is not kept.
3. **Error rankings include logical interfaces.** E.17 #15 removes tunnels and other logical interfaces from utilization rankings, because their speed is nominal. Errors need no denominator, so those interfaces still rank by errors.
4. **Packets for errors per million.** Interface samples store packet rates, not packet deltas. The packets of a sample are `(in_pps + out_pps) × elapsed`, summed over the counted samples and rounded once.
5. **Default positions.** The local collector is `scheduler.collector_name`, else the short host name when the caller passes it (`settings_from_config(config, hostname)`). Traffic graphs, rankings, and lists default to the local collector. Without one, traffic graphs show every position, and rankings and lists use the first position in natural order. Latency graphs always show every position (MPOS-T04). A view never merges positions (MPOS-008).
6. **The master time zone** (ADR-039, the Architect's decision of 2026-12-10). The zone is `time.timezone`, `America/New_York` by default; the host's zone plays no part (TIME-002). A name that is not an IANA zone in the host's tz database, which only an unvalidated configuration can hold, gives the default zone; `localtime`, the host's own zone, is such a name. The session answer and every graph and ranking answer name the zone, and the subject's site zone is disclosed beside it, as information only, when the site has one. Text written for a person, such as the acceptance reports' notes, names its times in that zone; `--json` keeps UTC (TIME-004).
7. **Gap points and markers.** A native gap point sits one interval after the earlier sample. Quality flags become merged marker stretches: restart, discontinuity, baseline, partial, collector, over capacity, and gap. The stretch before the first point and the stretch after the last point are gaps when they are longer than the threshold.
8. **Loss in buckets.** Rollup buckets compute loss from summed probe counts (RET-008). Native buckets average per-poll loss percentages, which is equal to counted loss when every poll sent the same number of probes. That holds at the E.9 default of 5; a mixed probe count would need a probe-count series.
9. **Smoke.** Every probe is shown for windows of at most 1,200 polls. Longer windows show the band between the lowest and highest per-poll median in each bucket. Re-bucketed rollups do not show their p95, because the p95 values of different buckets cannot be combined.
10. **Inventory index.** Search, lists, and rankings read a bounded in-memory index of the inventory, reused until `change_counter()` moves; collectors are reread every time. E.61 #22 brings it up to date with the changed interfaces alone, and gives the device list the same copy. At MVP scale this meets 12.9 without a storage-side search port. A port is the enterprise-scale follow-up.
11. **Overview events.** Restarts come from the status snapshot: management-agent restarts within `status.recent_restart_window`. Identity reviews come from the review repository. Telemetry-loss incidents come from a reader the caller injects. Manual rediscoveries are admin operations (E.32): the feed lists those requested in the last 24 hours, newest first, with their outcome. Scheduled rediscoveries are not recorded as events; each device shows its discovery age.
12. **Browsing by carrier.** `browse(DeviceScope(carrier=...))` lists devices that have at least one interface of that carrier.
13. **Filtering by region** (META-014). A region stands for the sites in it and in every region inside it. An interface's region is that of its own site, else its device's. The lists of sites, devices, interfaces and WAN circuits, both rankings, their export, and dashboard widgets take a region. With a site as well, both must match. An unknown region gives an empty list, as an unknown site does. Each request works out the set of sites once, from the index of decision 10, and then tests each row against that set. A loop in damaged data ends, because the walk visits a region once. At 1,000 regions, 10,000 sites and 1,600 interfaces the filter adds about 2 ms to a request.
14. **Two sites of one name** (META-015). A row gives the site's name and, beside it, the path of the site's region, such as `Americas > Central`. The site order sorts by name, then by that path. One text that must name a site alone reads `Dallas (Americas > Central)`: the overview's quick filters, a widget's heading, and the context of a device in search. The TUI's list and `vakr status` show the name only. The TUI's device screen and `vakr status DEVICE` add the region.
15. **Searching for places.** Search finds regions and sites by name or code. It compares paths only when the text holds `>`, as in `Americas > Cen`. Otherwise the text `Americas` would match everything inside that region, and the region itself could fall off a list of 50 hits.

### E.29 Status CLI and TUI (TUI-001 to TUI-008, 7.7, 13, STATE-003, TIME-005)

| Setting or bound | Default | Allowed range |
|---|---|---|
| `tui.refresh_interval` (`vakr tui --refresh`) | 10 s | 2 s – 10 min |
| Device-list page size, default / maximum | 100 / 500 (E.19) | 1 – 500 |
| Devices one list reads | 5,000 | constant; more are reported as truncated |
| Sites, and regions, one list or index reads | 10,000 of each (E.26, E.41) | constant; more are reported as truncated |
| Interfaces that one process holds, and counts for the list's active/total column | 100,000 (E.64 #1) | constant; more show "—, too many interfaces to count" |
| Interfaces one device view reads | 2,000 | constant; more are reported as truncated |
| SNMP observations read to find a restart within `status.recent_restart_window` | 500 per device | constant |
| Search text | 256 characters | constant |
| Collector health report stale after | E.3 at `polling.default_interval`: 150 s at 60 s | follows E.3 |
| Socket client: connect | 2 s | constant (`vakr.client.transport`) |
| Socket client: one whole request and answer | 30 s | constant; a watchdog cuts a slow or trickling answer |
| Socket client: answer body | 16 MiB | constant; a 500-row list is about 0.8 MB and a 2,000-interface device screen about 2 MB |
| Socket client: decoded values per answer / nesting | 1,000,000 / 32 levels | constant; the 2,000-interface screen holds about 150,000 values, six levels deep |
| Socket client: requests in flight per TUI screen | 1 | constant; a refresh asked for while one runs replaces any that has not started |
| Socket client: retries | none | `vakr status` is a monitoring check; the TUI's next refresh is its retry |
| Device key sent to `device-lookup` | 1,024 characters | constant; a longer name or UUID matches no device |

Rationale: at the 60 s default interval, a 10 s refresh shows a new poll within seconds and costs about one bounded read per collector plus one inventory scan per refresh, which is trivial at the MVP's 100 devices and 1,600 interfaces. 5,000 devices covers the 4,000-device enterprise design point (4.1) in one list; 2,000 interfaces covers the largest chassis switch.

Decisions taken with the M3 status views:

1. **List order (7.7).** Bucket (Attention, Active, Offline), then E.2 severity (`vakr.logic.status_table.ROW_SEVERITY`), then most recent state change, then natural display name, then device UUID, so the order is total. State changes are not recorded yet, so that key is the same for every device and the name decides; the key is kept so the order does not change meaning when state-change events arrive (replaced by E.51 #18: the most recent change is the newest lifecycle transition of the device's interfaces). E.60 #23 puts a person's order between severity and that change. Other sorts: `name`; `site` (devices without a site last); `age` (never observed first, then oldest newest evidence first). Each ends with name and UUID.
2. **Evidence from one poll.** `CurrentDeviceState` carries the newest ICMP and the newest SNMP evidence separately. Only evidence from the same poll as the newest evidence counts for E.2; the other protocol is `UNKNOWN` for that poll. Otherwise an `icmp_gated` device that stopped answering pings, so that SNMP is skipped, would combine with an hour-old SNMP reply and read "ICMP lost, SNMP OK" instead of Down.
3. **Recent restart (row 9).** A restart is "detected" when the newest SNMP observation has `RESET_DETECTED`, or when `sysUpTime` is shorter than the restart window and an SNMP observation within the window has `RESET_DETECTED` (one bounded history read, only for such devices).
4. **Collector condition (row 3).** The collector's latest health report gives its state. A report older than the E.3 threshold at `polling.default_interval` makes it `UNAVAILABLE`. A collector that has never reported counts as healthy for E.2, because evidence freshness still applies, and the header says "no health report yet". `COLLECTOR_DEGRADED` on the newest poll or its evidence makes the condition `DEGRADED` for that device. The collector should write a health report at least once per poll interval; a slower cadence would show its devices as "Unknown — collector unavailable".
5. **Telemetry unavailable.** When the telemetry store is missing or raises `StorageError`, rows 1–2 still apply from inventory, and every other device is "Unknown — telemetry unavailable" (row 3, amber), never Down.
6. **Interface order (TUI-006).** Replaced by E.42, decision 4. Until then it was sticky, WAN circuits, interest class `primary`, `display_rank` (lower first, unset last), natural name, and interface UUID; the last three are the same now.
7. **Utilization denominator (RATE-008).** Before ADR-037 part 1 the contracted rate was never the denominator. Now a circuit's rate is, for each direction: E.41 decision 13.
8. **`vakr status` exit codes** follow Nagios: 0 nothing listed needs attention; 1 something listed is in Attention; 3 unknown (no data yet, a database that cannot be read, telemetry unavailable, an empty inventory, or no such device). 2 is argparse's usage error; Nagios CRITICAL (2) is not used, so red and amber are both 1.
9. **Narrow terminals (TUI-008, 13.4).** Columns have priorities. Priority 0 always shows: on the device list, state, name, and age; on the interface table, name, admin/oper state, in/out rate, and age. Other columns are added in priority order while they fit the terminal, sized to their content up to a per-column cap, and shown in their natural order.
10. **Data path (TUI-007, 13.1, 13.4).** `vakr status` and `vakr tui` read through a `vakr.query.StatusSource`, which has two implementations that return the same views:
    * **The API socket, by default.** When `api.socket_path` (default `/run/vakr/api.sock`) exists, both commands ask the running `vakr-api` over it (`vakr.client.SocketStatusSource`). The answers are decoded with `vakr.query.from_jsonable` back into the very views `StatusQueries` returns, so the text, the `--json` document, and the exit codes are identical on both paths (the equivalence tests compare them line for line). The socket authorizes by account (E.12, E.30 #2), so nothing switches user and no credential is sent.
    * **The local databases.** `StatusQueries` in-process over the ports, as in M3. It is used with `--local`, and when no socket file exists. The package installs `vakr-api` disabled (PKG-003), so a node may well have no API, and the commands must still work there. On this path a root caller still switches to the `vakr` user.
    * **The output says which.** `vakr status` prints a `data:` line under the health line (`vakr-api socket`, `local databases (vakr-api is not running)`, or `local databases (--local)`), and `--json` gains `"source": "api"` or `"local"`. The `vakr.status/1` schema is unchanged, because nothing was removed or renamed. The TUI header shows the same words and the time the last read took.
    * **No quiet fallback.** A socket file that exists but does not answer, times out, sends something malformed, or refuses the account is a failure, never a reason to read the databases instead (13.4: a crashed API must not hide behind stale local reads). `vakr status` exits 3 with the socket's path and what to check (`systemctl status vakr-api`, `vakr doctor`, or `--local`). `vakr tui` checks the socket before it opens a screen (`GET /api/v1/health/live`), exits 3 the same way, and later failures keep the rows on screen marked STALE.
    * **Failures mean what they mean locally.** An API answer of 422 is a usage error (exit 2), 503 `storage_unavailable` is a `StorageError` ("cannot read the metadata database", exit 3), and 403 `peer_refused` says which accounts the socket serves and how to join `vakr-view` (E.30 #16).
    * **Device keys.** `vakr status DEVICE` takes an exact display name or a UUID. The API's `/devices/{device_uuid}` takes UUIDs only, so `GET /api/v1/device-lookup?key=` (E.30 #15) runs the same `find_device` lookup on the server (name first, compared exactly, then UUID). Answers are identical even for a name that looks like another device's UUID.
    * **Paging.** The list's offset travels as the API's cursor. The offset cursor codec moved from `vakr.api.paging` to `vakr.domain.paging`, so the client does not import the API. An offset beyond the API's cursor bound (1,000,000) is a usage error over the socket.

Gaps recorded for later milestones: `vakr tui --api-url URL` and `--profile NAME` (13.1) are accepted and refused. A TUI on another host needs API credentials or tokens for a person, which E.30 #6 does not offer (kiosk tokens are for dashboards), so remote use waits for them. E.2 row 8's "incomplete discovery" and "pending identity review" are not evaluated because no port exposes discovery completeness or pending reviews yet (row 8 still matches a partial SNMP reply). `sysDescr`, `sysObjectID`, `sysName`, `sysLocation`, and `sysContact` (12.4) were not stored in inventory, so the device screen said so (closed by E.52 #22: the screen shows the stored system group). The SQLite stores have no read-only mode, so on the local path these commands open read-write connections that only read.

### E.30 API service (M4)

`vakr-api.service` runs `vakr api serve` (`vakr.app.api`): JSON API v1 (`vakr.api`) on loopback TCP for a reverse proxy, and the local Unix socket for the TUI and CLI. The operator guides are [API](docs/operations/api.md) and [web access](docs/operations/web-access.md); the endpoint contract is [`docs/api/openapi.json`](docs/api/openapi.json).

| Setting or bound | Default | Allowed range or notes |
|---|---|---|
| `api.listen_address` | `127.0.0.1` | IP literal; empty turns TCP off. Plain HTTP; TLS ends at the proxy (SEC-013) |
| `api.port` | 8080 | 1 to 65535 |
| `api.socket_path` | empty: `/run/vakr/api.sock` | absolute path |
| `api.trusted_proxies` | none | addresses or CIDR networks whose `Forwarded` / `X-Forwarded-*` headers count |
| `api.max_body_bytes` | 65,536 | 1,024 to 524,288; larger bodies get 413 before they are read. A change of the order of interfaces takes 128 KiB (E.56) |
| Socket and directory modes | socket 0666; `/run/vakr` 0751 `vakr:vakr` | decision 2 |
| Request head | 16 KiB (h11 limit) | constant; larger is 400 |
| Connections plus requests in progress | 100 on TCP, 32 on the socket | constant; more get 503 |
| Keep-alive idle / graceful stop | 5 s / 10 s | constant; the unit's `TimeoutStopSec` is 30 s |
| Session cookie | `__Host-vakr_session`, `Secure`, over HTTPS; `vakr_session` over loopback HTTP; `HttpOnly`, `SameSite=Lax`, `Path=/`, `Max-Age` = remaining absolute lifetime | decision 3 |
| CSRF header | `X-CSRF-Token` (E.12 token) on every cookie-authenticated `POST`/`PUT`/`PATCH`/`DELETE` | the login is exempt; origin checks still apply |
| Login body | JSON only; username at most 256, password at most 1,024 characters as input | the services apply E.12's 64 and 256 |
| Concurrent password logins | 8 checked, 32 waiting | constant; more get 429 at once |
| Kiosk cookie | `__Host-vakr_kiosk`, `Secure`, over HTTPS; `vakr_kiosk` over loopback HTTP; `HttpOnly`, `SameSite=Strict`, `Path=/`, `Max-Age` = the token's remaining life | decision 17 |
| Concurrent kiosk exchanges | 4 checked, 16 waiting, apart from logins | constant; more get 429 at once |
| Refused kiosk exchange | answered 401 after 1 s | constant; the token is never echoed or logged |
| Request ID | `X-Request-ID` from a trusted proxy if 1 to 64 of `A-Za-z0-9._-`, else 32 hex digits | named in every error envelope |
| Session purge | every 5 min, at most 10 batches of 500 rows per table | constant |
| Startup wait for both listeners | 10 s | constant |
| Failed startup check | exit 78, `RestartPreventExitStatus=78` | as E.27 |
| Restart policy | `Restart=on-failure`, `RestartSec=10s`, at most 5 starts in 10 min | SVC-009 |
| Unit limits | `MemoryMax=1G`, `TasksMax=256`, `LimitNOFILE=4096`; no capabilities | 15.3 |
| `api` health check | `GET /api/v1/health/ready` on the socket, 2 s timeout | OK when not installed or not running |
| Page, points, ranges, exports | E.19, E.28 | unchanged |

Decisions taken with the M4 API:

1. **Proxy trust lives with the listener.** Section 11.3 listed `[security] trusted_proxy_cidrs` as a future enterprise key; the owner's M4 task names `[api] trusted_proxies`. **Contradiction recorded; choice:** `api.trusted_proxies`, beside the listener it qualifies; 11.3 now points here. Empty trusts nobody: forwarded headers from any other peer are ignored and logged once (`api.untrusted_forwarding`). Hops are read from the right while each address is a trusted proxy; an unparseable entry stops at the proxy that wrote it. When both kinds are present, `X-Forwarded-*` wins over `Forwarded`, because nginx sets the former and passes a client's `Forwarded` through unless configured otherwise.
2. **The socket is reachable by every account; the server decides.** E.12 makes members of `vakr-admin` admins on the socket, but a `/run/vakr` of 0750 `vakr:vakr` (11.1, tmpfiles) would have kept out any admin not also in `vakr`. **Contradiction recorded; choice:** `/run/vakr` becomes 0751 (others may traverse, not list) and the socket 0666, and `vakr-api` refuses, with 403 `peer_refused` on every endpoint, any account that is neither root nor in either group: PostgreSQL's peer-authentication model. The self-update lock in `/run/vakr` is 0600 root, so others still cannot open it. The owner confirmed this choice on 2026-10-21.
3. **`SameSite=Lax`, not `Strict`.** Links into vakr from tickets, chat, and alert e-mail must keep the session for a server-rendered front end; every state change also needs the CSRF token and no GET changes state, so `Strict` would add nothing. Each scheme reads only its own cookie name, so a plain-HTTP cookie can never stand in for the secure one.
4. **Plain HTTP.** A login over plain HTTP from a non-loopback client is refused (403 `insecure_transport`). Over plain HTTP from loopback (local testing) it works, without `Secure`, because browsers drop secure cookies on `http://`.
5. **CSRF defence in depth.** Besides the token, any state-changing TCP request whose `Sec-Fetch-Site` is `cross-site` or `same-site`, or whose `Origin` names another host than `Host`, is refused (403 `cross_site`); the login also needs `Content-Type: application/json`, which no cross-site form can send. Socket and kiosk requests carry no cookie, so CSRF does not apply to them.
6. **Who may call what.** Anonymous: `health/live`, `health/ready` (component names and states only), `auth/login`. Operator: every read, `version` and `health/detail` included (the release number is not shown to anonymous callers). Admin: `POST /interfaces/{uuid}/identity-resolution`. Admin also: `GET`, `POST`, and `DELETE /api/v1/kiosk-tokens`. Anonymous also: `POST /api/v1/auth/kiosk` and `/auth/kiosk/forget` (decision 17). Kiosk tokens are accepted as `Authorization: Bearer vkk_...` or as the kiosk cookie; session tokens only as the session cookie. `vakr kiosk` and the Admin page create them, with the kiosk dashboards (UI-013, E.31 #8, #14).
7. **One paging contract.** Every list takes `limit` and `cursor` and answers `page.next_cursor` and `page.total` (API-005). Repository lists use keyset cursors. Device and interface lists are ordered by live status or traffic; their cursor is an opaque position in a freshly computed order, so traversal is complete and duplicate-free under a fixed snapshot (API-T02), and a device that changes status between two pages can move across the boundary.
8. **Views as they are.** Answers are the `vakr.query` views through `to_jsonable`; the OpenAPI document declares them as response models, but FastAPI does not re-validate them, so large graphs stay cheap. Graph and ranking answers keep each collector's series apart (MPOS-008) and disclose resolution, zone, quality, and truncation per series (API-006). Telemetry trouble is a 200 with `available: false` (UI-014).
9. **The interface identity decision.** `POST /api/v1/interfaces/{uuid}/identity-resolution` with `{"review_id", "decision": "map" | "new"}` wraps `vakr interface review map|new`. `map` maps the review's row to the interface in the path; `new` gives the row a new identity, and the path's interface must be on the review's device. The actor in identity history and audit is the username, or `local:<account>` on the socket.
10. **Exports** are synchronous within E.28's bounds (API-012's asynchronous large exports are deferred, 27.4). Ranking exports have their own CSV columns; text cells a spreadsheet would read as formulas are prefixed with `'`.
11. **Service shape.** One process, two uvicorn servers (stock h11 on TCP, `PeerProtocol` on the socket; the TCP listener's protocol: replaced by E.48 #3) sharing one app; uvicorn's signal handling, proxy-header rewriting, `Server` header, and access log are off. No `RuntimeDirectory=`: tmpfiles owns `/run/vakr`, and systemd would delete it, with the self-update lock, at every stop; the unit gets `ReadWritePaths=/var/lib/vakr /run/vakr` instead. SIGHUP is logged and ignored, because every `[api]` and `[auth]` option is `restart`.
12. **The API never writes telemetry.** Its query services see `ReadOnlyTelemetry`, which refuses the batch writer, rollup writes, retention, and maintenance (6.2). It reads `telemetry.db` beside the running collector in WAL mode, as user `vakr`.
13. **Dependencies.** `fastapi` and `uvicorn` without extras: `[standard]` would add a CLI, Jinja2, form parsing, uvloop, httptools, websockets, and a file watcher, none of which the API uses; h11 behind a local proxy meets 12.9 at MVP scale. FastAPI compiles its routes on an app's first request (about 0.4 s once per process).
14. **Web front end.** A static SvelteKit app (ADR-035, accepted 2026-10-21). `create_app(context, web=...)` is the one hook where it attaches, outside `/api/`. Pages get the same-origin CSP, with the SHA-256 hashes of the build's inline bootstrap script added to `script-src`. Its bounds and decisions are in E.31.
15. **TUI data path.** `vakr status` and `vakr tui` read through the socket by default, and through the query services in-process only with `--local` or when `vakr-api` is not running (E.29 #10). For them the API adds `GET /api/v1/device-lookup?key=` (operator): the device screen for an exact display name, else a UUID, with the in-process lookup, so `vakr status DEVICE` answers the same on both paths. The key is 1 to 1,024 characters. A 404 does not repeat the key back. `vakr check health` uses the same socket connection code.
16. **`vakr-view`: a group that only looks.** `vakr` is the service group. It can read `/etc/vakr/secrets`, which holds the SNMP credentials, and `metadata.db`, which holds the password hashes (SEC-009). So making a person or a monitoring agent a member of it, just to run `vakr status` or `vakr tui` over the socket, gave them much more than a status view. The package therefore creates a third group, `vakr-view` (`packaging/sysusers.d/vakr.conf`, PKG-003). It owns no file and no directory. On the socket its members are operators, which is read-only (SEC-006), the same as members of `vakr`. Group IDs are resolved when `vakr-api` starts, and postinst runs `systemd-sysusers` before it restarts `vakr.target`, so an upgrade picks the group up. The refusal message, `vakr check health`, and the guides now point people to `vakr-view`, and `vakr` stays for the service and for those trusted with the credentials. The owner chose this on 2026-10-21.
17. **A kiosk display holds a cookie, not a script-held token.** E.30 #6 accepted kiosk tokens only as a bearer header, which a browser can send only if page script keeps the token, and then any script on the page could read it; a wall display also reboots and must stay signed in. The choice (2026-10-21, with kiosk mode): `POST /api/v1/auth/kiosk` with `{"token": "vkk_..."}` exchanges a live token, once, for an `HttpOnly` kiosk cookie, and the bearer header stays for non-browser clients. The cookie mirrors the session cookie (decisions 3 and 4: `__Host-` and `Secure` over HTTPS, a plain name over loopback HTTP, plain HTTP from elsewhere refused with 403 `insecure_transport`) but is `SameSite=Strict`, because nobody follows a link into a wall display. It is checked against the token record on every request, so revocation and expiry sign the display out at its next request. The exchange has the login's protections (JSON only, the origin checks of decision 5, a bounded gate of its own) and answers a refused token after a fixed 1 s. **Precedence:** a browser that sends both a valid session cookie and a kiosk cookie is the person's: someone signed in on that browser outranks the display it is. `POST /api/v1/auth/kiosk/forget` clears the kiosk cookie of the browser that sends it (origin checks apply; the token stays valid elsewhere). Neither endpoint needs a CSRF token: neither changes anything a forged request could exploit, and a kiosk principal is a viewer (an operator before E.45 #7), which changes nothing.

### E.31 Web UI (M4)

The web UI is the static SvelteKit app of ADR-035 in `web/`, served by `vakr-api` (`vakr.api.web`, `vakr.api.web_files`). The guides are [web UI](docs/operations/web-ui.md) for operators and [developing the web UI](docs/development/web.md) for developers. None of these bounds is an operator option.

| Setting or bound | Default | Allowed range or notes |
|---|---|---|
| Build location | `/opt/vakr/share/web` (`InstallPaths.web_dir`, relocated by `VAKR_ROOT`) | `VAKR_WEB_DIR` overrides it for development and tests, as `VAKR_FIELDKIT` does for the field kit; no configuration option (decision 1) |
| Build read at start | at most 2,000 files (not counting `.br`/`.gz` copies) and 64 MiB | constant; a larger or malformed build is refused, logged once (`api.web_unavailable`), and the API serves without pages |
| Script hashes in the manifest | at most 16 `sha256-` sources | constant; anything else in `vakr-web.json` refuses the build |
| Cache headers | `/_app/immutable/*`: `public, max-age=31536000, immutable`; other files and HTML: `no-cache` with a strong `ETag` (304); `/api/`: `no-store` | constant (ADR-035 #4) |
| Single-page fallback | any GET outside `/api/` and `/_app/` that is not a file: `index.html`, 200 | a missing `/_app/` file is 404 with the envelope; `/api/` never reaches this route |
| Content coding | `br`, then `gzip`, from files precompressed at build time | `Vary: Accept-Encoding`; `q=0` refuses a coding |
| Initial JS budget (gzip) | 120 KiB; measured 49.3 KiB (16 files) at M4, 50.6 KiB with kiosk mode, 61.9 KiB with the themes' script (E.53 #8) | the build fails above it (`web/scripts/csp-manifest.js`) |
| Initial CSS budget (gzip) | 16 KiB; measured 1.8 KiB at M4; the themes' three stylesheets add 10.6 KiB, 11.9 KiB in all (E.53 #8) | the build fails above it |
| ECharts chunk | lazy; 154 KiB gzip (461 KiB raw) at M4 | loaded only by the interface page's state timeline; the build fails if it is in the initial bundle (decision 4) |
| Refresh: overview, device and interface lists, high priority, WAN | 30 s | `refetchInterval`; paused while the tab is hidden, one refresh when shown |
| Refresh: device and interface detail, collector health | 30 s | collector health is stale after 150 s at the 60 s default interval (E.3) |
| Refresh: graphs and latency | 60 s | a native point arrives at most once per 60 s poll |
| Refresh: rankings, identity reviews | 60 s | ranking windows end on a 1- or 5-minute boundary (E.28) |
| Refresh: an admin operation while queued or running | 2 s | none once it ended; a list of operations polls at 2 s only while a row is active (decision 16) |
| Sites, tags, groups | cached 5 min, no polling | search runs only when asked |
| Retries of reads | at most 2, after 1 s and 2 s (4 s cap) | only when vakr-api did not answer or answered 502, 503, or 504; every 4xx and 500 is final; writes never retry (ADR-035 #6) |
| Answers kept in memory | 5 min after the last page that used them; refetched on revisit after 10 s | bounds the browser's cache |
| The record behind a form | refreshed like any other while its page is open; not kept for the next visit | the form itself stays on the version it opened until a save or a Reload, so a newer version never replaces what the admin is typing (DB-003) |
| Points per series | full graphs: 1,200 (E.19); interface graph cards: 120 | cards ask only when visible |
| Interface graph cards per page | 12 | UI-016; one bounded request per visible card, never one for all interfaces, and a second one for the errors of a card that a person points at (decision 11) |
| Description on a graph card | at most two lines | the rest is in the tooltip and on the interface's page (decision 19) |
| Return of the layer over a graph after the right-click menu | 500 ms after the pointer moves over the page again | constant (decision 20) |
| Device page: primary interfaces / other interfaces per page | up to 500 (one page) / 25, on request | UI-017 |
| List page sizes | 25, 50, 100 (default), 250, 500 | E.19 |
| Ranking rows | 10 (default), 25, 50, 100 | E.28 |
| Custom graph range | 1 minute to 400 days, ending at most 5 minutes ahead | E.28, checked in the browser and again by the API |
| Page CSP | `default-src 'self'; script-src 'self' 'sha256-…'; style-src 'self'; img-src 'self' data:; font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'` | no `unsafe-inline`, `unsafe-eval`, or `unsafe-hashes`; the other E.30 headers apply too |
| Node.js (build only) | 26.14.0 (26 LTS), pinned exactly in `web/.node-version` (CI's `setup-node`, the release preflight) and by image digest in the package builder; a test keeps the two equal | decision 9 |
| TypeScript | 6.0.3 | decision 9 |
| Kiosk `refresh` | each dashboard's own interval above | 15 s to 1 h, whole seconds; outside it the display shows an error (decision 14) |
| Kiosk `window` (overview, rankings) | `15m` | `15m`, `1h`, `6h`, `24h` (E.28) |
| Kiosk reads per refresh | high priority, WAN: 1; overview (E.62 #27), rankings: 2 | DASH-T06; the high-priority page shows the first 100 interfaces, the WAN page the API's first page, rankings 10 rows each |
| Rotation `every` (time each dashboard is shown) | 60 s | 15 s to 1 h, whole seconds (decision 15) |
| Rotation `pages` | none; required | 2 to 8 names of `overview`, `high-priority`, `wan`, `rankings`, or `dashboard:<uuid>` (decision 17), comma-separated; repeats allowed, so a dashboard can be shown more often; an unknown name is a full-screen error |
| Rotation read-ahead | 5 s before a switch | the next dashboard's reads, made early instead of at the switch: no extra requests |
| Kiosk token expiry warning | 7 days before | shown on the display, so an admin can hand over a new token in time |
| Address parameters that a list page does not know, or whose value it cannot read | 5 named, each cut to 64 characters, and the rest counted | the page ignores them, says so, and shows the list; the API refuses them (E.41 decision 3) |
| Custom dashboards | at most 200 | constant (`vakr.domain.dashboards.MAX_DASHBOARDS`); one bounded list read (decision 17) |
| Dashboard name / description / widget title | 1–80 / 0–500 / 1–80 characters | names unique, compared exactly; one line, trimmed |
| Carrier filter of a widget | 1 to 255 characters | as long as an interface's carrier (E.26, E.41) |
| Widgets per dashboard | at most 24, of which at most 2 rankings (12 before E.61) | rankings scan samples; two keep a `/view` within 12.9's 2 s at the default 15-minute window |
| Pinned interfaces per widget | 1 to 50, distinct, in the admin's order | UI-004 |
| Selection rows (interface or device selection) | 25 | 1 to 100; more matches are counted ("N more"), not listed |
| Ranking widget rows / window | 10 / `15m` | 1 to 25 / `15m`, `1h`, `6h`, `24h` (E.28) |
| Dashboard `refresh_s` | 60 s | 15 s to 1 h; a kiosk `refresh` overrides it |
| Graph cards on a dashboard page | at most 12, first live pinned interfaces in order | the UI-016 bound above, page-wide; 24-hour cards, lazy |
| Requests per dashboard refresh | 1 (`GET /api/v1/dashboards/{uuid}/view`) | plus the lazy graph cards (each at the 60 s graph interval); DASH-T06 |
| Widget schema | 4 (E.61 #3; schema 1 called the `carrier` filter `provider`, E.41) | stored beside the widgets; older JSON is upgraded on read, newer JSON refused (DASH-007, decision 17) |

Decisions taken with the M4 web UI:

1. **Where the build comes from.** The package installs it in `/opt/vakr/share/web` (ADR-025); `vakr-api` reads it once at start. A development or test run sets `VAKR_WEB_DIR=web/build`, following the `VAKR_FIELDKIT` precedent; no `[api]` option was added, because operators never move the build. The Vite dev server proxies `/api/` instead and needs neither.
2. **Requests are looked up, never joined to paths.** The build is read into memory at start, so a request path is a dictionary key: traversal, symbolic links, and files added later cannot be served.
3. **The route announcer and the CSP.** SvelteKit's root component renders its route announcer with an inline `style` attribute, which `style-src 'self'` refuses (a CSP violation on every page). The choice: remove the attribute at build time (`web/scripts/vite-csp-announcer.ts`) and hide the announcer from the stylesheet, rather than allow `'unsafe-hashes'`; the build fails if SvelteKit changes that markup. The build also refuses any HTML with an inline style or event handler, and ESLint forbids `style` attributes in components.
4. **ECharts uses.** One: the interface state timeline (12.5). uPlot draws value series on a time axis and has no series type for spans of discrete states (a Gantt-like row per variable); its timeline demo is not part of the package. ECharts' `custom` series draws it, imported through `echarts/core` with only the custom chart, the grid, and the canvas renderer, and loaded with `import()` as its own chunk. The ECharts tooltip is not used, because its HTML carries inline styles; the segment table gives every value. Every other graph is uPlot: traffic, packets, errors, utilization, the cards, and latency with smoke, median, and loss.
5. **TanStack Virtual is not used.** ADR-035 #7 allows it where a page renders a long, already bounded list. Every list here is an API page of at most 500 rows, which renders without it, and virtualizing would hide rows from screen readers and in-page search (12.8). The package is not a dependency; a later list that needs it can add it.
6. **API additions for 12.3 and UI-017.** 12.3 requires collector and freshness filters on the device list, and UI-017 a device page that lists primary-interest interfaces in full and pages through the others. API v1 lacked both, so `GET /api/v1/devices` gained `freshness` (`fresh`, `stale`, `never`; repeatable) and `collector` (devices that position has evidence for), and `GET /api/v1/devices/{uuid}/interfaces` gained `interest`. The OpenAPI document and the generated types were regenerated.
7. **Contradiction recorded: UI-006 and UI-017 on the device page.** UI-006 put sticky, high-priority, and WAN interfaces first; UI-017 renders the primary-interest interfaces (META-011) in full above the fold and the others on demand. The choice: the upper section is exactly the Primary interfaces, High priority ones among them; sticky and WAN circuits of the Other tier lead the "Other interfaces" section. The graph cards show every interface in one order. Nothing is listed twice. The ranks of E.42, decision 4, give the same result, so the two no longer disagree.
8. **Kiosk tokens and dashboards.** E.30 #6 expected kiosk-token creation with the web UI, but the M4 web task leaves dashboards (UI-004), public dashboards (UI-007), and kiosk tokens out. **Contradiction recorded; choice:** they arrive with kiosk dashboards (UI-013); E.30 #6 now says so. Kiosk tokens and kiosk mode arrived on 2026-10-21 (decision 14); your own dashboards (UI-004) and public dashboards (UI-007, deferred) are still to come.
9. **Toolchain versions.** Node 26 is a Current release, not LTS, on 2026-10-21, so the pin is the 24 LTS line: 24.22.1 since 2026-10-21's release preparation (24.22.0 before, while 24.22.1 had no Docker image), in `web/.node-version`, the package builder (by digest), and on the release host. Node 26 became LTS on 2026-10-28, and the pin moved to 26.13.1 on 2026-11-26 and to 26.14.0 on 2026-12-03, in the same places. TypeScript 7.0 is out, but SvelteKit 3.1 (peer `^6.0.0`; 3.4 stops with `typescript_compiler_api_missing`), svelte-check, and typescript-eslint support only up to 6.x, so TypeScript stays at 6.0.3; `openapi-typescript` declares TypeScript 5 as its peer and runs with 6 through an npm `overrides` entry. `tools/check-updates` reports both.
10. **Units in tables and graphs.** Graph axes, summaries, and exports use the API's SI units (`Mbit/s`, 12.6). Table cells show the API's `Reading.text`, which uses the TUI's shorter `Mb/s`, so the web UI and the TUI say the same thing; 12.6's unit rule is about graphs.
11. **One request per graph card.** UI-016 asks for a compact traffic/error card per interface. A card draws traffic and states the current errors in words, so a page of 12 cards costs at most 12 bounded requests, not 24; the interface page has the full error graph. Since 2026-12-13 a card reads its error graph too, as bounded as its traffic, the first time a person points at it (decision 19).
12. **Contract gap found: ranking coverage.** `CoverageView.complete` and `label` are dataclass fields with `init=False`; the answers carry them, but the OpenAPI document omits them. The UI derives both from `valid` and `expected` and reads only documented fields; the schema fix belongs to the API and is left for the next API change.
13. **No SBOM.** *Replaced by E.52 #13: each release has an SBOM.* ADR-035 #17 lists bundled packages in the SBOM, but the repository generates none yet. The build records the bundled packages instead (`bundled` in `vakr-web.json`, from the client chunks' modules); `web/scripts/check-licenses.js` holds them to a permissive allowlist and fails when `packaging/copyright` does not name one, and the package ships their licence and notice files in `/opt/vakr/share/doc/web-licenses/`.
14. **Kiosk mode (UI-013).** `/kiosk/overview`, `/kiosk/high-priority`, `/kiosk/wan`, and `/kiosk/rankings` show the built-in dashboards chrome-less: no navigation, no sign-in or sign-out, no admin links, larger type, and rows and names as plain text (a stray tap must not navigate a wall display away). They render the same tables and panels as the normal pages; a kiosk context turns their links into text. Each shows "Data as of HH:MM:SS · refreshes every N s". A refresh keeps the answer on screen and updates rows in place (no loading notice, no flashing, focus kept); a failed refresh keeps the rows with the pages' stale note (UI-015). Displays are set up at `/kiosk/setup` by pasting the token once (E.30 #17); there is deliberately no `#token=` or query form, so a token never lands in history, bookmarks, or a synced profile. A 401 at any request (the token expired or was revoked) drops the data and fills the screen with what to do; under `/kiosk` the app never redirects to the sign-in page. A kiosk principal is a viewer (E.12, E.45 #7): it can read every page a viewer can, if someone navigates there. A value out of bounds or an unknown dashboard is a full-screen error, never a silent fallback, because a display is configured once and then left.
15. **Dashboard rotation (owner decision 2026-10-21).** `/kiosk/rotate?pages=overview,wan,rankings&every=60` shows the named dashboards in turn. Only the dashboard on screen is mounted, so only its reads poll, each at its own interval (or the kiosk's `refresh`); rotation adds no load beyond the visible page (DASH-T06). Five seconds before a switch the next dashboard's reads are made ahead, so it appears with its data instead of a loading notice; they are the reads it would make at the switch, so the total is unchanged. The switch replaces one dashboard with the next in one update, without a transition, so nothing slides or flashes and `prefers-reduced-motion` has nothing to reduce. The header says "2 of 3 · next: WAN circuits in 40 s" (not a live region; the switch itself is announced politely). Rotation counts only time the tab is visible, and a Pause rotation button stops it. The freshness line, the stale note, and the signed-out screen behave on every rotated dashboard exactly as on a single one.
16. **Manual rediscovery in the web UI (DISC-003, 2026-10-21).** The device page shows admins a "Rediscover now" button with the device's newest operation: queued, running, or how it ended (the counts of E.32, or the reason). Operators never see it, and the API refuses them anyway. While the operation is active the button is disabled and the page polls it every 2 s; when it ends, the device's data is refreshed. The Admin page lists the newest 25 operations.
17. **Custom dashboards (UI-004, DASH-006, DASH-007, DASH-010; 2026-10-21).** Admins define dashboards; everyone signed in, kiosk displays included, views them. *Amended by E.61: a dashboard is a custom page now, with more kinds of section, and operators make them too.*
    * **The record.** A metadata record (migration `0005_dashboards`, metadata schema 5, `DashboardRepository`, contract `tests/contract/contract_dashboards.py`): UUID, unique name, description, `refresh_s`, an ordered list of widgets, `managed_by` (META-008), `visibility`, `widget_schema`, created and updated by and at, and `version` for optimistic concurrency (DB-003: a change based on an older version is 409, never a silent overwrite). Dashboards are presentation, not inventory, so DELETE removes the row (no archive); the audit record keeps the name. Edits never move the collection change counter, so the collector never reloads its inventory for one.
    * **Widgets (schema 3; E.41 and E.42 say what each step changed).** `pinned_interfaces` (UI-004: up to 50 interfaces across devices, in the admin's order, optionally with graph cards), `interface_selection` (site, region, tag, group, carrier, WAN, or interest filters; at least one), `device_selection` (site, region, tag, or group; status order), and `ranking` (top utilization or top errors within the same filters; the ranking queries already accept that scope, so it costs what the rankings page costs). Widgets name inventory by UUID only, so a rename never breaks a dashboard. A `region_id` covers every region inside it (META-014). A write that names an interface, site, region, tag, or group that does not exist is 422 with the widget's field path. A pinned interface that is later retired, or that a restore no longer holds, keeps its place with "retired" or "no longer exists" and no values; it never disappears silently and never fails the dashboard.
    * **Schema upgrades (DASH-007).** Widgets are stored as JSON beside the schema that wrote them. `vakr.domain.dashboard_upgrades.UPGRADES[n]` turns schema-*n* JSON into *n + 1*; reading older JSON applies the steps and the next write stores the current schema. JSON from a newer schema than the release knows is refused as unusable, not guessed at.
    * **One request per refresh (DASH-T06).** `GET /api/v1/dashboards/{uuid}/view` resolves every widget server-side with the services the built-in pages use, for one position (MPOS-008), within the bounds above; the page adds only its lazy graph cards. The page refreshes at the dashboard's `refresh_s`.
    * **Kiosk.** `/kiosk/dashboard/{uuid}` shows a custom dashboard chrome-less, with decision 14's freshness, stale, and signed-out behaviour; rotations accept `dashboard:{uuid}` entries (decision 15's bounds unchanged) and read a custom dashboard's `/view` ahead like a built-in one's reads. A deleted dashboard, or an entry that is not `dashboard:` plus a UUID, takes the whole screen. The kiosk chooser lists custom dashboards.
    * **Gaps recorded.** File-managed dashboards (`/etc/vakr/dashboards.toml`, 11.1, META-008): every dashboard is API-managed in this release, and the stored `managed_by` lets file-managed ones arrive without a migration. Public publication (`POST /api/v1/dashboards/{uuid}/publish`, 14; UI-007) stays deferred with public dashboards (27.4), so `visibility` is always `private` and the route is not offered. No dashboard CLI: admins use the web UI or the API (the socket's admins included).
18. **Manual screen-reader review: a follow-up action (WEB-T08, WEB-T09, UI-011; 2026-10-21).** *Replaced by E.50 #23: the manual pass is dropped, and the automated checks stay.* The automated part of WEB-T08 and WEB-T09 runs on every change. The manual part is written as a script, [screen-reader review](docs/development/screen-reader-review.md): every core workflow, the kiosk display, the page states, and non-colour state, with what each step must announce, run with NVDA or Orca and with VoiceOver. **It has not been run: no screen reader was available on 2026-10-21.** It stays an open follow-up action until a tester runs it and records the results. It must be done before MVP acceptance (section 26, criterion 8). UI-011, WEB-T08, and WEB-T09 stay at their automated status until then. TEST-015's formal WCAG audit remains deferred past MVP (27.4).
19. **A graph card's numbers, order, and heights (UI-016; the Architect, 2026-12-13).**
    * **The numbers follow the cursor.** In, Out, and Errors are the latest reading. While the pointer is on the graph or its slider is in use, they are the values at that moment, named in the place of the slider's words. They come back when the pointer or the slider is left. A gap shows "—", never 0.
    * **Errors have two units, so two labels.** The latest reading counts errors since the sample before ("Errors 2/0"). A graph has errors per second ("Errors/s 0.033/0"). Both are inbound/outbound.
    * **One order, one height.** A card has its name, its numbers, its description, then the graph and the slider. The parts of the cards in one row share their heights (CSS subgrid), so a long description moves no graph out of line.
    * **The zone is named once above the cards,** not in each (TIME-003, TIME-T09).
20. **"Save image as" and "Copy image" on a graph (the Architect, 2026-12-13).** In Edge, both did nothing. Reproduced in Chromium 160: uPlot lays a transparent layer over its drawing. The browser looks through the layer to build the right-click menu, but when an entry is chosen it looks only at what is on top, finds no picture, and stops. The layer now steps aside once the menu opens. The drawing also gets the page's background colour, so a saved picture is readable in any viewer. It holds the drawing alone: the interface's name, the range, and the legend are text of the page.

### E.32 Admin operations (M4)

Asynchronous admin requests (API-011), of which this release has one kind: the manual rediscovery (DISC-003, DISC-010). `POST /api/v1/devices/{device_uuid}/rediscovery`, the device page's button, and `vakr inventory rediscover` all call `vakr.operations.OperationService`; `vakr-collector` claims and runs them (`vakr.app.collector.operations`). Records live in the metadata table `operation` (migration `0004_operations.sql`). The guides are [inventory: rediscovering a device now](docs/operations/inventory.md#rediscovering-a-device-now) and [API](docs/operations/api.md).

| Setting or bound | Default | Allowed range or notes |
|---|---|---|
| Active operations (queued or running), all devices | 1,000 | constant (`vakr.operations.limits.MAX_ACTIVE`); a request beyond is refused (409 `refused`, CLI exit 1) |
| Active operations per device and kind | 1 | a second request answers 200 with the active one; a partial unique index enforces it in SQL too |
| Pickup | within one `change_poll_s` pass (5 s) when a discovery slot is free | the collector reads at most 100 queued rows per pass, oldest first, and claims only as many as `discovery_concurrency` (2) has free |
| Queued without a claim | 1 h, then `expired`: "no collector picked this up within 1 h; is vakr-collector running?" | checked on every read and every collector pass; replaced by E.48 #16: the hour runs from the newest claim of any operation |
| Running when the collector stopped | `failed`: "the collector restarted during the rediscovery" | at the collector's next start, 100 rows per statement |
| Finished operations kept | 30 days, at most 10,000 rows | purged hourly by the collector, 500 rows per statement and at most 10 statements per pass, oldest first; one batch also at each request |
| Error text / requester name | 500 / 128 characters | longer text is cut; a newline becomes a space |
| Result counts | 0 to 1,000,000 each; duration up to 1,000,000 s | interfaces, new, renumbered (confident or probable), missing, identity reviews opened, capability changes, partial |
| `vakr inventory rediscover --wait` | reads every 1 s; `--timeout` 300 s | 1 s to 3,600 s; exit 0 succeeded, 1 refused or failed, 3 expired, timed out, or no collector reporting |
| `vakr inventory operations --limit` | 20 | 1 to 500 |
| List page | E.19 (100, at most 500) | newest first by `(requested_at, id)` |

Decisions taken with the M4 admin operations:

1. **Generic records, one kind.** API-011 names rediscovery, import, projection rebuild, and maintenance. The record carries a `kind` (only `rediscovery` now), a state, the requester, the claiming collector, a bounded result, and a bounded error, so later kinds add a value, not a table. States move one way: `queued` → `running` → `succeeded` or `failed`, or `queued` → `expired`; a trigger refuses any change to a finished row.
2. **Claimed by compare-and-set.** A collector moves an operation from `queued` to `running` with an update on `version`; of two collectors that try, exactly one commits and the other leaves it alone. In the MVP every position polls every device; with two positions (M5) the first position to claim runs the walk, and its result is written where every discovery is written.
3. **Refused before queueing.** A device that is disabled or retired, has no SNMP credential, or is `icmp_only` (by override or by `polling.reachability_strategy`) is refused with the reason, because no collector would discover it and the request would only expire. A device a collector does not discover when it comes to claim it (it changed meanwhile) is claimed and failed with the reason, once the collector has its first plan.
4. **The same discovery path.** A manual rediscovery goes through the scheduled one's runner: reconciliation, persistent identity, the identity-review cases, and capability refresh (DISC-009) are unchanged. It waits for a discovery of the same device that is already running, then runs, so the result is fresh. A success restarts the device's rediscovery interval (DISC-002); a failure counts toward the backoff like any failure.
5. **No API worker waits (DISC-010).** The request stores the operation and answers at once; the API, the CLI, and the web UI follow its record. The collector's pass runs in a worker thread, beside the inventory watch.
6. **Audited at the request (SEC-018).** Each request, including one that joins the active operation, appends `device.rediscover` with the requester (one event for a request of many devices: E.48 #15): the username, `local:<account>` on the socket, or `cli:<login>` (with `(sudo)`). The outcome is the operation record; identity changes the walk makes are audited as every discovery's are (`discovery.reconcile`).
7. **Operations are not inventory.** They never move the metadata change counter, so following one never makes the collector re-plan, and they are deleted after 30 days, unlike inventory records (META-009 does not apply to an operational log).
8. **Gaps.** Scheduled rediscoveries are not recorded as operations or events. Cancelling a queued operation is not offered (replaced by E.49 #20: operators and admins cancel one); it expires after an hour if no collector takes it (replaced by E.48 #16: an hour after the later of its request and the newest claim of any operation).

### E.33 Self-metrics (M4)

`GET /api/v1/metrics` on `vakr-api` answers vakr's own figures in the Prometheus text format (OBS-001, OBS-004, OBS-005, OBS-007): the API process, the collector, the inventory, and the databases, in one scrape. The operator guide is [self-metrics](docs/operations/metrics.md); every family, its type, and its fixed label values are in `vakr.metrics.catalog_api` and `catalog_collector`, and a test keeps the guide's table equal to them.

| Setting or bound | Default | Allowed range or notes |
|---|---|---|
| Endpoint | `GET /api/v1/metrics`, viewer role (any signed-in role) | never anonymous (401); on the node the socket (root, `vakr-view`, `vakr`); through the proxy a kiosk token as `Authorization: Bearer` |
| Format | text exposition 0.0.4, `text/plain; version=0.0.4; charset=utf-8` | written by `vakr.metrics.exposition`; no runtime dependency |
| Collector snapshot | `<run dir>/collector-metrics.json` (`/run/vakr`), written at start and every 15 s, mode 0640 `vakr:vakr`, temporary file then rename | removed at a clean stop; the collector unit's `ReadWritePaths` gains `/run/vakr` |
| Snapshot stale after | 45 s (three intervals) | constant; then `vakr_collector_metrics_up{reason="stale"} 0` |
| Snapshot size | 1 MiB and 2,000 samples | constant; beyond is `too_large` or `corrupt` |
| Snapshot time ahead of the API's clock | at most 60 s | more is `corrupt`: the clocks disagree, so it is not called fresh |
| Snapshot read by the API | at most every 2 s | constant |
| Inventory and database figures | read at most every 15 s, one refresh at a time | constant; any number of scrapers costs one database pass per period |
| Series per scrape / answer size | 2,000 / 512 KiB | a family crossing either is left out with every family after it, and `vakr_metrics_truncated` is 1; about 400 series and 40 KiB are typical |
| Summary windows | 4,096 samples per poll latency and for ingestion latency, 2,048 per step, 1,024 per API route group | p50/p95/p99 by nearest rank (E.17 #13) over the window; `_sum` and `_count` since the process started |
| Event-loop lag period | at most 60 s | the largest lag of the current period, as in the collector-health observation |
| Label values | fixed sets (`vakr.metrics.catalog_spec`); `version` must match `[0-9A-Za-z.+~-]{1,64}` | no device, interface, user, address, path, or token ever appears |

Decisions taken with the self-metrics (2026-10-21):

1. **Protected by authentication, not by a listener.** OBS-005 asks for an endpoint "bound to localhost or otherwise protected by default". The endpoint sits under `/api/` and needs a role (viewer or more), so the reverse proxy forwards nothing new without a credential (OBS-T02), and no second port or firewall rule is needed. On the node, agents use the Unix socket; a remote Prometheus scrapes through the HTTPS proxy with a kiosk token. **Gap:** a metrics-only credential; a kiosk token reads everything a viewer can.
2. **No exposition dependency.** The text format is small, and the two processes share figures through a file anyway, which is what `prometheus_client`'s multiprocess mode would need too. `vakr.metrics.exposition` writes it, refusing invalid names and never writing a non-finite value.
3. **The collector writes a snapshot; the API reads it.** The collector gets no listener. Its figures are read on its event loop, where the counters live, and written by a worker thread. The rolling summaries live in `vakr.logic.window`, pure logic the scheduler, the ingester, and the metrics share.
4. **All or nothing, never zero (invariant 1).** A snapshot is used only if every catalogued family in it is valid; otherwise every collector series is absent and `vakr_collector_metrics_up` is 0 with the reason (`missing`, `stale`, `too_large`, `unreadable`, `corrupt`). Families the catalog does not know are skipped, so a collector one release ahead of the API during an update still shows what both know. Inventory trouble is `vakr_state_metrics_up{reason="metadata_unavailable"} 0` with no counts. Any value not measured yet is absent.
5. **Counters per process lifetime.** `_total` counters run from the start of their process, and `vakr_process_start_time_seconds` makes a restart's reset visible.
6. **Overload is the collector's state (OBS-003, OBS-T03).** `vakr_collector_state{state=...}`, the capacity misses, and the late and missed polls show it; there is no per-device series to turn Down.
7. **Bounded cardinality.** Each label value comes from a fixed set, copied as strings so `vakr.metrics` imports no scheduler or domain module; a test keeps each copy equal to its enum. Request paths map to twelve route groups and status codes to a fixed list (`other`, and `none` for an abandoned request). Sign-in failures and throttling are `vakr_api_requests_total{group="login",code="401"|"429"}`.
8. **Per-protocol figures from the poll records.** Step outcomes and durations (ICMP, SNMP Stage 1, fallback, Stage 2) and ICMP probes sent and answered are counted from each emitted poll record (`vakr.scheduler.step_stats`), without touching the steps. SNMP PDUs are not counted one by one; the step status is the SNMP result.
9. **Database figures reuse the checks.** Rollup lag and waiting age, and the ranking projection's missing data, are the performance data of the `rollups` and `rankings` checks of `vakr check health`, so a graph and an alert never disagree. Those checks read the install from the environment, as `vakr check health` does.
10. **No `metrics` check in `vakr check health`.** The snapshot is readable by the `vakr` group only, so a monitoring account in `vakr-view` could not run it, and the `services` and `spool` checks report a collector that failed. Not added.
11. **OBS-006 in part.** `vakr_collector_interval_seconds` gives the configured default and the shortest and longest effective interval planned. **Gap:** per-device configured versus effective intervals and the reasons for degraded behaviour stay in the health views, not the metrics.

### E.34 Parallel-run comparison (MVP-ACC-03, MVP-ACC-04)

*Replaced by E.50 #22 (2026-12-20): MVP-ACC-03 and MVP-ACC-04 are no longer MVP criteria. E.51 #26 removed the tooling below. This section keeps the record of what it did.*

During the parallel run, three pieces turn MRTG, SmokePing, and vakr data into acceptance evidence. On the vakr node, `vakr acceptance export` writes vakr's native measurements (`vakr.query.parallel_*`). On each production host, the field kit's `mrtg`, `smokeping`, and `acceptance` profiles collect MRTG's and SmokePing's data and run the export. On the development host, `tools/acceptance` merges the bundles and writes the report. The operator guide was the parallel-run part of `docs/operations/field-data.md`, and the method was explained in `docs/development/parallel-run.md`; both went with the tooling (E.51 #26). The traffic and latency rules are in `tools/acceptance/acceptance.toml`. The export bounds are constants in `vakr.query.parallel_export` and `parallel_targets`, and the collection bounds are constants and options of the field kit. None of them is a vakr configuration option.

| Setting or bound | Default | Allowed range or notes |
|---|---|---|
| Export window (`vakr acceptance export --window`, `--end`) | the last 50 h | at most 31 days (the native retention plus one day), ending at most 5 min in the future |
| Export rows (`--limit`) | 5,000,000 interface samples and ICMP cycles together | 1 to 20,000,000. ICMP cycles are written first. `export.json` says when the budget stopped the export, and the command then exits 3 (incomplete), as every `vakr acceptance` command does. |
| Targets file (`--targets`) | at most 20,000 targets, 4 MiB, and 1,000 characters per line | JSON or plain-text lines. A malformed line is refused by its line number. Targets that match nothing are listed in `export.json`. |
| Inventory read by one export | E.29: 5,000 devices and 2,000 interfaces per device | more is reported as truncated |
| Collection cadence during the run | daily | At least every 48 h. MRTG's `.log` keeps 5-minute rows for about 50 h (600 rows), MRTG's RRDs for 66.7 h (800 rows), and SmokePing's default Database for 84 h (1,008 rows). |
| Field kit data window (`--compare-hours`) | 50 h | 1 to 744 h. Each `rrdtool fetch` is clipped to what the finest `AVERAGE` archive still holds. |
| MRTG and SmokePing targets (`--max-targets`) | 5,000 per profile | 1 to 20,000 |
| Configuration read | MRTG: 200 files, 16 MiB, `Include` 8 deep. SmokePing: 100 files, 8 MiB, `@include` 8 deep. | Anything beyond is noted by file name and not read. |
| One MRTG `.log` file | 4 MiB | a larger file is a step error |
| One `rrdtool` call | 30 s | |
| DNS lookups for aliases | 3 s per name, 60 s overall, 16 at a time | A name that does not resolve in time has no address alias. |
| Application export run by the kit (`--acceptance-max-rows`) | 3,600 s within `--time-budget`, 5,000,000 rows | |
| Credentials redacted by text search | 4 characters or longer | Shorter ones are kept out of the bundle by the allow-lists only (decision 6). |
| Traffic tolerance | ±2 % of MRTG's value, in each direction | MVP-ACC-03 |
| Window compared | 300 s | Other rows (MRTG's 30-minute rows, coarser RRD rows) are not compared. |
| Coverage required | 90 % of the effective window | Less is excluded as `vakr_gap`, `device_restart`, or `ifindex_changed`. |
| MRTG poll-phase search | the phase of MRTG's last run (`.log` counter line, RRD `last_update`) ±60 s, in 5 s steps; the whole step when unknown | one phase per target, shown in the report |
| Run jitter allowance | ±30 s around the estimated phase | explains a window (`mrtg_run_jitter`) |
| `.log` rounding allowance | 8 bit/s (1 byte/s) | explains a window (`mrtg_rounding`) |
| Windows or rows for a verdict | 288 (one day) per interface or SmokePing series | fewer is `insufficient` |
| RTT tolerance | ±1 ms or ±5 % of SmokePing's median, whichever is larger | MVP-ACC-04 |
| Loss consistency | rates differ by at most 0.5 percentage points, or by at most 3 standard errors of the difference of two proportions | |
| High-loss share | 50 % of a row's probes | `loss_burst`. Total loss on one side and less than 50 % on the other is `loss_outage`. |
| Windows listed per subject in the Markdown report | 40 | The JSON report lists every one. |
| Bundles read | 1,000 | the newest by `created_utc` are kept, never by the text of the name (ADR-039) |
| Times in the Markdown report | America/New_York (`[report] timezone`) | each time names its zone; the JSON report keeps UTC (ADR-039) |

Decisions taken with the parallel-run comparison (2026-10-27):

1. **MRTG's window, rebuilt.** rateup and RRD both store the time-weighted average of MRTG's per-poll rates over each aligned window. With polls at phase `d` after each boundary, window `T` holds `d/300` of the poll interval ending at `T−300+d` and the rest of the one ending at `T+d`. The comparison computes exactly that from vakr's per-sample rates, assuming each rate held over its sample interval (RATE-001). It estimates `d` once per target, as the phase that minimises the median relative error near the phase of MRTG's last recorded run. This is the alignment MVP-ACC-03 allows, not tuning: there is one phase per target, it is reported, and per-window variation beyond ±30 s is not absorbed.
2. **MVP-ACC-03 is per window.** A window agrees when both directions are within ±2 %. A window outside the tolerance gets the first category that applies: `ifindex_changed`, `device_restart`, `counter_wrap_32`, `maxbytes_clip`, `mrtg_rounding`, `mrtg_repeat` (MRTG repeated its previous value while vakr's traffic moved, as MRTG does after a failed poll without `unknaszero`), `mrtg_unknown_as_zero`, `mrtg_run_jitter`, `edge_burst` (the difference fits within the change of traffic inside a vakr sample that straddles MRTG's poll time), or `unexplained`. An interface passes with at least 288 compared windows, total volume within ±2 % in both directions, and no `unexplained` window. Otherwise it is `review` (only unexplained windows), `fail` (volume), or `insufficient`. The report counts every category, so a reviewer sees how much each explanation carries.
3. **MVP-ACC-04 is per series.** The criterion speaks of the median, so a series passes when the median of its row medians agrees within the tolerance, the loss rates are consistent, and no row is a `loss_outage`. Row disagreements are categorised (`loss_burst`, `high_variance`, `round_blend`, `unexplained`) but do not decide the verdict. vakr's probes are pooled per SmokePing row, from the cycles that started in that row. SmokePing takes the upper middle value for an even count; vakr uses the ordinary median (9.3). The two agree for 25 pooled probes. SmokePing's RRD averages two rounds into a row when its updates are not on the step boundary (GAUGE data sources); `round_blend` names that.
4. **Vantage point.** The report names the host each tool measured from: the SmokePing master's host or the slave's name, and vakr's host and collector. It warns when SmokePing did not measure from vakr's host, because MVP-ACC-04 requires the same vantage point.
5. **Matching.** Devices match on aliases: name, first label, poll address, and the addresses vakr's ICMP cycles probed. On the MRTG and SmokePing side the aliases are the configured host, its first label, and the addresses it resolves to on that host. An `ifIndex` target matches the interface whose samples were read from that `ifIndex`, and only those samples are compared (invariant 6). Names, addresses, and MACs match on the interface's current values. An ambiguous match is reported, never merged. `%type` lookups, arithmetic, scripts, `gauge`/`absolute` targets, and OIDs other than one interface's octets are listed as not comparable.
6. **Credentials.** The field kit reads MRTG and SmokePing configuration during preflight and keeps only allow-listed settings. It never keeps raw configuration, `SnmpOptions`, `SetEnv`, page text, probe passwords, RADIUS secrets, alert addresses, or URL credentials (FIELD-004). Every community and SNMPv3 user, and every value of a credential-like SmokePing setting, is also redacted from every member when it is 4 characters or longer. Shorter values would rewrite ordinary words and numbers, so they are kept out by the allow-lists only. The redaction corpus is `tools/fieldkit/testdata/compare`.
7. **Pseudonyms across two hosts: one key per collection (owner, 2026-10-27).** Joins survive `--pseudonymize` because table members are pseudonymized column by column with the same keyed rules on every host. That holds only when every host uses the same pseudonym key, so the key is part of the collection effort: when a collection is pseudonymized, every host that takes part, primary or secondary platform (the vakr positions and the MRTG and SmokePing host), uses the one key. Copy `~/.config/vakr-fieldkit/pseudonym.key` (mode 0600) from the host that created it to each of the others before their first pseudonymized run. The key never leaves those hosts (FIELD-005). Each run's final line shows the key id, so the operator can compare the hosts on site, and the report says when the bundles' key ids differ. **Gap:** an IPv4 pseudonym collision (`ipv4_collisions` in the manifest) can give one address different pseudonyms in the two bundles, and that device then does not match.
8. **MRTG's Ethernet-address form.** MRTG selects an interface by Ethernet address with `!00-1a-2b-3c-4d-5e:`. A leading `-` is not a MAC form: it swaps in and out, and it combines with any form. The milestone plan wrote the form as `-mac:`; the parser follows MRTG's documented syntax. Recorded for the owner.
9. **Two hosts without a shared configuration.** When MRTG and SmokePing run on another host, the `acceptance` profile exports every interface and device within the row budget, or the list in `--acceptance-targets FILE`. At the MVP workload a full 50-hour export is about 4.8 million samples (roughly 250 MB uncompressed). Pass `--max-bytes` large enough, or a targets file.
10. **Not compared, and why.** MRTG `Interval` values other than 5 minutes are compared only at 300 s. MRTG's `bits`, `perminute`, and `perhour` options change only the display (the files hold bytes per second), so they need no conversion. MRTG's 30-minute and coarser rows are not compared. A SmokePing slave's series is compared as its own series and flagged with its vantage point.
11. **Only pseudonymized reports are committed (owner, 2026-10-27).** The repository is public, and a report built from clear bundles names production devices and their addresses. The JSON report carries `pseudonymized` (true only when every bundle used shares one pseudonym key) and the Markdown report says the same under its title. The tool writes into the git-ignored inbox by default and refuses to write a report from clear or mixed bundles anywhere else (exit 2). `tests/unit/test_evidence_reports.py`, part of `make check`, fails when a tracked parallel-run report is not pseudonymized. Collect the parallel run with `--pseudonymize` on every host, with one shared key (decision 7).

### E.35 Acceptance reports (MVP-ACC-01, MVP-ACC-02, MVP-ACC-10, M6)

`vakr acceptance schedule`, `gaps`, and `coverage` compute MVP acceptance evidence on the production node from its own telemetry and inventory, per collector (MPOS-008). They are read-only, read through the acceptance port (`vakr.ports.telemetry.acceptance`, contract `contract_acceptance`) and the metadata ports, and live in `vakr.query.acceptance*`; the constants are in `vakr.query.acceptance_limits`, and none is an operator option. The operator guide is [acceptance reports](docs/operations/acceptance.md). No migration was needed: the reports use what poll records, health reports, rollups, the spool's incident log, and the audit log already hold.

| Definition, threshold, or bound | Value |
|---|---|
| Windows | `schedule` 7 d, `gaps` 14 d, `coverage` events 14 d by default; 1 h to 30 d (native retention); every window ends 5 min before now, so records still in the spool are not gaps (E.24) |
| On time | Start within ±5 s of the scheduled time; at least 99% of the counted slots (27.6) |
| Counted slot | Every slot of every device that vakr polls, whatever the device answered, Maintenance included, except a slot skipped because the device's previous poll was still running (`missed_overrun`, SCHED-012). A slot not attempted for capacity counts against the share (collector capacity is what MVP-ACC-01 tests). *E.50 #28, built by E.51 #25. It replaced the healthy-device slot: not `MAINTENANCE`; neither the poll nor the device's previous poll that started (within 2 intervals) ended `PARTIAL` or `FAILED` without `COLLECTOR_DEGRADED`, or ran longer than its interval.* |
| Overlap | A poll started before the same device's previous poll completed, or a slot recorded twice; 0 allowed |
| Drift | Least-squares slope of the daily (UTC) median start offset, and of the daily median slot phase (each slot against the device's first slot in the window, modulo the interval), each at most ±100 ms/day; judged over at least 7 days with at least 60 counted polls each, else `incomplete` |
| Workload | Every counted poll at the 60 s reference interval; devices and interfaces (from the newest health report) shown against 100 and 1,600 (27.2) for comparison only |
| Slot timeline | Poll records plus the record-less slots between consecutive records more than 1.5 intervals apart (E.19), before the first, and after the last; 60 s slots for a device with no record |
| Collector silent | Health reports more than 150 s apart: max(2.5 × 60 s, 60 s + 30 s), the E.3 rule at the E.27 health cadence |
| Spool full | A health report within one interval of a not-attempted slot showed `spool_used_pct` at or above 95 (the E.24 exhausted threshold) |
| Gap causes | `collector_stopped`, `collector_busy`, `collector_fault`, `storage`, `telemetry_loss`, `poll_overrun`, `device_unreachable`, `snmp_timeout`, `snmp_error`, `admin_state`, `not_yet_discovered`, `interface_down`, `interface_not_up`, `inventory_change`, `unexplained` (decisions 3 and 4) |
| Interface status record (schema 4) | `InterfaceStatusObservation` (`interface_status`): an interface's admin and oper status, written at Stage 1 when the pair differs from the last one this collector process recorded, and for every interface at its device's first Stage 1 after the collector starts (`baseline`). A status holds until the interface's next record from the same collector. It is not a sample: no rate, no zero, never in series, rollups, or rankings (E.27 #7 stands) |
| `interface_down` | A slot whose poll answered SNMP but did not sample the interface, while its newest status record at or before that poll (looked back up to 30 days) says not up/up |
| Inventory change near a gap | An audit event about the device, or an `inventory.apply`, within 2 intervals of an otherwise unexplained stretch |
| Monitored interface | Lifecycle `active`, on a device that is enabled or in maintenance and polls SNMP |
| Coverage ranges | 1 h, 24 h, 7 d, 30 d from native data; 400 d from 15-minute rollups (E.28 `auto`); families traffic, packets, errors (in or out has a value) |
| Coverage states | `data`, `gap` (the family exists elsewhere), `pending` (400 d: data newer than the rollup frontier, or an interface under 1 h old), `missing` (no value anywhere; fails) |
| Events | Samples flagged `BASELINE_UPTIME_RESET`, `BASELINE_DISCONTINUITY`, `BASELINE_DECREASE`, or `BASELINE_WIDTH_CHANGE`; a reload is an SNMP result with `RESET_DETECTED`, found through its quarter-hour's ICMP rollup flag (RET-006) |
| Spike | An event sample with a rate, an over-capacity sample (`RATE_EXCEEDS_CAPACITY`) among the next 2 samples, or a monitored interface whose first sample within 10 min after a reload has a rate or no invalidating flag; 0 allowed |
| Rows listed | 1,000 per collector by default, 1 to 10,000 (`--limit`); summaries count every row; unexplained gaps and spikes are listed first |
| Read bounds | 100,000 marks per port call; 5,000 devices, 5,000 interfaces per device, 10,000 audit events, 50,000 health reports, and 3,000 loss incidents per report; 100,000 SNMP results per device for interface gaps. A read cut short makes the report `incomplete`, never `pass` |
| Verdicts and exit status | `pass` 0, `fail` 1, usage 2, `incomplete` or unreadable data 3; the text ends with `RESULT <criterion>: PASS`, `FAIL`, or `INCOMPLETE` |
| Field kit | The `vakr` profile runs all three with `--json` (FIELD-002), within its 120 s per command |

Decisions taken with the acceptance reports:

1. **Rollups find the quarter-hours worth reading.** Native samples of 1,600 interfaces for 14 days are too many to read in two minutes (ADR-021: 4 µs per cold sample). A subject's samples are counted per bucket from rollups before the rollup frontier (a bucket every subject has finished, E.10) and natively after it; only buckets holding fewer samples than the device had polls that ran are read natively, and one missing sample whose slot's sample landed just past the boundary is not suspect. Discontinuities are found the same way, from the rollup quality union. Measured on the Compact adapter, warm, scaled to the MVP workload with both positions: about 25 s (`schedule`, 7 d), 60 s (`gaps`, 14 d), and 35 s (`coverage`).
2. **"Healthy device" is judged from the poll records,** not from ICMP state. A device that answers nothing completes its poll in about 2 s, so leaving it in only makes the measure stricter, and reading every ICMP result would double the cost. Owner review requested. *Replaced by E.50 #28, built by E.51 #25: the report counts every poll of every device that vakr polls, and the Architect closed the review.*
3. **Inventory facts explain a record-less slot first.** A device not created yet, or disabled since before the slot, expected no poll, whatever the collector's state; then a loss incident, then collector silence. A peer collector's silence that lasts to the end of the window is `storage` (not replicated yet), never the devices being down (MPOS-006, invariant 2).
4. **Evidence vakr does not hold.** Admin-state history is not kept (only the current state and when the device last changed), so a disable-and-enable inside the window is explained only through its audit entries. A not-attempted poll does not record why; the spool fill level separates a full spool from a busy collector. (The two limits recorded here first, a link flap on an answering device and lifecycle judged only at discovery, are closed by decisions 5 and 6.)
5. **Interface status records, transitions only (owner approval 2026-10-27).** A record per interface per poll would cost as much as the traffic samples 27.3 sizes; changes plus a baseline per collector start explain every gap at a fraction of it. Measured on the Compact adapter: 170 bytes per record, table and both indexes included. At the MVP workload with a pessimistic rate (4,000 discovered interfaces re-baselined by one collector restart a day, and every one of the 1,600 active interfaces going down and up once a day) a collector writes 7,200 a day; with both positions on a node and 30 days of native retention that is 432,000 records, about 73 MB per node, 0.18% of the 40.1 GB envelope (27.3). The worst case, an interface flapping at every poll, costs one record per poll for that interface, as much as its traffic samples would.
   - **Storage (E.21).** Telemetry migration `0004_interface_status.sql` is additive: one table `obs_ifstat_hot`, keyed `(series_key, collector_key, ts_us, observation_uuid)` for per-interface reads, with indexes by time and by `(device_key, poll_uuid)`. The family is never moved to day partitions, because a new partition template is breaking (E.14); retention deletes its rows behind the native horizon, at most 100,000 per pass.
   - **Replication (MPOS-004).** `repl_log`'s family CHECK admits families 1 to 5 only, and changing it would be breaking, so status records are not logged. A node serves each poll's status records in the page's `attachments` member with the seq of that poll's SNMP device observation, which Stage 1 emits after them, so they are always stored no later than it. The partner verifies them like observations and stores them with the page; a partner that predates them ignores the member, and a page from one without them has none. They count against the page's 6 MiB budget together with their entry, so a page never outgrows the partner's 8 MiB answer limit (ADR-024 decision 31).
6. **Lifecycle follows Stage 1 (E.6).** The same status changes reach the inventory in bounded batches (E.6 table), so state views and the TUI show an interface that went down as `inactive` within seconds, not at the next rediscovery, with the status its Stage 1 record read ("not up/up (up/down)"). A peer writes no lifecycle (E.6 "Peers").

### E.36 Resilience system tests (MVP-ACC-06, MVP-ACC-07, M6)

`make resilience-test` (`tests/system/resilience/`) runs MVP-ACC-06 against the packaged product: one node booted with systemd in a privileged ubuntu:26.04 container, set up as the install guide says (`vakr setup` with a piped password, credentials, `vakr inventory apply`, `systemctl enable --now vakr-collector.service vakr-api.service vakr.target`), polling a simulated IOS XE fleet. With S0 (the default) the node starts on the previous published release and updates to the package under test while it collects. It is opt-in and never part of `make check`; the developer guide is [docs/development/resilience-tests.md](docs/development/resilience-tests.md).

| Setting | Default | Notes |
|---|---|---|
| Fleet | 8 devices (`RESIL_DEVICES`, 2 to 50), every one at `interval = "30s"` | The E.18 minimum; snmpsim from the two-position harness's `simdata.py` |
| Names and network | `vakr-acc06-node`, `vakr-acc06-sim`, `vakr-acc06-net` on `172.29.86.0/24` (`RESIL_NET_PREFIX`) | The two-position tests use `172.29.70.0/24` and `172.29.71.0/24` |
| Warm-up | every device Active within 420 s | discovery is due within 60 s (E.27) |
| S0 self-update while collecting (MVP-ACC-07) | from the newest published release before the package (`RESIL_FROM`), `vakr self-update --yes --file` 0.3 s after a device's slot, with vakr-collector and vakr-api running; then the package's own `vakr self-update` reinstalls it the same way | no automatic rollback; every collector stop during the update clean (PID 1's journal); one restart by the package, plus one per restart hook of the previous release's updater, and none by the package's own updater; no incident |
| S1 service restart | `systemctl restart vakr-collector vakr-api` 0.3 s after a device's slot, so a poll is under way | a clean stop records no incident |
| S2 host reboot | `systemctl reboot` inside the node, which must stop within 120 s; `docker start` is the power coming back; the services must be active within 120 s of systemd running, started by systemd alone | |
| S3 telemetry store unavailable | a process holds `telemetry.db`'s write lock for at least 180 s (`RESIL_OUTAGE`), and the collector is restarted once inside it, 0.3 s after a device's slot, so a poll is under way | `vakr check health` must report the refusal within 90 s; the backlog must drain within 180 s of the release; systemd's stop (PID 1's `Stopping`) must fall after that poll started and before it ended, and the poll must then be stored (decision 9) |
| S4 abrupt power loss | (a) `systemctl kill --signal=SIGKILL` the collector mid-poll; (b) `docker kill` the whole node mid-poll; (c) a cut that also loses the page cache: the collector frozen (SIGSTOP) within 20 ms of a spool append, the newest segment's records of the last `spool.fsync_interval` that ingestion has not acknowledged removed at a frame boundary and half a frame appended, then `docker kill` | each recovery must record an `unclean_stop` incident within 120 s of the next start, (c) a `torn_tail` as well; every poll (c) removed must be missing inside the E.8 window |
| Steady state after each scenario | every device Active within 180 s, none Down, `vakr check health` OK within 60 s | after S4, WARNING for the incident only (E.24: 24 h) |
| Accounting window | from the end of the warm-up to 45 s before the accounting | the newest slots may still be in flight or in the spool |
| E.8 window at an abrupt stop | `spool.fsync_interval` (1 s) + 1 s hand-off from the scheduler to the spool + the longest stored poll | about 3.3 s with the simulated devices (longest poll 1.3 s) |

Pass condition, **no silent loss**: slot `k` of a device is `k × interval + offset` (E.25 decision 1), so every slot due in the window is known, and each must be stored (a poll record in any execution state), fall where no collector run was ready (from `READY=1` to the harness's stop), or fall inside the E.8 window before an abrupt stop whose recovery recorded an `unclean_stop` incident. The run also fails on two records for one slot (SVC-T04), a complete poll without its ICMP result, any ICMP result of `unreachable` (the simulated devices never go down, so it would be collector trouble reported as the target, invariant 2), an abrupt stop without an `unclean_stop` incident or a clean stop with one, or any other incident. At every stage no device may read Down, and `vakr check health` must say what the scenario expects: OK in steady state, WARNING (never CRITICAL) with "not accepting writes" and then "ingestion behind" while the store is unavailable, WARNING with the incident after a power loss. `tests/system/resilience/test_accounting.py` keeps these rules under `make check`.

Decisions taken with the harness (2026-10-27):

1. **"Unavailable" is a held write lock.** The store stays readable and refuses every write after the adapter's 5 s busy timeout (E.20), which is the `StorageError` path a failing disk takes in the ingester. Filling a size-limited filesystem was not used: in the Compact profile the spool and `telemetry.db` share `/var/lib/vakr` (the only path the collector unit may write), so a full filesystem fills the spool as well, which is the separate, unit-tested `rejected_full` path (6.4, SPOOL-T07).
2. **A container cannot lose its page cache, so S4c simulates it.** `docker kill` ends every process at once, but the host kernel keeps what reached the page cache, and recovery fsyncs it (E.24 "Unclean stop"), so S4a and S4b lose nothing themselves. S4c removes exactly what a real power cut could take (records no fsync may have covered yet) and tears the last write, so the bound is tested against a real loss.
3. **A run starts at `READY=1`.** The harness reads systemd's `ActiveEnterTimestampMonotonic`; the scheduler starts just before it, and no earlier slot is polled.
4. **Found and fixed: the unclean-stop incident under bursty appends** (SPOOL-T08). S4c removed one poll's 43 records, appended 2 s after a quiet spell; recovery reported 13 records in a range ending 1 s after the last durable record, which missed the lost burst. The incident now counts the busiest fsync interval among the newest records and runs from the last durable record to the recovery (E.24 "Unclean stop", `vakr.ingest.losses`, `tests/unit/ingest/test_spool_losses.py`).
5. **S0 signs the package under test with a throwaway key.** The release key has a passphrase and signs only published releases, and a test before publication cannot wait for it. The harness signs the package's `SHA256SUMS` with an ed25519 key made for the run and deleted after signing, and trusts it beside the release key on the previous release's node only. The package under test ships the release key alone, so the test key is gone once the update lands, which S0 checks. The previous release is verified with the real key. `vakr self-update --file` runs the same verification, backup, install, hooks, and rollback as an online update; `make github-update-test` covers the download from GitHub after publication.
6. **Found with S0 and fixed: a self-update restarted the collector twice.** The package's `postinst` restarts `vakr.target` on every upgrade, and self-update's post-install hooks (`cmd_selfupdate._updater`) restarted it again. On the first S0 run (2026-10-27) the second stop came 1.7 s after the new collector was ready, and each restart left about 3 s without collection. Both stops were clean and nothing was lost. The hooks no longer restart, so `postinst` makes the only restart. A rollback still restarts after it restores the configuration and the database, because that happens after the reinstalled package's own restart. The running version's updater picks the hooks, so an update started on an earlier release still restarts twice. S0 therefore credits the first leg's restarts to the package and to the previous updater's restart hook, if it has one, and then reinstalls the package with its own updater, which must restart the collector once (`test_selfupdate_cli.py::test_e36_only_a_rollback_restarts_services`).
7. **Found with S0 and fixed: an explicit reinstall installed nothing** (UPD-004). `--version X` and `--file` may reinstall the installed version, and the update guide offers that as the repair for a damaged package. But `apt-get install` of the installed version says "already the newest version", changes nothing, and exits 0, so self-update recorded success for an install that never happened. S0's reinstall leg showed it: no restart, and the throwaway signer was still in the release signers file. The installer now passes `--reinstall`, which replaces the files and runs the package's scripts. For an upgrade or a downgrade the flag changes nothing (checked with apt on Ubuntu 26.04, 2026-10-27).
8. **Found and fixed: the harness logged a stop up to 1 s late** (2026-12-04). One run of eight on 2026-12-03 failed with one S3 slot "unexplained". No poll was lost. The collector had stopped before that slot came due. The harness read the time with `date +%s%6N`. Ubuntu 26.04's `date` is uutils coreutils 0.10. It drops the leading zeros of the nanoseconds before it cuts six digits. In the first 0.1 s of each second it therefore reads up to 0.98 s late. The harness logged S3's restart at …400.520 s. The Docker host's journal shows the restart reaching the node at …400.052 s. The stopping collector stamped its last health report at …400.059 s. Both come before the slot at …400.483 s and the next device's slot at …400.571 s. The stopped scheduler rightly polled neither. The accounting compared the slot with the late time and placed it inside the run. With the true time, the same evidence passes, and the slot is "not running". The run log's times now come from bash's own clock, `EPOCHREALTIME` (`now_us`, `tests/system/resilience/test_lib.py`). The late read could also cut short the wait in `mid_poll`. S0, S1, S2, and S4 use it, so they could act before the poll they waited for.
9. **S3 restarts the collector during a poll** (owner, 2026-12-03). The restart used to fall wherever the checks before it ended. A clean stop with a poll in flight, while the store refused writes, was tested only by chance. S3 now waits as S1 does (`mid_poll`). The run fails unless systemd's stop fell inside that poll and the poll is stored after the release. The wait for a slot can use the rest of the 180 s. The lock is then held until the restart's checks pass, and S3 notes how long the store was unavailable. `tests/unit/app/collector/test_col_stop_in_flight.py` follows the same path in `make check`, without timing luck. It holds a poll in flight, stops cleanly, and refuses every telemetry write. The next run must then store everything the first run spooled, the poll and the stop's last health report included (SVC-T03, STORE-014, SPOOL-T04). A second test checks that the spool pump appends a record that arrives as it stops (STORE-004).
10. **Found and fixed: a stop during a storage outage was slow** (2026-12-04). Nothing was lost, but each S3 restart stopped collection for about 30 s. Stop to ready took 31 to 33 s in four runs and 8.5 s in two. Once told to stop, the ingester skipped only the backoff. It still made every attempt left in its cycle, and each one waited out the 5 s busy timeout (E.20). Then the stop made its own last attempt (16.4 step 7). A unit test counted six attempts in all for a stop during a cycle's first attempt. Upkeep also started every due pass after a stop, and in an outage each one waits out the busy timeout as well. By estimate, the worst case at defaults was about 65 s, over the 60 s budget (E.27). Now a stop ends the backoff at once, and the ingester makes no further attempt in the cycle. A write already in flight finishes, because a database call is never cancelled. The stop then makes its one last attempt. Upkeep finishes the pass in progress and starts no other. Each skipped pass is safe to skip. The staging move leaves rows in staging, which readers already see. The ranking projection is rebuilt at every start, and no value depends on it. The rollup job resumes at its stored frontier, and retention, which runs after it in the same pass, never expires past rollup coverage. The next start runs every pass first. The batch the stop leaves unstored stays in the spool, unacknowledged, and the next run stores it once. After the fix, stop to ready took 8.6 to 11.8 s in five runs, and every run passed its accounting. The collector logged stops of 7.8 to 11.0 s. What remains is the drain, the spool's last fsyncs, and at most two busy timeouts: a write already in flight and the last attempt. The ingester learns of the stop only at 16.4 step 7, so a cycle can still start while the scheduler drains. Decision 11 closes that gap. Tests: `tests/unit/ingest/test_ingest_stop.py`, `test_col_upkeep.py::test_svc003_a_stop_starts_no_further_upkeep_pass`, and `test_col_stop_in_flight.py::test_a_clean_stop_while_storage_refuses_writes_ends_the_retries` (SVC-003, SVC-T03, STORE-010, SPOOL-T04).
11. **The ingester and upkeep learn of a stop at its start** (2026-12-10). After decision 10 they still learned of it only after the scheduler's drain and the outbox drain. During the drain, up to the grace, the ingester could start a write cycle, with its retries and backoff, and upkeep a new pass. One run showed about 5 s of that. Nothing was lost. Now `shut_down` tells both at 16.4 step 1, beside the timers: `TelemetryUpkeep.stop()` and the new `Ingester.begin_stop()`, the first half of `Ingester.stop()`. Upkeep starts no pass, and the pass in progress finishes. The ingester starts no cycle, a backoff and the wait between write cycles end at once (2026-12-11; before, the ingester looked for a stop every 0.5 s), and a write in flight finishes. Once the spool is closed, `Ingester.stop()` makes the last write: one attempt with everything spooled, up to one batch (`spool.ingest_max_rows`, 50,000 rows). The write in flight when the stop begins can fail and leave its batch pending. Then the last write tries that batch once, and if it is stored, makes one attempt with the records spooled after it, again up to one batch. At first the last write tried only the pending batch. The records spooled during the drain, the stop's `UNAVAILABLE` health report among them, then waited for the next start, even when the store took writes again, so the views showed a stale state. In an outage the pending batch fails, and nothing follows it. What stays unwritten waits in the spool for the next start. Tests: SVC-T08, `test_col_stop_in_flight.py::test_svc_t08_a_stop_starts_no_write_cycle_or_upkeep_pass_and_still_writes_last`, `test_ingest_stop.py::test_svc_t08_begin_stop_starts_no_cycle_and_stop_still_writes_last`, and `::test_svc_t08_the_last_write_also_stores_what_came_after_a_failed_batch` (SVC-003, STORE-010, STORE-014).

### E.37 Manual inventory entry (M6)

Added with manual device entry and interface classification in vakr (27.4 "Inventory"; META-003 to META-009, META-011, META-013, CONF-008, DB-003, SEC-018, MPOS-003; owner decision of 2026-10-27). Site management followed on 2026-12-04 (META-006; the owner's decisions of 2026-11-26; decisions 12 to 19). The service is `vakr.inventory.edits`; the API, `vakr device`, `vakr interface annotate|tag`, and the web UI all write through it. Operator guides: [inventory](docs/operations/inventory.md#adding-devices-by-hand-the-web-ui-the-api-and-vakr-device), [API](docs/operations/api.md), [web UI](docs/operations/web-ui.md).

| Setting or bound | Value |
|---|---|
| Device fields | the `[[devices]]` keys but `uuid`: `name`, `address`, `site` (an existing site), `credential` (a name, never a secret), `tags`, `groups`, `comment`, `admin_state` (`enabled`, `maintenance`, `disabled`), `interval`, `discovery_interval`, `reachability`, `address_family` |
| Site fields | the `[[sites]]` keys but `uuid`: `name` (unique, retired sites included), `code` (optional, META-015), `region` (a reference to a region, E.41), `time_zone` (an IANA name), `description` (at most 4,096 characters through the API, the E.26 comment bound); and `retired`, which the file does not have (`true` retires, `false` restores) |
| Annotation fields | `interest` (or `high_priority`, META-011; E.42, decision 7), `sticky`, `wan_circuit`, the circuit fields of E.41 (`carrier`, `carrier_circuit_id`, `enterprise_circuit_id`, `circuit_type`, `port_mbps`, `down_mbps`, `up_mbps`), `capacity_override_bps`, `comment`, `tags` (vakr tags, META-013); `display_rank`, `public_dashboard_eligible`, and `site_override` are kept as stored |
| Field bounds | E.26's: names and carrier/circuit 255 characters on one line, comments 4,096, at most 256 tags or groups per record under the E.15 tag rule, intervals within E.18's policy limits, rates at least 1 bit/s |
| Interfaces per bulk tag change | 1 to 500 (the largest list page, E.19), distinct; all or nothing in one unit of work |
| Devices per bulk move or bulk retirement | 1 to 500, distinct, retired devices allowed; all or nothing in one unit of work (decision 15) |
| Site removal | the soft delete: `retired` (metadata schema 8, decision 13); refused with 409 `refused` while any device names the site, retired devices included (decision 14); the devices are counted by the list's total, without reading them |
| Devices read for a site rename | every device at the site, only when the site is renamed and holds devices, to count those `inventory.toml` manages (decision 17); at most 10,000 (E.26's list bound), and more fails the rename with a storage error |
| Request body | `api.max_body_bytes` (E.30) |
| Owner of new records | `api:api`; tags and groups an edit names are created API-managed when missing, and only referenced when they exist (as the file does) |
| Soft delete | `DELETE /api/v1/devices/{uuid}` and `vakr device remove` set `retired` (META-009); `admin_state = "enabled"` restores; a retired device keeps its name |
| Concurrency | `PATCH` bodies carry `version` (DB-003, 409 `conflict` when stale); `DELETE` takes an optional `version`; a bulk tag change, move, or retirement carries none; the CLI edits the stored version inside its unit of work |
| Audit actions | `device.create`, `device.update`, `device.retire`, `site.create`, `site.update`, `site.retire`, `interface.annotate`, `interface.tag` (one per changed interface); a bulk move writes one `device.update`, and a bulk retirement one `device.retire`, per changed device; each with the actor (username, `local:<account>`, `cli:<login>`) and the request ID; comments and site descriptions are never echoed; summaries at most 1,000 characters |
| Collector pickup | the metadata change counter, read every 5 s (E.27); a new device is discovered within 60 s (DISC-001) |
| Credential names | read from the protected provider at each device write, strict mode, as `vakr inventory validate` reads them; the target guardrails come from the configuration read at `vakr-api` start |
| "Not yet classified" (META-013) | not marked with a tier (E.42, decision 6), not sticky, not a WAN circuit, no vakr tag, and no description tag (as of the latest discovery); `unclassified=true` on `GET /api/v1/interfaces` and `GET /api/v1/devices/{uuid}/interfaces` |

Decisions taken with manual entry (2026-10-27):

1. **One set of rules.** An edit is a mapping of `inventory.toml` keys, merged over the stored record written as a table and parsed by the file's parser, then checked by the file's `validate` against the stored sites (guardrails, site, credential name). Bodies therefore use the file's names and forms (`address`, `interval = "120s"`, `wan_circuit`), not the domain's (`poll_address`, `poll_interval_s`, `is_wan_circuit`). In a `PATCH`, an absent field keeps its value and `null` clears an optional field or resets a flag, tag list, or comment to its default.
2. **Conflicts from the API's side mirror CONF-008.** A name belongs to one device, retired or not (the natural key), and an address polled by another device that is not retired, whoever owns it, is refused, so the same router is never polled twice under two names. A file entry landing on an API-managed device is refused by `vakr inventory validate` as before.
3. **File-managed fields are refused by field.** The refusal is 409 `managed_by_file`, its message names the managing file and `vakr inventory apply`, and `fields` lists `body.<field>` for every field the change would have touched. A field sent with its stored value is no change, so a form may send every field; a change that changes nothing writes nothing and is not audited.
4. **"Policy references."** The owner's task names policy references among the device fields; the domain has no such field, because policies select devices by site, tag, group, and name (POLICY-002, POLICY-003). **Choice:** the device's policy references are its site, tags, and groups, plus its own per-device overrides (`interval`, `discovery_interval`, `reachability`). A per-device policy pointer would need a schema change and a policy model that names policies; it is not built.
5. **Site editing (revised 2026-12-04).** Until 2026-12-04 sites came only from `inventory.toml` and `vakr inventory import`, and API v1 had no site endpoint. Admins now add, change, retire, and restore API-managed sites in the web UI and through the API, and move or retire many devices at once (decisions 12 to 19). A device edit still names an existing site, and never a retired one. **Gap:** no `vakr site` command (decision 19; closed by E.50 #10).
6. **No device claim.** `vakr interface claim` moves an interface from the API to the file (E.19); nothing moves a device. A retired API-managed device keeps its name, so a file entry with that name still conflicts. **Gap:** an operator who wants a hand-made device managed by the file renames or keeps it; a `vakr device claim` is an open question for the owner.
7. **Bulk tagging has no version.** Adding or removing a tag is incremental and cannot undo another admin's edit; a version per interface would make a 500-row change fail whenever any row changed. The whole change is refused when the file governs any interface it names (fields `body.interfaces[n]`).
8. **The CLI writes the database directly,** through the same service and audit as the API, as `vakr inventory apply` does (it drops to the service user first), and refuses on a peer through `refused_on_peer`. `--json` prints the API's record shape.
9. **No metadata migration.** Every field existed (META-007 annotation, vakr tags apart from description tags, `managed_by`, `version`); migration 0007 is not used.
10. **The web forms (UI-011).** `/devices/new`, `/devices/{uuid}/edit`, the interface page's annotation form, and the interface list's selection and **Tag selected interfaces** are for admins; operators see the classification read-only and no edit controls. A problem is shown beside its field (`aria-invalid`, the note named by `aria-describedby`, "Problem:" in words), and the summary takes the focus. A record a file manages opens read-only with a note on every field naming the file. A `PATCH` sends only the fields the admin changed, so an untouched field is never a change. The records behind a form are not polled while it is open (E.31's 30 s detail refresh does not apply): the form keeps its draft, and a stale version is the API's 409 with a reload offered. A bulk selection lasts across pages of the list until it is applied or cleared, within the 500 bound.
11. **E2E seed.** The `normal` harness seeds `edge-b` and `edge-b` `Gi0/0/1` as `file:inventory.toml`, so the read-only state is tested against the real API; a peer's refusal is the envelope served by the test, because the harness runs a primary.

Decisions taken with site management (2026-12-04):

12. **The owner's decisions of 2026-11-26.** (a) **Admin role only.** SEC-006 is unchanged: operators see sites read-only, with no edit controls, and the API refuses their writes with 403. (b) **The model of that day.** A site had a free-text `region` (META-006). Regions are records since ADR-037 part 1 (E.41); vakr holds no locations. (c) **Removing a site that still holds devices is refused.** (d) **Bulk moves and bulk removal of devices are in scope, in standalone mode.** vakr has no mode setting, and today's behaviour is the standalone one, so none was added. (e) **File-managed sites stay read-only,** as file-managed devices do (decision 3): 409 `managed_by_file` names the file and each field.
13. **Removing a site retires it, which needs a schema change.** META-009 makes deletion a soft lifecycle operation, and sites are never deleted (the `site_never_deleted` trigger, E.20). Sites had no lifecycle state, so metadata migration `0008_site_retired` adds `retired`, default false. It moves no `version`, so an upgrade does not make collectors re-plan. A retired site keeps its name, which stays unique. No device may name it: device edits, bulk moves, `vakr inventory validate|apply`, and `vakr inventory import` refuse it. It leaves the web UI's choice of a device's site and `vakr inventory export`; where something already names it, the web UI shows it as `<name> (retired)` (decision 18). `PATCH` with `"retired": false` restores it. **Rejected:** a hard delete of an empty site. It breaks META-009 and the no-delete triggers, and replication copies sites in upsert mode (ADR-024), so a peer would keep the row.
14. **"Still holds devices" counts every device that names the site, retired ones included.** A retired device keeps its site, history, and name, and can be restored, so it still belongs there; the admin moves it first, and a bulk move takes retired devices. The count is taken after the site's write, inside the write transaction, which starts from a fresh snapshot (E.20). Every writer that gives a device a site reads that site again after its own writes, by UUID, inside its write transaction: a device edit, a bulk move, `vakr inventory apply`, and `vakr inventory import --apply` (`vakr.inventory.writes`). By UUID, because a rename and a removal in one change would hide the site from a lookup by name. So a removal and a concurrent write never leave a device at a retired site. The refusal is 409 `refused`, the code of E.32's refusals, and says how many devices remain. An interface's `site_override` does not count: no edit sets it.
15. **Bulk moves and retirements carry no version,** for decision 7's reason. A move merges only `site` over each stored device, so it cannot undo another admin's change to another field, and retiring twice is retiring once. Every device is checked with the rules its own edit meets (decision 1). So a device whose credential name has left the credentials file refuses the move until it is fixed. Problems are named `devices[n].<field>`, and a problem with the site itself `site`. A device the file manages refuses the whole change (409 `managed_by_file`, fields `devices[n]`), as decision 7 does for interfaces.
16. **Endpoints.** `GET`, `PATCH`, and `DELETE /api/v1/sites/{site_uuid}`; `POST /api/v1/sites`; `POST /api/v1/devices/move` (`{"devices": [...], "site": "name"}`, `null` for no site); and `POST /api/v1/devices/retire` (`{"devices": [...]}`). Bulk answers list `changed` and `unchanged`. `GET /api/v1/sites` keeps listing every site, now with `retired`, so its keyset paging (API-005) is unchanged; a client leaves retired sites out of the choice of a device's site. The site record answers `devices`, the count of decision 14. A peer refuses every write with 409 `peer_read_only` (MPOS-003).
17. **A rename warns about the file.** `inventory.toml` names a site by name, so renaming an API-managed site that file-managed devices name would make the next `vakr inventory apply` fail. The rename is saved, with a warning that gives the count and the fix.
18. **The web UI (UI-011).** `/sites` shows admins **Add a site** and an **Edit** link for each site. It lists retired sites only with **Show retired sites**, marked "Retired" in words. The choice of a site for a device (the device form, **Move to site**) leaves retired sites out. Everywhere else, a filter, a link, or a dashboard widget that names a retired site shows it as `<name> (retired)`, never as "Any" or a bare UUID. `/sites/new` and `/sites/{uuid}/edit` follow decision 10's form rules. The edit page offers **Retire site** only while no device names the site; otherwise it says how many do and links to them. A retired site offers **Restore site**. The device list gives admins a selection column and **Change selected devices**: **Move to site** (a site, or no site) and **Retire**, which asks once more. A selection lasts across pages, within the 500 bound. The E2E seed also manages the `Frankfurt` site from `inventory.toml`, so the read-only site form is tested against the real API.
19. **Gaps.** No `vakr site` command: the change asked for the web UI and the API, the blueprint asks for no CLI parity, and admins on the node reach the API through the socket (closed by E.50 #10 and #11). A TOML import whose `[[sites]]` row names a retired site changes its fields and leaves it retired (replaced by E.50 #12: the import refuses it and says how to restore it). A device `inventory.toml` manages, once dropped from the file, is disabled but stays the file's, at its site (E.26). That site then cannot be retired, and neither a bulk move nor the web UI can move the device. The way out is in the file: put the device back with another site, or none, and apply.

### E.38 Inventory import and export (M6)

Added with M6 (META-010, META-013, META-008, CONF-008, CFG-010, CFG-011, SEC-018; owner decision 2026-10-27). `vakr inventory import FILE` plans a bulk import of a device CSV, an interface-annotation CSV, or a TOML file in the `inventory.toml` format, and changes nothing; `--apply` writes it. `vakr inventory export` writes what is stored. The code is `vakr.inventory.import_*`, `csv_*`, and `export_*`, and the CLI `vakr.cli.inventory_bulk`. The guide is [inventory: bulk import and export](docs/operations/inventory.md#bulk-import-and-export).

| Setting or bound | Value |
|---|---|
| Import file size | 4 MiB (the E.26 file bound) |
| Rows per file | devices 5,000, annotations 20,000; a TOML import also 1,000 sites (E.26) |
| Cells | the E.26 name and comment lengths; tags and groups 256 per row (E.18); whole numbers at most 18 digits; a cell over 131,072 characters is refused as invalid CSV |
| Export | at most 5,000 devices and 20,000 annotation rows, the import bounds, so every export can be imported; more is refused, not truncated |
| Audit | one `inventory.import.<kind>.<action>` event per change and one `inventory.import` per applied file, actor `cli:<login>` |

**CSV encoding.**

- UTF-8, with or without the byte-order mark Excel's "CSV UTF-8" writes. RFC 4180 quoting (`,` and `"`), LF or CRLF line ends. Exports write UTF-8 without a BOM, LF, and minimal quoting.
- The first row names the columns. Names are trimmed and compared without case; the order is free. An unknown, repeated, or unnamed column is refused. Every other row has as many cells as the header; a row whose cells are all empty is skipped.
- What a file holds: `ifname` in the header means interface annotations, else `address` means devices, else `--kind devices|annotations` must say.
- Rows are numbered as a spreadsheet shows them, the header being row 1, and every problem in one run is reported as `FILE: row N, column C: reason`, in row order.
- Device columns: `name` (required), `uuid`, `managed_by`, `address`, `site`, `credential`, `admin_state`, `interval`, `discovery_interval`, `reachability`, `address_family`, `tags`, `groups`, `comment`. Annotation columns: `device` and `ifname` (required), `uuid` (the interface's), `managed_by`, `alias`, `interest`, `high_priority` (`true` is `high`, `false` not marked; import only), `wan_circuit`, `sticky`, `carrier`, `carrier_circuit_id`, `enterprise_circuit_id`, `circuit_type`, `port_mbps`, `down_mbps`, `up_mbps`, `capacity_override_bps`, `display_rank`, `public_dashboard_eligible`, `tags`, `comment`. Values mean what the `inventory.toml` keys of the same name mean, and go through the same parser, so both formats are validated alike.
- Cells are trimmed. Lists are `;`-separated (`edge;wan`), which no tag or group name can contain. Booleans are `true` or `false` in any case. Whole numbers are plain digits; scientific notation, as a spreadsheet may show 100 Gb/s, is refused with a hint to format the column as text. Durations and enums are written as in TOML.
- **Absent versus empty.** A column left out of the header keeps every stored value (a created record gets the default). An empty cell sets the default: no site, credential, carrier, or carrier circuit ID; no tags or groups; the inherited interval and reachability; `false`; no mark of a tier; `enabled`. `name`, `device`, and `ifname` cannot be empty, and neither can `address`, which a created device needs. A TOML import follows the same rule with keys: a key left out keeps the stored value. TOML has no empty value for a name, so clearing a site, credential, carrier, or circuit ID takes an empty CSV cell or the web UI.
- **Formula guard.** An export prefixes `'` to a cell that starts with `=`, `+`, `-`, `@`, a tab, or a carriage return, or with `'` followed by one of those or by `'` (E.30 decision 10), because interface descriptions come from devices. An import removes one leading `'` in exactly those cases, so every value survives an export and re-import.
- **Export-only columns.** `managed_by` states the owner the export saw; on import a non-empty value must equal the stored owner, and a row that creates a record may state only an API owner. `alias` is the interface description (`ifAlias`), shown to help classify interfaces; an import never reads it.

**Export.** `vakr inventory export [--format toml|csv] [--kind devices|annotations] [--owner all|file|api] [--unannotated]` writes to standard output. TOML is the default and holds sites, devices, and annotations; `--kind` narrows it, and the result is then not a whole `inventory.toml` (without its annotations, applying it as one would release every claimed interface). CSV needs `--kind`. Devices that are enabled or in maintenance are listed, and so is a disabled or retired device whose interfaces `inventory.toml` still governs. Interfaces of listed devices are included when they are not retired and have an annotation, a vakr tag, or a comment, or the file governs them; `--unannotated` adds every other interface, the META-013 worklist. An interface whose name no file can write (empty, over 255 characters, control characters) is left out. Records are ordered by name, then UUID, and an export carries no time or version, so the same storage always gives the same bytes. TOML leaves out keys that hold their default and puts each record's owner in a comment above it.

Decisions taken with the import and export (2026-10-27):

1. **An import is a bulk API write, not another file source.** Three shapes were weighed. (a) A CSV as a second file-managed source (`file:devices.csv`) would give every source its own disable-on-removal scope, its own claims, and cross-source conflicts, and a device moving between files would change owner. (b) Converting a CSV into `inventory.toml` entries would have vakr rewrite an operator's version-controlled file, losing comments and layout, and every annotation would still wait for its own claim: about 1,600 for the MVP fleet. (c) A bulk write of API-managed records matches where the blueprint puts imports: 27.4 lists CSV/TOML import under manual entry, META-013 beside the web UI's bulk tagging and `vakr interface tag`, API-011 among admin operations, and SEC-018 audits imports apart from inventory changes. vakr does (c). `inventory.toml` stays the only file source, and its rules (E.26) are unchanged. **For the owner to confirm.**
2. **Ownership is never ambiguous and never moves.** An import creates records owned `api:import` (sites, devices, and the tags and groups it names), which the web UI and API edit like any API-managed record. It changes API-managed records whatever their channel, and only the fields a row gives. It never changes a record `inventory.toml` owns: a row that would is a conflict naming the record, the owner, and the fix (CONF-008), and a row that matches such a record exactly is unchanged. An import never changes `managed_by`, never claims or releases an interface, and the file path never takes over an imported record (E.26's CONF-008 checks apply to `api:import` as to any API owner).
3. **A change set, not a state.** Nothing a file leaves out is disabled, retired, released, or touched. Removing records stays a deliberate act (META-009).
4. **Matching.** Sites and devices match by `uuid` when given, else by name, as in `inventory.toml`; a `uuid` no stored record has creates the record with that UUID (META-001), so a rename with a `uuid` keeps the identity and its history. Interfaces match by `uuid`, which must belong to the named device and keeps naming the interface after a rename (the name is then only a label), else by `ifname`, exactly and then in the form of E.43, decision 24. Two rows naming the same record, a name that belongs to another record's UUID, or an address another device that is not retired already polls, are conflicts.
5. **Waiting rows.** An annotation whose interface is not discovered, whose name two interfaces share (an identity review is open), or whose device the same import creates, waits and is listed with the reason, as in the file plan. Running the import again later applies it.
6. **All or nothing.** Every problem is listed, and any one refuses the whole import; nothing is written (DB-002). The plan is computed and applied in one unit of work, so a concurrent edit fails the apply instead of being overwritten (DB-003). A peer refuses `--apply`, naming the primary (MPOS-003); the dry run works there.
7. **Deterministic.** Changes are listed sites, devices, then interfaces, each by name, so the same file and storage give byte-identical output and row order does not matter; waiting rows are in file order. Applying the same file twice changes nothing the second time and writes no audit event (CFG-011).
8. **The file is read as the operator.** `sudo vakr inventory import ~/devices.csv` reads the file before switching to the service user (PKG-003), so the permissions of the operator's home directory do not matter.

**Decisions on text that disagrees.**

1. Section 11.2 says "a record created from a file is marked `managed_by=file:<source>`". An import reads a file, but it is a one-time bulk write by an operator, like a series of UI edits, not a source vakr keeps applying; its records are `api:import` (decision 1). "From a file" in 11.2 is read as "from a configuration file vakr keeps applying", which today is only `inventory.toml`.
2. API-011 and API-T06 make import an asynchronous admin operation. The MVP import is a synchronous CLI command on the node, within the bounds above. **Gap:** no API endpoint or web form for imports yet.
3. E.30 decision 10's formula prefix is one-way, which suits ranking reports. Inventory exports are meant to be imported again, so here the prefix is removed on import, and a value that itself starts with `'` gets one more (above).
4. `inventory.toml` gains an optional `uuid` on `[[interface_annotations]]`, so an export of file-managed records is a valid `inventory.toml` that plans as no changes. The change only adds a key: every existing file stays valid, so no configuration migration is needed (28.4).
5. **Gaps.** Sites have no CSV of their own; they come from a TOML import or `inventory.toml`. A device a file manages cannot become API-managed, or the reverse, without a new identity; an explicit, audited transfer like `vakr interface claim` would close that.

### E.39 Promotion, demotion, and two primaries (MPOS-003, MPOS-006, M6)

`sudo vakr node promote` makes a peer the metadata primary when the primary is lost. `sudo vakr node demote` makes a returning old primary a peer of its successor. `vakr node status` shows the role, the primary, the newest pull, any conflict, and the newest resync. The design is ADR-024 decisions 23 to 30, and the runbook is [losing the primary](docs/operations/two-positions.md#losing-the-primary).

| Setting or bound | Default | Allowed range or notes |
|---|---|---|
| Who runs them | root (`sudo`) on an installed node | They write `/etc/vakr` and restart units; the audit write runs as `vakr` in a child process |
| Old-primary check on promote | `GET metadata/state` with the replication token, through the partner client (20 s, E.13) | An HTTP answer means up. A failure at DNS, TCP, or the proxy's CONNECT means unreachable. Anything else means it cannot be told |
| Promote refuses without `--force` | when the old primary answers as a primary, when it cannot be told, or when no metadata pull ever succeeded | It always refuses on a primary. A partner answering as a peer (a planned swap) is allowed |
| `[node]` after promote | `role = "primary"`, no `primary_url`, `peer_url` = the old primary | So observation replication keeps working both ways with the installed tokens |
| `[node]` after demote | `role = "peer"`, `primary_url` = `--primary-url` or the old `peer_url`, no `peer_url` | Needs `node.position`; never needs `--force` |
| Where keys are written | the highest file setting the key, else the file setting `node.role`, else `config.toml`; removed keys go from every file | Validated whole before writing; timestamped backup in `/var/lib/vakr/config-backups/` (CFGM-002) |
| Units restarted | `vakr-collector.service`, `vakr-api.service` (`systemctl try-restart`, 120 s) | `--no-restart` skips it; nothing else reads the role |
| Start check before the change | for the services that run, as the `vakr` user (E.14 decision 8) | A refusal exits with 78 and changes nothing. `--no-start-check` goes on anyway; `--no-restart` makes no check |
| Role record | `/var/lib/vakr/replication/node-role.json`, mode 0640, owned like its directory | The newest 20 changes: time, actor, forced, `[node]` before and after, the newest pull, the partner's answer, files, and backup |
| Promotion served to the partner | `promotion: {at, fork_at}` in both replication state answers, else `null` | `fork_at` is the newest successful metadata pull before the promotion |
| Partner role record | `/var/lib/vakr/replication/partner.json`, written by every observation pull | Role, position, promotion time, and when it was seen |
| Two primaries | `replication` check CRITICAL, perfdata `replication_primaries=2`; `TWO PRIMARIES` in the health line | Node health only; no device's state changes (MPOS-006). Only while the partner's newest `primary` answer is at most 5 minutes old (`FRESH_FOR`, ten 30 s observation pulls, the E.13 warning age) |
| Stale evidence of a second primary | `replication` check WARNING: "partner ... was last seen as a primary at T, and no newer answer has been recorded since"; the health line says "the partner was last seen as a primary" | When that answer is older than 5 minutes and nothing newer arrived (the old primary switched off). An answer as a peer clears it, a new `primary` answer makes it CRITICAL again, and removing `node.peer_url` ends it. The observation lag check still reports the silent partner |
| Resync marker | `/var/lib/vakr/replication/resync.json`, written by demote **before** the configuration changes | If it cannot be written, demote changes nothing and exits 1; if the configuration then cannot be written, it is removed again. It keeps the resync backup's path; the collector removes it once the report is done |
| Resync backup | one verified online copy of `metadata.db` in `/var/lib/vakr/backups/` per demotion | Taken before the first replacing attempt; its path goes into the marker and every later attempt reuses it while the file exists, so failed attempts add no copies. A copy whose path cannot be recorded is deleted again. A failed backup applies nothing |
| Resync report | `/var/lib/vakr/replication/resync-report.json`, mode 0640 | Written inside the replacing transaction before its commit (`state` `applying`, then `done`); a failed write rolls the apply back. A pass with equal digests never replaces a report of the same demotion that lists rows or a backup. At most 1,000 discarded rows (total always counted) and 500 audited edits; audit read in at most 100 pages of 100 |
| Edits reported | this node's audited actions since `fork_at` minus 60 s, newest first | `auth.*`, `kiosk.*`, `replication.*`, `node.*`, and `user.revoke_sessions` are node-local and left out; without `fork_at`, the newest 500 |

Decisions taken with promotion (2026-10-27):

1. **Manual, never automatic.** A partition looks the same as a dead primary, so neither node changes its own role. The commands report what they found and refuse when promoting would make two live primaries.
2. **CRITICAL, not WARNING, for two primaries.** Each primary accepts edits that the other never copies, and the demoted one's edits are discarded, so the loss grows until an operator acts.
3. **The new primary wins.** Edits made on the old primary during the partition are not merged. The resync removes or overwrites them, lists them by table, key, and name (never by value), and keeps them in the backup for the operator to make again.
4. **Replace mode.** Only the resync may delete entity rows, rewrite closed identity reviews, or change identity history. It does so by dropping the replicated tables' guard triggers inside its transaction and creating them again from their stored SQL before the commit. It also removes sessions of removed accounts and operations on removed devices. Collector records are never removed.
5. **Gap.** An old primary without `node.peer_url` cannot see the conflict itself. The new primary always does, since promotion sets its `peer_url`.

Decisions taken with the M6 review (2026-10-27):

6. **Evidence of a second primary goes stale after 5 minutes.** An old primary switched off instead of demoted never answers again, so its newest `primary` answer would keep the check CRITICAL for ever. After `FRESH_FOR` it is a WARNING with the time it was last seen; the CRITICAL returns at its next `primary` answer.
7. **Nothing is discarded unreported, and retries are bounded.** The resync report is durable before the replacing commit, one backup serves every attempt of a resync, a demotion writes its marker before its role, and an unwritable `partner.json` or pull record is a recorded pull failure, never the end of the replication loop.

### E.40 Test runs (QG-013, QG-014)

`make test` runs the full Python suite on parallel pytest-xdist workers, and `make test-changed` runs fewer tests when only a tool, a document or a test file changed since `origin/main`. Both go through `tools/testrun` (section 29), which reads these values from `[tool.testrun]` in `pyproject.toml`. `make check` and CI always run the full suite, and a release needs CI green on `main` ([testing](docs/development/testing.md)).

| Setting | Default | Notes |
|---|---|---|
| Workers | One per idle CPU, as far as the free memory allows | Idle CPUs: the idle share of all CPU time during the sample, times the CPUs the process may use, rounded to a whole CPU. A cgroup v2 CPU quota (`cpu.max`) or memory limit (`memory.max` less `memory.current`) above the process narrows both |
| Most workers | 16 | The Architect raised the cap from 8 to 16 on 2026-12-11, when 16 workers took 30 to 32 s against 35 s for 8 on a 64-CPU host, with coverage. Measured on 2026-12-04 on a shared 32-CPU host: serial 161 s; 4 workers 50 s; 6 workers 37 s; 8, 16 and 32 workers about 34 s each, when the two slowest tests, 12 s each, and the coverage merge set the floor |
| Memory per worker | 1024 MiB | The largest worker used 318 MiB |
| Busy host | Fewer than 2 workers fit; on a host with one CPU, fewer than one | Then a small host waits |
| Small host | 8 CPUs or fewer (`small-host-cpus`) | Only a small host waits while busy. A busy host with more CPUs starts at once with what is free, at least one worker (decision 6). The CPUs that count are the ones the process may use: its CPU affinity, narrowed by a cgroup v2 CPU quota |
| CPU sample | 1 s, from `/proc/stat` | Not the 1-minute load average: it lags a minute behind, for example just after `npm ci` in CI |
| Check period while busy | 15 s | |
| Longest wait | 600 s (10 minutes), on a small host | Then the run starts anyway with what is free, at least one worker (owner, 2026-11-14) |
| Worker count by hand | `make test TEST_WORKERS=N` | Skips the check; `N = 1` runs one process, in file order |
| Worker count under `make check` | Measured once, before the other gates start (`testrun --print-workers`) | The test gate gets the count as `TEST_WORKERS`, so it never measures while the other gates load the host (decision 7) |
| Distribution | `--dist worksteal` | An idle worker takes queued tests from a busy one. At 16 workers: 32 to 33 s, against 30 to 32 s for `load` with small chunks and 37 to 39 s for `loadfile`; within the noise of a shared host, the simplest wins |
| Coverage core | coverage.py's default, `sysmon` on Python 3.15 | Measured on 2026-12-11 at 8 workers: 34 to 35 s; the older `ctrace` core 50 s. Both report the same lines; a few timing-dependent lines differ between any two runs |
| Coverage report | `coverage report --fail-under=90` after pytest; pytest-cov writes no report. Beside it, the critical modules' gate, on the same data (E.52 #16) | pytest-cov reads every source file twice, once for its total and once for its table, 2.2 s each time (2026-12-11). The gate and the table are the same |
| Exit of each pytest process | No garbage collection at exit (`testrun_plugin`) | Each worker spent about 1.4 s on it, and the run waits for the slowest worker (2026-12-11). The freeze comes after pytest's own garbage collection, which reports errors in finalizers |
| Changed-area base | `origin/main` | `make test-changed BASE=HEAD` compares with the last commit |
| Changed-area narrowing | `tools/*` folders, and documents: `docs/**`, `web/**`, `.github/**`, `*.md` | Any other change runs every test (decision 3) |
| Workers of a changed-area run | At most one per selected test file | |
| Browser test workers (`make web-e2e`) | One per CPU, at most 16 | Decision 5. The CPUs are those the process may use (`os.availableParallelism()`); a CPU quota does not narrow them |
| Browser test servers | Fresh for each spec file, started by the worker that runs it, on loopback ports the operating system picks | Decision 5 |
| Where the browser tests run | In a container with no network (`tests/e2e/container/run.sh`); `VAKR_E2E_CONTAINER=0` runs them on the host, as CI does | Decision 5 |

Decisions taken with the test runs (2026-12-04):

1. **pytest-xdist** runs the workers, a new development dependency. It is the pytest project's own plugin for parallel runs, and pytest-cov combines its workers' coverage. No test needed a change for isolation. The one failure seen in the trial runs was a field kit test that matched random text in its own bundle about once in 500 runs, with any worker count; it was fixed.
2. **Coverage over the full suite only.** `make test` measures it in every worker and combines it, and the 90% gate (QG-006) is unchanged. `make test-changed` measures none, because a partial run's total means nothing.
3. **Changed-area runs fail safe, with a coarse rule.** Only a change inside a tool folder, a document, or a test file outside the tools may narrow the run, to the tests that name it (and the tool's own tests). Every other change runs every test: source code, test helpers and `conftest.py` files, packaging, configuration, and deleted or renamed files. A first rule, which followed imports through the source code, missed six real breakages on 2026-12-04 (a TOML default, a command loaded by name, scripts and units read by packaging tests) and saved no time for source changes, so it was dropped. The rule is in the [testing guide](docs/development/testing.md#which-changes-run-fewer-tests).
4. **CI runs the full suite on every push and pull request.** `make check` is the gate, a changed-area run can miss a test, and most pull requests are dependency updates, which can break any test.
5. **The browser tests run on several Playwright workers, each spec file on fresh servers** (the Architect's decision of 2026-12-11, which reverses the decision of 2026-12-04 to keep them on one worker). Before, they shared two seeded servers, and several spec files change server state, so they ran on one worker: 78 tests in 167 s on a 32-CPU host. Now the worker that runs a spec file starts that file's servers, on ports the operating system picks, so no file sees another file's changes, in any order, and runs from two checkouts can go side by side. A server takes about 2 s to seed and start. The tests and their checks are unchanged. One worker for each CPU, at most 16, was the fastest count measured on 2026-12-11, in the container. On a shared 32-CPU host: 4 workers 75 s, 8 workers 47 s, 12 workers 37 s, 16 workers 31 s. With a 4-CPU quota, as on CI's runner: 2 workers 130 s, 3 workers 99 s, 4 workers 85 s, 6 workers 87 s. Past 16, little is left to gain: the longest spec file takes about 17 s alone. The suite runs in a container with no network (`docker run --network=none`) on a development host. On a shared host, each container that starts or stops on a Docker bridge network changes the host's network, and the host's Chromium then fails the requests it has in flight (`net::ERR_NETWORK_CHANGED`). A container with no network adds no interface to the host, so the browser tests can run beside `make package-test`. CI runs them on the runner itself (`VAKR_E2E_CONTAINER=0`): nothing else starts containers there, and the image would be built from nothing on each run.

Decisions taken on 2026-12-11:

6. **Only a small host waits** (the Architect's decision of 2026-12-11). Word for word: "Remove the potential 10 minute delay when the underlying host has more than eight virtual cpu cores, as the delay is useful primarily on development hosts with limited resources to avoid running too many tests that can overwhelm the host and result in flaky results". `small-host-cpus` in `[tool.testrun]` holds the size, 8, because testrun is portable and hard-codes no project value. A busy host with more CPUs starts on the first measurement with what is free, at least one worker, by the same path that ends the wait on a small host. The CPUs that count are the ones the run may use: the process's CPU affinity, narrowed by a cgroup v2 CPU quota, as for the worker count. That is what the tests can use: a container with a 4-CPU quota on a 64-CPU host overloads as easily as a 4-CPU host, so it still waits. A GitHub-hosted runner has 4 CPUs, so it is a small host too.
7. **`make check` runs its gates side by side** (2026-12-11). It runs `make -j -k --output-sync=target` on its gates, so it takes about as long as the slowest gate, the test suite. `-k` runs every gate even when another fails, so no result hides another, and any failed gate still fails `make check`. With the faster tests of the same day, it took 20.5 to 20.8 s on a 64-CPU host, against 57 to 60 s on the previous `main`, and 42 to 43 s on 4 CPUs (`taskset`, 4 workers), against 78 s. The worker count is measured before any gate starts, and the test gate gets it as `TEST_WORKERS`. Otherwise the other gates' load would make a small host, such as CI's 4-CPU runner, look busy: the tests would wait, or start with fewer workers. This needs no setting in CI and holds on every host. The web gate stays one chain of checks: split into parts that ran side by side, it made `make check` no faster on 64 CPUs, where the tests take longest, and about 3 s slower on 4 CPUs, where the parts took CPU time from the tests.

### E.41 Shared names, regions, site codes, and circuit rates (ADR-037, part 1)

The first part of [ADR-037](docs/adr/ADR-037-inventory-from-hirdir.md): the fields that vakr shares with hirdir and sunstone take one name and one meaning, typed by hand (META-006, META-007, META-014, META-015, RATE-008, RATE-009, CFGM-007). It comes before the production install, and needs nothing from hirdir. Decisions dated 2026-12-12 without another name are the Architect's; the others were taken with the build.

| Setting or bound | Value |
|---|---|
| Region fields (`[[regions]]`) | `name` (required), `code`, `parent` (a reference to a region), `description`, `uuid`; through the API and the web UI also `retired` |
| Regions per file, and in all | 1,000: a new region above that is refused. A list reads up to 10,000, as for sites (E.26), so a migration that makes more still works |
| Length of a reference | 4,383 characters: the longest path, 16 regions and a site of 255 characters each, with ` > ` between them |
| Depth of regions | 16 levels; a region with no parent is level 1 |
| Paths that one refused reference lists | 5, then a count of the rest |
| Region name / code length | 255 (E.26) / 40 characters, on one line |
| Region code | optional; may repeat, and then a reference by it is refused |
| Region name | unique in its parent, without regard to case, retired regions included |
| Site name | unique in its region, or among the sites with no region; retired sites included |
| Site code | optional; unique among all sites without regard to case, retired sites included |
| "Without regard to case" | the letters A to Z only, as SQLite's `NOCASE` compares, so that the code, the unique index and the migration agree |
| `carrier`, `carrier_circuit_id` | 255 characters on one line (E.26) |
| `enterprise_circuit_id` | 100 characters on one line; may repeat, because both ends of a circuit may be in vakr |
| Finding a circuit | the API filters device, interface and WAN circuit lists by `carrier` and by `enterprise_circuit_id` (compared whole); search finds both circuit IDs, and the web UI uses search for them |
| `circuit_type` | `internet`, `mpls`, `point_to_point`, `dark_fiber`, `wavelength`, `voice`, `other` |
| `port_mbps`, `down_mbps`, `up_mbps` | 0.01 to 10,000,000 Mb/s, at most two decimals; more decimals are refused, never rounded |
| Rates in storage | whole bits per second (`port_bps`, `down_bps`, `up_bps`), so sums stay exact |
| Unknown query parameters named in one refusal | at most 20 (`MAX_FIELDS`), each cut at 64 characters; a control or formatting character is shown as `?` (decision 3) |
| `config_version` of the release | 3 for every operator file, `inventory.toml` and `policies.toml` included |
| Lines that the upgrade's preview compares at a time | 2,000, so that a file of 4 MiB doesn't take minutes |
| Metadata migrations | 0009 the names, 0010 regions and codes, 0011 the circuit fields; later 0014, one rate copied to the blank direction (decision 18) |
| `widget_schema` | 2 |

**Names and files.**

1. **One name for each fact, and no old names** (2026-12-12). A site's `timezone` is `time_zone`; an annotation's `provider` is `carrier`, and its `circuit_id` is `carrier_circuit_id`. The names are the same in storage, files, CSV, the API, command options, filters and dashboards. `provider` still names the source of credentials, and `time.timezone` is still the master time zone. ADR-031 allows the break. A CSV file with an old column name is refused, and the message gives the new name.
2. **`inventory.toml` and `policies.toml` have a version** (CFGM-007). Each takes `config_version` and the same chain of migrations as the other operator files. A file with none is version 1. Every reader, a TOML import included, reads an old file through the migrations in memory. `vakr config upgrade`, which self-update runs, rewrites both, all or nothing with the other files. It checks an inventory only by what the file itself decides: a site made in the web UI or a missing credential never stops an update. It changes only the lines that it must, and refuses a file that it can't keep in order. **An inventory outside the configuration directory is left alone,** because a rollback doesn't restore it, and the older release then refuses the new version and doesn't start the collector. vakr reads it as it is. `vakr config upgrade --include-outside` rewrites it, for a person who won't roll back. A link inside the configuration directory stays a link. A CSV file has no version, so it is never migrated.
3. **The API refuses a query parameter it does not know** (2026-12-12). An ignored filter would list everything and look like an answer. The refusal is 422 `invalid_request`, as for any other bad parameter, and names the parameter, never its value. The build plan said 400; the Architect agreed to 422 on 2026-12-12, because one code for one kind of mistake is simpler for a client.
4. **Only what a person can type is in part 1** (2026-12-12). `hid`, `circuit_hid`, `carrier_hid`, the other `carriers`, `hostname`, `fqdn`, the operator and the link to hirdir come with the pull, in part 2. Until then they would be empty columns, and adding them later renames nothing.

**Regions and sites.**

5. **How a reference is read.** A site names its region, a region its parent, and a device its site. Only records in use count. A UUID decides alone. Any other text is compared with names, codes, and paths from the top region down, such as `Americas > Central > Site-2`. If it fits two different records, the reference is refused, and the message lists both with their paths, even when one fits by its name and the other by its code. Otherwise a new site named like another site's code would silently take over that site's references. A site's name is compared exactly, as before; a region's name and every code without regard to case. Spaces around `>` don't count. An export writes the first that names the record alone: the name, the code, the path, the UUID. Only the UUID is enough for a record at the top whose name repeats inside a region, because its path is its name alone. A refusal shows the UUID beside such a path.
6. **`>` separates the names in a path.** So a region or a site cannot be created or renamed with `>` in its name. A name that already holds one stays, and other fields of that record can still be changed. Only a check that reads storage can tell a new name from a stored one. So `vakr config validate` and `vakr config upgrade` warn about such a name in `inventory.toml`, and `vakr inventory validate` and `apply` refuse it where it is new.
7. **Changes that move a region are checked as a whole, in the write transaction:** no loop, the depth of everything inside it, and unique names at the new place. As for a device and its site (E.37 decision 14), each writer reads the region again after its own writes, so a removal and a concurrent write never leave a site or a region in use inside a retired region.
8. **Retired, never deleted** (META-009). A region with a site or a region in use is not retired: 409 `refused`, with the counts. Retired sites don't hold a region. A site or a region whose region is retired can't be restored until that region is.
9. **Ownership is as for sites** (META-008). A file-managed region refuses changes from the API and the web UI. A site may be in a region that someone else manages. A region that leaves the file stays, as a site does.
10. **What the migration makes of region texts.** Each text becomes a region with no parent. Texts that differ only in case or outer spaces become one; storage takes the spelling of the site with the lowest ID, the file that of its first such site, and the next `vakr inventory apply` gives a region the file's spelling. The region's ID comes from the lowest site ID in its group, so both nodes make the same record and the peer's copy agrees. The region belongs to the file if any site of the group does, because the migrated file declares it. Devices keep their sites, and no `version` of a stored record moves. In `inventory.toml` the migration adds the `[[regions]]` tables that the sites name, above the first site; a file that has `[[regions]]` already is left as it is.
11. **Site codes** (2026-12-12). A blank code stays blank. Codes already stored stay, but the migration clears a code that is also another site's code or another site's name, without regard to case, in storage and in the file. Until now a device named a site by its name alone, so each such text must still mean the same site. A site's own name in capitals stays its code. The Sites page shows which sites have no code. vakr used to store the name in capitals for a blank code: for a site that the file manages, the next `vakr inventory apply` clears that code, unless the file states it. The file knows its own sites only: a code that is the name of a site made by hand is cleared in storage and stays in the file, so the next plan sets it again.

**Policies and the peer.**

* **A policy rule that names a site** (2026-12-12) matches a site by its name, its code or its path. A name that two sites have matches both, as a rule that names one tag matches every device with it. Refusing such a rule was rejected: adding a site could then stop the collector from starting. To mean one site, write its path, or a code that is no other site's name. As in every pattern on an inventory name, capitals don't count, and `Americas > *` matches every site inside a region. Creating or renaming a site to a name that another site has gives a warning that says so.
* **The peer removes a region that the primary lacks.** If the two nodes were out of step when they migrated, each made its own regions. The primary never deletes one (META-009), so a region that its copy lacks can only be left over from the peer's own migration. Left in place, its name would stop every later copy.
* **Nothing is lost in a migration** (MIG-005; 2026-12-12). A migration that removes data needs an operator's consent, which would stop every package update. So 0010 keeps each site's old code and region text in a table of its own, and 0011 keeps the `contracted_bps` column. Nothing reads either; a later release may drop them.
* **Two records may swap a name or a code in one file.** `apply` and an import write row by row too, so they first move a key out of the way when another entry takes it. Such a record moves two versions on. A key of a site that is not in the file is never taken: `validate`, the plan and the import's plan compare the final names and codes with the stored sites, and name the other site and the way out.
* **Which record an entry of a file means.** Its `uuid` decides. Without one, it is the region with that name in that parent, or the site with that name in that region. If there is none, and the name appears once in the file and once among the records that the file manages, it is that record, moved. A record that another entry names by its `uuid` is never meant by its name, so an old name is free for a new record. A retired record is never moved; one that has the name in the same place is renamed or restored first. An import may mean any record of that name. It never respells a region that it finds by its name; only a row with a `uuid` renames one. A row that leaves out the place, where the name repeats in storage or in the import, is refused and must give the region or the `uuid`. A row keeps the parent or the region that it leaves out.
* **Places are compared by identity, never by text.** Once a file renames a site and gives its old name to a new one, the same text means another site. So the plan compares the records that the texts mean, before and after, and shows the UUID where both texts are equal.
* **Places are judged only where storage was read.** `vakr inventory validate`, `plan`, `apply` and an import read the database, and judge every region and site: their names, codes, parents, loops, and each text that names one. `vakr config validate`, `vakr config upgrade`, and the start of the collector and `vakr-api` read the file alone, and judge none of that; only a name with `>` is still advice (decision 6). A text may name a place that only the database knows, so the file alone can't decide. The services lose nothing: they read places from the database, never from the file. `vakr config validate` says that `vakr inventory validate` checks them.
* **A site of the peer's own makes room.** A name or a code that a site of the primary has goes to that site; the peer's own gets the end of its ID behind its name, or no code. A region that the primary lacks is removed. The log names each one, once the copy is committed. Any other record of the peer's own with a taken name, such as an account, a device or a collector, stops the copy, and the error names the table and the peer's record: a person decides, as the guide "Two positions" says.
* **An edit by hand warns when a text of the file stops working.** vakr doesn't know by which text `inventory.toml` names a place. So after each edit of a region or a site, every name, code and path that meant one record alone must still mean it. The warning gives the old text and one that works, for each place where the file has something.
* **A peer's own site stays, in no region,** when the copy removes the region that the peer's migration gave it.
* **The peer takes swapped names and codes.** Between two pulls, two sites, regions or devices may have exchanged a unique name or code. The copy writes row by row, so it first moves the changed keys out of the way, inside the same transaction. Otherwise one swap would stop replication until someone found out why.

**Circuits and utilization.**

12. **Rates are as the interface sees them, and a blank rate takes the port speed** (the Architect, 2026-12-12 and 2026-12-16). Traffic is downloaded into an interface and uploaded out of it, so inbound is measured against `down_mbps` and outbound against `up_mbps`, on every interface. A circuit runs at its port speed in both directions, full duplex, unless a rate says otherwise: a blank rate takes `port_mbps`. So a port of 1000 Mb/s with a download of 1000 and an upload of 40 is the same as a port of 1000 with an upload of 40 alone. A blank rate stays blank in storage and in every answer. One rate with no port speed is refused, and the message says to add the port speed or the other rate: the blank direction would have nothing to take. hirdir refuses it too. An import judges a row with the stored rates that it keeps, in TOML as in CSV, and an edit judges the rates only when it names one, so a stored rate that hirdir decides never blocks another field. An annotation belongs to one interface, so vakr needs no `side`. **hirdir's rates mean the same at every end of a circuit** (2026-12-16): its download is what an interface receives, and its upload what it sends. The pull takes them as given at the A end and the Z end alike, and fills a blank one with the port's speed. The A and Z ends say only where a circuit lands. This replaces two rules of 2026-12-12: one rate alone counted in both directions, and the pull swapped the two rates for an interface on the Z side.
13. **The denominator for each direction (RATE-008).** In order: `capacity_override_bps`; the circuit's rate in that direction; the circuit's `port_mbps`; the reported speed, where E.17 #15 allows it. Each view names the one it used: "capacity override", "circuit rate", "circuit port speed", "ifHighSpeed" or "ifSpeed". A subinterface or a tunnel with a circuit rate or port speed gets a percentage, because a person stated that capacity.
14. **Only views use the circuit's rate.** The collector still judges a sample by what the port can carry: the override, else the reported speed (RATE-009), and a wrap by the line rate (E.17 #8). A burst above the circuit's rate shows above 100% and sets no flag, because the flag is stored with the sample for good.
15. **Past percentages change too.** A percentage is worked out when it is read, from today's capacity. The release notes say so.
16. **One capacity in each direction in every answer.** Rankings and their export give an inbound and an outbound capacity, each with its source. A traffic graph draws one capacity line, or two, named by direction, when they differ. The contracted-rate line is gone: the rate is the capacity.
17. **`contracted_bps` becomes both rates.** The migration rounds it half up to 0.01 Mb/s. A T1's 1,544,000 becomes 1.54. A rate too small to show becomes 0.01. One above the bound becomes the bound in storage; in a file, `vakr config upgrade` refuses it and names the key, because it can only be a typing error. The file migration scales the old key before it makes two of it: a file with no version counts as version 1, and one that already says `down_mbps` must keep its number. Both rates are set, so a later change of one leaves the other as it was. Since 2026-12-16 a cleared rate takes the port speed (decision 12). `capacity_override_bps` still holds an exact rate where one is needed.
18. **Today's numbers stay** (2026-12-16). Metadata migration 0014 and configuration migration 4 to 5 copy the one rate into the blank direction where exactly one of `down_mbps` and `up_mbps` is set. A row or an entry with both, or neither, stays as it is. A CSV file has no version, so a row with one rate and no port speed is refused and must add one. A file with no `config_version` counts as version 1, so state `config_version = 5` in a new file. A circuit from hirdir has both rates wherever it has a port speed, because the pull filled a blank one before too, so the first pull after the update changes nothing at an A end. At a Z end with unequal rates it puts the rates the right way round.

**Names that a person types.**

19. **No character that can't be seen in a name** (the Architect, 2026-12-16; at first for the text-direction characters alone, then for every hidden character the same day). A name that a person types and others read may not hold a character that shows nothing: a control or format character (Unicode categories Cc and Cf, such as U+200B, U+FEFF, and the text-direction characters U+061C, U+200E, U+200F, U+202A to U+202E and U+2066 to U+2069), a lone surrogate (Cs), a line or paragraph separator (Zl, Zp), any of Unicode's default-ignorable code points (such as U+3164, the variation selectors U+FE00 to U+FE0F, and the tags U+E0000 to U+E0FFF), or the blanks U+2800 and U+1D159. Such a character makes two different names look the same, or shows a name in another order than the stored one, so a reader could take one name for another. The rule also refuses some characters that real names use: U+200C and U+200D, which Persian, Sinhala and emoji sequences need, U+FE0F, which picks an emoji's style, and a few format signs that show, such as the Arabic number sign U+0600. A name in a network tool can do without them. Spaces, and the letters and symbols of almost every script, stay allowed. One check, `hidden_problem` in `vakr.domain.hidden`, refuses them. It covers the names that a record of `inventory.toml` or of an import gives itself (a region's or a site's name and code, a device's name, and an annotation's carrier, circuit IDs and circuit type), the same fields through the API and the web UI, an account's display name (`vakr user add`, `vakr setup`), and a dashboard's name and its widgets' titles. The refusal names the field and the character. A file that has one is refused like any other mistake: `vakr config validate` exits 78, so an update waits for a person and collection goes on. The collector and `vakr-api` refuse to start on such a file, with the same message. A name already stored stays: records don't check it, so the services read it, show it and poll the device. An edit judges only the names that it gives, as for `>` (decision 6), so other fields of such a record can still be changed. An edit of a dashboard judges only a name or a widget title that the stored dashboard doesn't have. hirdir may decide that name, and vakr can't change it. A reference to another record, such as a device's site or a site's region, is not checked: it can only name a record that exists, so a device at such a site can still be changed. Names that the pull from hirdir brings are not checked: a bundle is taken whole or not at all, so one such name would stop every pull. **Replaced in part by E.49 #29 to #36** (2026-12-20): "Spaces ... stay allowed" now means U+0020 alone, and vakr keeps a typed name in NFC form. An export of such a stored name is refused and names the record (E.50 #13).

**Bounds that differ from the shared format.** netops-contract allows 200 characters for a site's or a region's name and for a carrier's name and circuit ID, 40 for a site's code, and 0 for a rate. vakr keeps its 255, so no stored value is refused, and 0.01, because a circuit of rate 0 has no utilization. A bundle's values all fit, but for a rate of 0, which part 2 reads as blank.

### E.42 Three tiers of interfaces (META-007, META-011, META-012, META-013)

Every interface is in one of three tiers: High priority, Primary or Other. Until now High priority and Primary were one thing with two names. Decisions dated 2026-12-13 are the Architect's; the others were taken with these rules. Collection does not change: every tier is polled and kept alike. Since E.45 a person can also mark an interface Ignored, a fourth tier that vakr does not poll and no list shows unless asked ([E.45](#e45-device-state-interfaces-bulk-add-and-the-health-page), decisions 21 to 30).

| Tier | `interest` | What puts an interface there | Where it shows |
|---|---|---|---|
| High priority | `high` | a mark (or a policy rule, E.52 #20) | the High-priority page, the overview, the kiosk, and the device's Primary table |
| Primary | `primary` | a mark, or a keyword in its description (or a policy rule, E.52 #20) | the device's Primary table |
| Other | `secondary` | a mark, a keyword, or neither (or a policy rule, E.52 #20) | the device's Other interfaces |
| Ignored (E.45) | `ignored` | a mark, or a database keyword (E.48 #20) | the device's Ignored interfaces, and nowhere else |

A **mark** is what a person or `inventory.toml` sets on one interface. A **keyword** is a word of the E.15 list in the interface's description.

| Setting or bound | Value |
|---|---|
| `interest` of a keyword | `primary` or `secondary`; `high` is refused; a database keyword may give `ignored` (E.48 #20) |
| Columns of an interface | `interest_mark` (empty: not marked), `keyword_interest` (empty: no keyword gives a tier), `keyword_sticky`, `keyword_wan_circuit`, and `interest`, the tier that counts |
| Time until a keyword counts | the device's next discovery: within its rediscovery interval (24 h by default), or at once with `vakr inventory rediscover DEVICE` |
| Metadata migration | 0012 |
| `config_version` of the release | 4, for every operator file |
| `widget_schema` | 3 |

**The tier of an interface.**

1. **Each High priority interface is also Primary** (2026-12-13). It shows in the device's Primary table too. An interface marked Primary shows in that table, and not on the High-priority page, the overview's High-priority list or the kiosk's.
2. **The mark counts first, then the keyword, else the interface is Other** (2026-12-13; replaced in part by E.52 #20: a policy rule counts after the keyword, before Other). A mark of Other therefore wins over a keyword. That needs "not marked" as a state of its own, which storage did not have. For `interest` this closes the gap in E.26, decision 4. `sticky` and `wan_circuit` still have no "explicitly not".
3. **A keyword never gives High priority** (2026-12-13). So the High-priority page holds only what a person or the file put there (replaced in part by E.52 #20: a policy rule, which a person writes in `policies.toml`, may give it too).
4. **One order in every list, by rank** (2026-12-13). It replaces E.29, decision 6, and holds for the web UI, the API and the TUI (LIFE-T03).

    | Rank | Interfaces |
    |---|---|
    | 1 | High priority |
    | 2 | Primary, and sticky or a WAN circuit |
    | 3 | every other Primary |
    | 4 | Other |

    An interface counts as sticky or as a WAN circuit here when it is marked so, or when a keyword in its description says so. Inside a rank, sticky comes first, then WAN circuits, then `display_rank`, name and UUID. So a sticky interface in Other leads the Other interfaces, and no longer the whole list. Sticky and WAN above High priority, as E.29 had it, was rejected: only a person or the file gives High priority, so nothing that vakr finds by itself stands above it. (Extended by E.49 #9 to #17: operators and admins set `display_rank` too, on the device page, by `POST /api/v1/devices/{uuid}/interfaces/order` and by `vakr interface order`.)
5. **A filter finds what the pages show.** `interest=high` finds High priority. `interest=primary` finds High priority and Primary, as the device's Primary table does. `interest=secondary` finds Other. This holds for the API, the lists, the rankings and the dashboards.
6. **"Not yet classified" means no mark.** An interface marked Other is classified, and leaves that list (META-013). The other conditions of E.37 stay.

**Names.**

7. **`high_priority = true` means `interest = "high"`.** `false` means "not High priority". In a change through the API or `vakr interface annotate`, it moves a High priority interface to Primary and leaves any other as it is. In `inventory.toml` and in an import, which state the result and not a change, `false` alone means not marked. `true` beside any `interest` but `high`, `null` included, and `false` beside `high`, are refused.
8. **The mark and the tier that counts are separate in an answer.** An interface's annotation gives `interest` (the mark, `null` when not marked), `keyword_interest` and `effective_interest`. A `PATCH` with `"interest": null` removes the mark, and so does `--interest ""`. Every other answer gives the tier that counts as `interest`. The interface's page says where its tier comes from: the mark, the description, or neither.

**Keywords.**

9. **The collector stores what the keywords say at each discovery,** beside the description tags: the tier, sticky, and WAN circuit. They follow the description as the tags do. When the device does not return the description, the stored values stay. After a person decides an identity review, the tags, the tier and the flags of that interface are right from the next discovery on. A changed keyword list counts from the next discovery. So the tier and the tags come from the same discovery, and both nodes show the same.

**The update.**

10. **Today's marks stay High priority** (2026-12-13). The migration makes a stored `primary` into `high`, so no page loses a row. People then move down to Primary what does not belong on the High-priority page. A stored `secondary` becomes "not marked", because storage could not tell a mark of Other from no mark. No `version` of a record moves.
11. **In the files, only annotations change.** Migration 3 to 4 turns `interest = "primary"` into `"high"` in `[[interface_annotations]]`. It leaves the keywords alone, because a keyword's `primary` now means Primary, and the policy rules too (see the gaps). A line `interest = "secondary"`, which had no effect before, is now a mark of Other, and the next `vakr inventory apply` sets it. **A file with no `config_version` counts as version 1, so its `primary` is read as `high`.** A new file must state version 4 to use Primary.
12. **An old CSV export must not be imported again.** A CSV has no version, so nothing converts it. An old export says `primary` for each marked interface, and `secondary` for each one that nobody marked. Importing it would move the first down to Primary and mark the others Other, and then no keyword counts for them. The dry run lists each change. The release notes say to export again. A new export leaves the cell empty for "not marked", and an empty cell means that in an import.
13. **A dashboard that filters on High priority keeps its rows.** The step from widget schema 2 to 3 turns `interest` `primary` into `high`. A filter on `secondary` loses the interfaces that decision 14 moves.
14. **The first discovery after the update moves interfaces.** Those described as ISP, WAN or UPLINK, and not marked, go from Other to Primary, device by device, within a day at the default interval. The High-priority page, and the High-priority lists of the overview and the kiosk, do not change. The release notes say so.
15. **An older peer never reads `high`.** Two nodes exchange metadata only on the same schema version (E.13, decision 6). Between the two updates the peer keeps its last copy and goes on polling. The two-position test updates the primary first in one run, and the peer first in another.

**Gaps.**

- **A policy rule sets no tier on the pages** (2026-12-13; closed by E.52 #20 and #21). META-012 puts rules after keywords, but only `vakr policy explain` uses a rule's `interest`, so its answer can differ from the page. In a rule, `high_priority = true` now means `high`, `false` means `secondary` as before, and an `interest = "primary"` line stays as it is.
- **A keyword's `wan_circuit` and `sticky` count for the order alone** (for `wan_circuit`, closed by E.48 #23 and #24: the WAN page and the mark "not a WAN circuit"). An interface described as "WAN uplink" goes to Primary, at rank 2. It is not on the WAN page, and has no WAN label, until a person marks it as a WAN circuit. META-012 promises more. That needs a mark of "not a WAN circuit", or nobody could take such an interface off the WAN page.
- **Descriptions are read at discovery only** (DISC-011 is withdrawn by E.49 #39). An edited description counts at the next daily discovery, or at once with Discover now.

### E.43 Inventory from hirdir (ADR-037, part 2)

vakr takes its regions, sites, devices and circuits from hirdir, and tells hirdir what it sees (META-016 to META-024). This is the second part of [ADR-037](docs/adr/ADR-037-inventory-from-hirdir.md). Without `[inventory.source]`, nothing changes: vakr works alone, as before. Decisions dated 2026-12-12 and 2026-12-13 are the Architect's, and so are those of 2026-12-14 in 8, 14 and 15. The others were taken with these rules or with their code. The Architect agreed to the rules tentatively on 2026-12-13, with adjustments expected once the two systems work together. The rules came before the code, and [traceability](docs/traceability.md) says what is built.

hirdir writes its records as one JSON file, a **bundle**, in the format of [netops-contract](https://github.com/robert-patrick-texas/netops-contract). A **tombstone** in it says that a record ended, and why. A **registration** says that vakr was asked to watch a device: a person ticks vakr's box on the device's page in hirdir.

| Setting or bound | Value |
|---|---|
| `inventory.source.kind` | empty (the default: no source), or `hirdir` |
| `inventory.source.bundle` | where the bundle is: an absolute path, or an `https://` address |
| `inventory.source.audience` | `vakr`: the short name that vakr has in hirdir |
| `inventory.source.token` | for an `https://` bundle: the name of the token in `[secrets]` of `credentials.toml`. Its account in hirdir is View-only |
| `inventory.source.address` | hirdir's own `https://` address, for the links and the report. Empty: neither. `vakr-api` reads this setting and `kind` when it starts |
| `inventory.source.report_token` | the name of the token for the report. Its account in hirdir has the Inventory role. Empty: no report |
| `inventory.source.default_credential` | the SNMP credential that a new device gets (2026-12-13). Empty: vakr only pings the new device, and the plan names it |
| `inventory.source.apply` | `review` (the default): a person applies each plan. `auto`: the timer applies it |
| `inventory.source.auto_stop_percent` | 10, from 1 to 100: the brake of decision 14 |
| `vakr-inventory.timer` | every hour, spread over 5 minutes; off until an admin enables it. It runs `vakr inventory sync`: pull, apply where `auto` is set, report. One run has 45 minutes |
| Size of a bundle | 32 MiB. The largest inventory inside the bounds comes to about 28 MB, worked out from the format's examples |
| Records in a bundle | 1,000 regions, 1,000 sites, 5,000 devices and 20,000 circuits, the bounds of E.26 and E.41. The size alone bounds the rest |
| A bundle from the future | Refused when it is more than 5 minutes ahead of the node's clock (2026-12-13) |
| Fetching a bundle | 30 s for each read, and 5 minutes for the content of one answer. When hirdir is busy (`503`), vakr tries twice more, after the wait that hirdir names, at most 60 s |
| Records called new that wait for an apply | 1,000 (decision 10) |
| Waiting for hirdir to work a report | 10 minutes for each of the two files. vakr looks every 2 s. A busy hirdir (`503`) is asked again after the wait that it names, from 2 s to 60 s. One answer has 60 s for its content |
| Refused rows of a report that are named | 5, each text cut at 200 characters |
| A reading counts for the report | from 2 minutes after the device's last change in vakr (decision 31). A peer gets a change within a minute, its collector looks every 5 s, and a poll may be under way |
| Kept on the node | `/var/lib/vakr/inventory/`: the last good bundle, the results of the last pull, apply and report, which bundle a person planned last, why the timer left a plan to a person, and which records a person called new |
| Metadata migration | 0013 |
| `config_version` of the release | 4, as E.42 has it: part 2 only adds keys |

**What hirdir says, and what vakr does.**

| The bundle says | vakr does |
|---|---|
| A device is `pending`, `registered` or `not_reported` | Adds it, or goes on. The next report confirms it to hirdir |
| A device is `removed`, or a tombstone says `not_shared` | Disables it, and keeps its history. Nothing holds this back, not even a name or an address that vakr can't take |
| A tombstone says `retired`, `deleted` or `merged` (it is now a unit of a stack) | Retires it, and keeps its history |
| A tombstone says `replaced`, or a new device names the old one in `replaces`, and the new device is in the bundle | Gives the device the new `hid`, also when there was other hardware in between. While the new one waits, the device stays as it is. Its `id`, its graphs and vakr's own fields stay |
| A tombstone says `replaced`, and the new device is not in the bundle or has no registration for vakr | Disables it, and the plan says that the new one is not registered. Where the new one ended too, its own end counts |
| A device that had ended is in the bundle again | Takes it up again, with its history |
| Nothing about a device, site or region that vakr has | Changes nothing. The plan lists a device |
| A device with no site, or with neither a primary address nor an FQDN | Keeps vakr's site or address, and the plan lists it. A new device with no address is not added. The FQDN is the address only where no address is marked primary |
| A device that has no registration for vakr | Changes nothing, and the plan lists it |
| A record whose own status is `retired` | The same as a tombstone `retired` |
| A record whose own status is `draft` | Takes a region or a site, because a device may be there already. A device or a circuit is not in service yet: changes nothing, and the plan lists it |
| A tombstone for a site or a region | Retires it. While something is in it, it stays, and the plan says what. A device that hirdir took from vakr doesn't count: one that it retired, or one that it disabled and that the bundle doesn't hold in use, because its box was cleared, it is no longer shared, or the bundle leaves it out (2026-12-14). E.37 #14 counts such devices, but nobody in vakr may move this one. It keeps the closed site for its history, and its other fields can still be edited. If it comes back, it gets its site from hirdir |
| A tombstone for a circuit, or a circuit that moved to another interface | Clears the circuit's fields on the interface that it left |
| A rate of 0 | Reads it as blank (E.41) |
| A rate above vakr's bound of 10,000,000 Mb/s | The circuit waits, and the plan says why |

**Who decides each field, for a record from hirdir.**

| Record | hirdir decides; vakr refuses a change | vakr's own; an admin can change it |
|---|---|---|
| Region | name, code, parent, retired | description |
| Site | name, code, region, time zone, retired | description |
| Device | name, host name, FQDN, address, site, operator, form, hirdir's state, retired | credential, tags, groups, comment, vakr's state, polling and discovery intervals, reachability, address family |
| Interface with a circuit from hirdir | the circuit's fields, and that it is a WAN circuit | tier, sticky, tags, comment, capacity override, display rank |

**What vakr reports for each status** (E.2).

| vakr sees | `observed_status` |
|---|---|
| OK, restarted, partial data, or SNMP failing while the device answers a ping. Also a device that vakr never pings, where SNMP answers with nothing that vakr can use | `online` |
| Reachable from some positions only; packet loss or latency; or SNMP answers and a ping does not | `degraded` |
| Down from every position that has a fresh reading | `unreachable` |
| Unknown, never polled, disabled, or in maintenance | not given. The row only confirms the registration |

Only positions with a fresh reading count, as in E.2, and only readings of the device as it is now (decision 31). `observed_at` is the time of the newest reading that counted.

**Reading a bundle.**

1. **vakr reads a bundle, and not hirdir's API** (2026-12-12). vakr keeps its own copy of the format, its examples and its interface names in `contract/netops/`, from netops-contract's contract 1.2.0 (E.45 #15, E.46 #43; contract 1.4.0 since E.50 #17). A build never fetches them.
2. **A bad bundle is refused whole.** That is one that was cut off, is too large, breaks the format, or names a record that it doesn't hold. It is also one for another audience, from another producer, of another major version, or whose `mode` is not `full`: hirdir writes only full ones. A bundle older than the last one applied is refused too, because it would undo changes. So is one from the future: once applied, it would shut out every true bundle. The inventory stays as it is and polling goes on. The pull and `vakr check health` say why.
3. **What vakr doesn't know, it leaves alone.** It ignores an unknown field and logs the name, never the value: at most 20 names, each cut at 64 characters. One log line names at most 5 of them and counts the rest (E.51 #29). An unknown status or reason changes nothing, and the plan lists the record. A device whose successor vakr can't read stays as it is too, with its circuits, unless hirdir says itself that it ended. An unknown form leaves the form as it is.
4. **`null` clears a value; a field left out keeps it.** `null` means that hirdir has no value. A field left out says nothing. There are three exceptions. A device's site and address are in the table above. A device's state left out means that hirdir has none, so an old stop ends (decision 21). And the format has no `null` for a site's time zone, so a zone that was removed in hirdir stays in vakr.
5. **The token goes to one host.** vakr follows no redirect at all, as between two positions (E.13), and the pull says so. The token is never in a message, a log, or the kept files.

**Keys.**

6. **`hid` is a key beside vakr's `id`** (2026-12-12). Regions, sites and devices store `hid`. A device stores `operator_hid`, and an interface `circuit_hid` and `carrier_hid`. A `hid` is unique among records of its kind that are not retired. Once it is stored, no later pull matches that record by name again.
7. **A new device takes the `id` that hirdir has for it,** where hirdir has one and vakr has no such device. So a vakr that was built again gets its old IDs back. Otherwise hirdir would refuse its report, because hirdir knows each device by its first ID.

**The first match.**

8. **What is compared.** For a region: its path, else its name. For a site: its code, else its name. For a device: vakr's `id` in hirdir's registration, else its names, its address and its `sysName`. The names are `name`, the host name and the FQDN. The host name and the FQDN are compared with vakr's address too, because vakr may poll a device by name. The first label of the `sysName` that a device of vakr's reported is compared with hirdir's host name, and the whole `sysName` with the FQDN (the Architect, 2026-12-17: ADR-038 decision 5; E.46 #35). Capitals don't count. vakr's retired records are compared too. A match on `sysName` alone is proposed, and a person confirms it, as a match on a name alone (decision 10).
9. **Only a match that is unique on both sides is proposed.** Where one record fits two, the plan proposes none. It names them, at most five and how many more, and gives a place's region and ID, because two places may have one name. The stronger key decides: a record that one of hirdir's has by its path, its code or its `id` is not compared by its name with the others. Otherwise no region could be matched whose name is in two parents.
10. **A person confirms each match** (2026-12-12). `vakr inventory match` lists the proposals, what agrees and what differs.
    - `vakr inventory match HID` confirms one. `vakr inventory match HID NAME` pairs two that were not proposed.
    - `--all` confirms every one where vakr has no other value, but for the name. So it leaves out a match whose address, site, region, code or time zone differs, one that would stop or start a device, a retired record, and a circuit (decision 28). A blank in vakr is no difference. A region without a parent is at the top, and that is a value.
    - `--new HID` says that vakr doesn't have the record yet, and the next apply adds it. The node keeps at most 1,000 such answers that no apply has used. They are not copied to the peer, so after a promotion a person may have to give one again.
    - `--undo HID` takes a match back (2026-12-14), before the apply or after it. A circuit is the exception after an apply: its values are hirdir's then, so the next apply takes it back (decision 28), and the command says what keeps it. The record is vakr's own again, with the state and the fields that it has then, and without its key and what only hirdir says of it. Both can be matched again. What an apply had changed stays changed, and the polls that were taken stay with the record.
    - A confirmed record belongs to hirdir from then on. A match stores the key and the owner, and nothing else: the next plan shows what hirdir would change, and the apply does it. The record's `id`, graphs, credential and tags stay, and no poll is missed.
    - A device that vakr had retired is taken up again by the next apply. vakr's own stop of any other device stays (decision 21).
    - A device or a place of `inventory.toml` passes to hirdir too, and the command says to take it out of the file, with its `[[interface_annotations]]`. Its claimed interfaces go to the web UI with what the file gave them, because a file can't hold an annotation for a device that it doesn't declare.
11. **What waits for a person holds nothing else back.** A device with an open proposal is not added a second time. A device at a site with an open proposal waits for the site. vakr goes on polling its own devices all the while. A device of hirdir's that waits stays as it is, with one exception: when hirdir stops it, it stops.
12. **A device with no match stays in vakr** (2026-12-12). It is still polled, and an admin can change or retire it there. The plan lists every one.

**The plan.**

13. **`vakr inventory plan` and `apply` take `inventory.toml` first, then the bundle,** each in a transaction of its own. A problem in one doesn't hold the other back. Inside the bundle's part, a record that can't be applied waits and is listed with the reason, and the rest is applied. The plan compares the bundle with what vakr has now. When `inventory.toml` has changes too, the plan says that `apply` takes those first. With a source, a missing `inventory.toml` is no error unless vakr holds records of that file.
14. **`auto` has a brake.** A plan that would disable or retire more than one device, and more than `auto_stop_percent` of hirdir's devices that vakr polls, waits for a person. `vakr check health` then warns. By hand, `apply` asks first at the same share, and `--yes` answers. `auto` starts to work on a node only after a person has applied a plan there, so also after a promotion. (The points below: 2026-12-14.)
    - Only a device that vakr polls now counts. One that was stopped before, and is retired now, stops nothing.
    - The plan waits as a whole: nothing of it is applied. The check is inside the transaction that writes the plan.
    - The person agrees to the devices that the question is about, not to a number. If another one would stop by the time of the answer, nothing is applied. Without a terminal, such a plan is refused unless `apply` has `--yes`. `--yes` is no answer for a bundle that came after the one that the person planned last: the plan has to be read again.
    - After `adopt` and a return, a person applies the first plan again, because it sets back what admins changed meanwhile. After a promotion, only an apply that is later than the promotion counts.
    - `vakr inventory sync` applies hirdir's part alone. It never applies `inventory.toml`, which a person may be editing.
    - One apply runs at a time, and each checks right before it writes that no newer bundle was applied meanwhile. A question may wait for minutes.
    - `vakr inventory sync` reads the role of the node and the settings again after the pull, which can take minutes.
    - `vakr check health` also warns when settings contradict each other, when the hourly run failed, and when the timer is off although `apply` is `auto` or a report is set up. A run that fails leaves systemd's ID of it beside the reason. So the check also finds a run that could not write down its reason, as on a full disk (2026-12-14).
    - The timer may bring another bundle between a person's `plan` and `apply`. Then `apply` says that the bundle is newer than the one planned.
15. **`auto` needs a list of allowed networks.** vakr sends the default credential to each address that hirdir names, and SNMPv2c sends it in clear text. A device that has a credential of its own gets its address from hirdir too. So `vakr config validate` refuses `auto` while `security.allowed_target_cidrs` is empty, with a default credential or without one (2026-12-14). An address outside the guardrails (15.5) is never applied, in either mode.
16. **With a source, nothing else adds a device, a site or a region** (2026-12-12). This holds for the web UI, the API, the command line, an import and `inventory.toml`. The message says to tick vakr's box in hirdir. A site or a region comes with the first device in it, because hirdir's bundle for vakr holds only the places of vakr's devices. Records that vakr has already can still be changed, until they belong to hirdir, and a retired one can be restored. The API answers 409 `refused`; a file or an import names each entry that is new.
17. **Two hirdir devices of one name, or of one address, both wait** (2026-12-12). The plan names both. vakr requires its device names to be unique, and hirdir does not. The whole bundle is compared before anything is worked out, so its order makes no difference, nor does another reason to wait. Two devices that stand for one of vakr's wait too. When hirdir stops both, vakr's stops.
18. **A record that ended gives up its name** when hirdir gives that name to another one, and a site or a region its code too. The end of its ID is put behind its name, and the plan shows it. Otherwise no replacement could have the name of the device before it, and no site that was deleted and made again could have its old code. A device gives its name up only when vakr doesn't poll it. Where hirdir gives a device to vakr no longer and vakr polls it still, the new one waits. The plan says to disable the old one in vakr.
19. **Only the primary does this.** A peer refuses each of these commands and names its primary, and the timer does nothing there, so it can be enabled on both nodes. The peer gets the result with the metadata (E.13). The timer also does nothing on an old primary that came back: one whose partner was promoted after it (E.39, 2026-12-14). What it wrote would be thrown away when somebody demotes it. If it added a new device before that, hirdir could keep an ID that no node has any more. A person can still run the commands there. While the timer stands down, `vakr check health` warns. If the partner is gone for good, taking `node.peer_url` out of the configuration starts the timer's work again.

**Fields and states.**

20. **The owner `source:hirdir` covers fields, not whole records.** The table above lists them. A refusal is 409 `managed_by_file`, as for `inventory.toml`, but its message names hirdir. A record's answer lists the fields in `closed_fields`. On an interface, hirdir decides the circuit alone, whoever manages the interface. A line of `inventory.toml` or an import that says otherwise of that circuit is refused, by its key. A page leaves out the controls that vakr would refuse, and links to the record in hirdir instead. That includes "Add", "Retire", and the selection of a device for a move or a retirement. The refusal has the link too.
21. **Both hirdir and vakr can stop a device, and neither undoes the other's stop** (2026-12-13). A device stores `own_admin_state` and `source_admin_state`. `admin_state` is the stricter of the two: `retired`, then `disabled`, `maintenance` and `enabled`. The migration makes each device's present state vakr's own. An admin can change vakr's own state at any time. If hirdir's is stricter, the answer says that hirdir still stops the device. Where hirdir gives no state, vakr's own counts alone. Maintenance still polls (E.2).
22. **Operators.** Lists of devices, interfaces and WAN circuits, and both rankings, filter by operator, as they do by region (E.41). Dashboards don't yet.
23. **Links.** vakr builds a link from `inventory.source.address` and hirdir's page for that kind of record. One template with `{hid}` can't do it: hirdir has a different page for an item, a stack, a site, a region and a circuit. The pages are `items/`, `groups/` (a stack or a cluster), `circuits/`, `geography/site/` and `geography/region/`, each with the `hid` behind it. The session answer of the API gives them to the web UI, but not to a kiosk display.

**Circuits.**

24. **A circuit lands on a device's interface by name,** compared by the one rule in `interface-names.json`. Files, imports and claims use the same rule from now on, and the stored name stays as the device reports it. vakr leaves out the forms that the file marks as proposed, as hirdir does. A name that fits no interface, or two, waits. Two entries of one file or import that mean the same interface are refused, also in two forms, such as `Gi0/0/1` and `GigabitEthernet0/0/1`.
25. **The rates are as given at every end of a circuit** (the Architect, 2026-12-16; E.41 decision 12). hirdir's download is what each interface receives, at the A end and the Z end alike. So the pull takes the two rates as they are, and a blank rate becomes the port's speed. Until 2026-12-16 the pull swapped the rates for an interface on the Z side.
26. **An interface with a circuit from hirdir is a WAN circuit.** hirdir's circuits are carrier services, so each one belongs on the WAN page. When the circuit leaves the interface, the mark goes with it.
27. **A circuit's type is kept as hirdir writes it,** up to 50 characters. A team can edit hirdir's list of types, so a fixed list in vakr would refuse a whole circuit. A type typed in vakr still comes from the list in E.41.
28. **A circuit typed by hand passes to hirdir without a question where both agree.** A field that is blank in vakr is filled. Where a value differs, the plan shows both, and a person confirms that circuit by its key with `vakr inventory match`; `--all` never does. One confirmation holds for both ends that are open then. Until then vakr keeps what was typed. A typed circuit that hirdir doesn't have stays, and the plan lists it.
29. **Two circuits on one interface both wait,** and so does a circuit with a device and no interface. The plan says what to correct in hirdir. A circuit that waits at the interface that it is on stays there.

**The report.**

30. **Two files, sent as two imports:** one of items, and one of device groups, for stacks and clusters. hirdir takes a stack only in the second file. So vakr stores each device's `form` now, although only ADR-038 will show it. Each import has `system` set to the audience, the mode `update`, and `complete`. A file with no rows is not sent, because hirdir refuses it. One file that fails doesn't hold the other back. `vakr inventory report` sends both, and `--dry-run` shows the rows and sends nothing. `vakr inventory sync` sends them last: also with `review`, also when a plan waits for a person, and also when the pull or the apply failed (2026-12-14). What vakr sees doesn't depend on those.
31. **Every device with a `hid` has a row,** but for one that is retired or that hirdir gives vakr no longer. The row gives `hid`, vakr's `id`, and the status and its time, where the table above gives one. Since E.45 it gives vakr's own state too, once hirdir takes it (E.45 #13, #14). Missing data is never sent as down. (The points below: 2026-12-14.)
    - The last good bundle says what hirdir gives vakr. A row for any other device would register it in hirdir again, although a person took it away there. So nothing is reported before the first pull.
    - Where a device was replaced in hirdir and nobody has applied that yet, the row names the new `hid` and has no status. hirdir has moved vakr's `id` to the new hardware already. With the old `hid` it would refuse the row, and with no row it would mark the new device as no longer reported.
    - A reading from before the device's last change in vakr doesn't count. One run of the timer may apply a replacement or a new address, and report at once. What vakr saw until then was the old hardware or the old address, and hirdir would show the new one as unreachable before anybody polled it. Any change counts, also one of vakr's own fields, because that is simple and safe: the next report has the status.
    - While this node knows of a second primary, only its own readings count. The other one doesn't get this node's changes, so it may still poll the old address of a device, and would call it down.
    - A registration with a word that vakr doesn't know gets no row (decision 3).
    - A vakr that holds more than 5,000 devices sends no report and says so. A report that leaves some out would say that they are gone.
32. **A row that hirdir refuses doesn't stop the others.** `vakr check health` gives the number of refused rows and names the first five, with hirdir's reason. A row for which hirdir finds no record counts too (2026-12-14): otherwise a report that goes to another hirdir than the bundle's would look as if all was well. The command still ends with 0, because the report was taken. Until a refused row is put right, hirdir marks no device as no longer reported. A row with no record doesn't hold that back. When a report fails as a whole, the command ends with 1, and the health check says why until one works.

**Leaving hirdir.**

33. **`vakr inventory adopt` gives the records back to vakr,** once `[inventory.source]` is taken out of the configuration. Admins can then change every field that vakr has an edit for. A device's host name, FQDN, operator and form stay as hirdir gave them last, and nobody changes them in vakr. Each device keeps the state it had, so nothing starts or stops. The `hid`s of regions, sites and devices stay, so that a later return needs no first match. A circuit's keys go, because they say that hirdir decides its fields; a return finds the same values and asks nothing (decision 28). Until `adopt` runs, hirdir's fields stay closed, and the refusal names the command. While hirdir is still configured, `adopt` is refused.
34. **After a return, hirdir has back what it still has in use** (2026-12-14). The next plan shows each such record as `managed by: vakr -> hirdir`, with all that vakr changed meanwhile, and the apply passes it back. A record that waits stays vakr's, with its circuits. What hirdir ended meanwhile stays vakr's too, whether by a tombstone, a cleared box, or the state `retired`. A device that hirdir has in use but `disabled` passes back and stops, as the plan shows. `adopt` had made hirdir's old stop vakr's own, so it outlives the return, and the plan says so. If hirdir deleted a record and made it again, the new one is compared as at a first match.

**Gaps.**

- **A circuit that moved in hirdir while vakr was alone** is on both interfaces after a return, because `adopt` took its key off the old one. The plan names the old one, and an admin clears it.
- **The share in decision 14 holds for each run** (2026-12-14). So a mistake in hirdir that stops a few devices each hour gets through. There is no limit over a whole day until the two systems have been tested together.
- **A report after a failed pull goes by the last good bundle.** A registration that was deleted in hirdir since then comes back. One whose box was cleared stays as it is.
- **The plan and the first match are on the command line alone.** The web UI shows whose a record is and links to it. It does not show the plan.
- **The shared rule takes `eth0` and `Ethernet0` for one name.** A platform that has both ports can't have both in one `inventory.toml`, and two circuits on them both wait. Elsewhere each is still found by its exact name. vakr's first platform, IOS XE, has no `eth0`.
- **Two primaries follow hirdir both until the old one hears of the other** (2026-12-14). It hears at its first observation pull, normally within a minute of its start. It never does while the two can't reach each other, or while its collector is stopped. If both add the same new device in that time, hirdir keeps the ID that was reported first. If that was the old primary's, the new one's row is refused at each report, and `vakr check health` names the device. A person corrects vakr's ID on the device's page in hirdir. Right after the old one is demoted, its last reading counts again for about two minutes, so one report may show a device that changed meanwhile as `degraded`.
- **A peer that doesn't get the primary's changes can call a device down** (2026-12-14). Its readings count for the report. While its metadata pull fails and its observations still arrive, it polls a device at the address that it had before. The report then says `degraded`, or `unreachable` where the primary has no reading of its own. `vakr check health` on the peer says that the pull fails.
- **What other tools read from vakr comes later** (2026-12-13): the integration reader, `sort=id` and the events feed (ADR-037, decision 5) are in the second release of part 2. The reader is past the MVP (E.55 #19).
- **hirdir's Integrations page says that hirdir's state sets vakr's.** Decision 21 replaces that, so the page needs a correction in hirdir.

### E.44 Device states and trouble details

**The Ping state** (META-025, blueprint 7.5; the Architect, 2026-12-17).

1. **Five states, one order.** *Replaced by E.45 #1: the Ping device that hirdir puts in Maintenance now gets the mark.* Active (stored `enabled`), Maintenance, Ping, Disabled and Retired. A person sets and removes each one; none has an end time. The stricter of vakr's own state and hirdir's counts, in this order: enabled < maintenance < ping < disabled < retired (`stricter`, E.43 #21). **Gap:** a Ping device that hirdir puts in Maintenance stays Ping. Its ICMP results count, so a Down shows red, and its polls carry no `MAINTENANCE` flag. No one state holds both, and Maintenance above Ping would poll SNMP again. The Architect decides this with the SLA reports.
2. **One list for each question** (`vakr.domain.source`). `POLLED` (enabled, maintenance, ping) holds the states that a collector polls. The scheduler, the collector's list of devices, the check that no two polled devices share an address, an export, the plan that disables a device that left `inventory.toml`, and the reading of a hirdir plan all use it. `SNMP_POLLED` (enabled, maintenance) holds the states that get SNMP and discovery: a manual rediscovery and the coverage report use it. A disabled or retired device is in neither.
3. **Ping takes the `icmp_only` path.** `strategy_in_force` gives a Ping device `icmp_only`, whatever its own strategy, `snmp_only` too. So it gets ICMP alone and no discovery (ICMP-014). The status table, the device views and the report to hirdir read the same function. A manual rediscovery is refused: "*device* is in the Ping state: ICMP only, so there is nothing to discover".
4. **Ping is vakr's own.** *Replaced by E.45 #2, #11 and #13: `source_admin_state` takes `ping`, which `inventory.toml` may give and hirdir may give from contract 1.1.0, and the report to hirdir gives vakr's own state.* Until then hirdir's four states and the contract stayed as they were. `source_admin_state` refused `ping`, and a bundle that said `ping` gave a word that vakr didn't know (E.43 #3). vakr wrote its own state into no contract record: the report to hirdir sent only `observed_status` (E.43 #30). So Ping had no value there.
5. **Missing by intent.** Every poll of a Ping device carries quality bit 24, `PING`. Its label is its ICMP result after "Ping: ", such as "Ping: OK" or "Ping: Down". A red Down is an ICMP result, never an SNMP one. The SNMP column says "ICMP only: SNMP not polled", never zero and never down.
6. **Set state for many devices** (E.37). *Replaced in part by E.45 #3: Set state now takes a device of every source, and an operator may use it.* `POST /api/v1/devices/state`, `vakr device state STATE DEVICE...` and **Set state** on the device list give 1 to 500 devices one state. The change is all or nothing, with the checks of an edit and one `device.update` audit event for each device that changes. The choices are Active, Maintenance, Ping and Disabled; retiring stays its own action. As for Move and Retire, a device that `inventory.toml` or hirdir manages refuses the whole change. Set a hirdir device's own state on its page.
7. **Availability.** The gaps report (MVP-ACC-10) counts the missing interface samples of a Ping poll as `admin_state`: explained, never a loss. A Disabled or Retired device expects no poll, and a Maintenance poll was already explained. The coverage report leaves a Ping device out, as an `icmp_only` one. A Ping device's `observed_status` to hirdir comes from ICMP alone. SLA reports come later; the Architect: "Maintenance and Disabled should not count against SLA."
8. **Metadata migration 0015** lets `own_admin_state` hold `ping`. SQLite cannot change a CHECK. So the two state columns go aside, are dropped, and are added again in the same order with their rows. A rebuild of the whole device table, as 0010 did for sites, would have to make its indexes, trigger and foreign keys again. No version moves.
9. **One word for each choice.** Where a person picks a state, the choices are Active, Maintenance, Ping and Disabled. The stored values stay as they were. The admin-state filter of the device list and the links of the Sites page show the same words, and Retired; a URL keeps the stored value.

**Trouble details (OBS-002, OBS-006, OPS-001, 2026-12-17).** A collector that is not healthy says why, everywhere it shows its state, and its log names what failed without a line per device. The Architect asked for it after a stack added in production made the collector degraded with nothing in the journal or in `vakr status`. His rule: one summary event, never a line per device. The bounds and texts below are a proposal.

| Setting or bound | Value |
|---|---|
| Device names in one `collector.faults` event | 5, then "and N more" |
| Kinds listed by count in a reason or an event | 4, then "other N" |
| Rows of the recent-problems list | 50, one for each device and kind, with a count |
| Age of a row in the list | 24 hours after it was last seen |
| Tracebacks of one kind | the first, then at most one an hour |
| Kinds the traceback rule remembers | 256; a new kind past this gets no traceback |
| A `trouble.json` that `vakr check health` takes as the current state | at most 180 s old (three health ticks) |

10. **The reason texts.** One function, `collector_reasons` in `app/collector/health.py`, says why the state is not healthy, from the same inputs as the state (E.25 #7, E.27 #14). One text for each condition, worst first: "capacity missed N polls", "output queue full (N waiting)", "event loop 1.2 s behind (limit 1 s)", "N collector-side failures in the last 60 s (snmp_transport 10, other 2)", "N step errors in the last 60 s" (only when no kind was counted), "spool critical (91% full)", "spool exhausted (100% full); polling paused", "telemetry database refuses writes", "stopping". A new reason is one `found.append` there.
11. **One `collector.faults` event a health period.** A health period is 60 s, or the shortest poll interval when that is shorter. When the period had collector-side failures, the health tick logs one WARNING: the total, the counts by kind (#13), and the devices (#13). A quiet period logs nothing. With 1,000 failing devices it is still one line of about 150 characters.
12. **Each change of the collector's state is logged once,** as `collector.state`, with its reasons: WARNING for degraded or overloaded, INFO for healthy or unavailable (a clean stop). The same state with new counts logs nothing more; the next `collector.faults` has the counts.
13. **What a failure is called.** A kind is a step's fault code (`snmp_transport`, `snmp_session`) or, for a step that raises, the step and the exception type, such as `snmp_stage2 ValidationError`. An ICMP fault that the step raises next is counted once, as its exception. The device is the inventory name, never an address. A device-side problem goes through `FaultTally.device_fault`: it is listed (#15) and logged in a `collector.faults` event that says "device-side", but it never makes the collector degraded (OBS-003). Each poll that drops a sample (#21) is one, of the kind `snmp_stage2 sample_dropped`, however many samples it drops. A device in maintenance adds none: what it sends then is no problem. A Ping device runs no SNMP step (#3), and a Disabled one gets no poll, so neither adds an SNMP problem.
14. **Every structure is bounded:** the period by its kinds and by the devices scheduled, the list by #15, the traceback rule by #16. Nothing grows with time.
15. **The recent-problems list is kept by the collector, not in a database.** The collector writes it, with its state and reasons, to `trouble.json` beside the spool's `status.json` at each health tick, atomically and without fsync. `vakr check health` and `vakr-api` read it there: both run on the node as `vakr` or root. `GET /api/v1/trouble` (viewer, E.45 #45) answers it, newest first (the time a row was last seen), without rows older than 24 hours, which a stopped collector's file can hold. It leaves out the state of a report older than 180 s, as `vakr check health` does (#19): a collector killed without a clean stop leaves its last state in the file. The Health page shows it to every role (the Admin page showed it to admins before E.45 #44, #45), each state after the first 8 characters of its collector's ID. The poll records already carry `COLLECTOR_DEGRADED`; the step's name matters only while the problem is fresh, so no telemetry migration is needed (0005 is not used). **Gap:** a restart empties the list, and a partner position's trouble is on its own node.
16. **A traceback reaches the log once an hour for each kind.** The first failure of a kind logs `collector.step_failed` (ERROR) with the device and the whole traceback as message text. The journal formatter prints only the exception type of a record's exception, so the text goes in the message, where the redaction filter masks every known secret (SEC-003).
17. **`vakr collector once` names every failed step.** The ICMP line names the ICMP step's error; each other step that failed gets one `Failed:` line.
18. **The Health page shows every check of `vakr check health`** to admins (the Admin page did before E.45 #44) through `GET /api/v1/health/checks` (admin), with its status and sentence. The `api` check is left out: the API would ask itself. The checks run as the API's account, `vakr`, so one that needs root can read otherwise than `sudo vakr check health`.
19. **`vakr check health` has a `collector` check:** WARNING with the reasons for a degraded or overloaded collector; OK when healthy, stopped, or when the report is older than 180 s (the `spool` check warns of a collector that stopped without a clean stop). Never CRITICAL: collection goes on. **`vakr status` doesn't repeat the reasons in its header:** the header stays one line for each collector, and a degraded or overloaded collector adds the line "why: sudo vakr check health, or the Health page". The Health page shows the reasons beside the state (E.45 #44).

**Three faults found in production** (SNMP-008, RATE-005, MVP-ACC-06, MVP-ACC-10; 2026-12-17).

A stack of about 101 interfaces lost Stage 2 at every poll, and the collector called itself degraded with nothing in the journal. A 30-day `vakr acceptance gaps` report held five unexplained gaps, each one slot at a restart of seconds. The Architect's rule for the gaps: vakr being offline never counts against a device.

20. **A packet total is a sum modulo 2^width** (SNMP-008, RATE-005). The unicast, multicast, and broadcast counters are summed modulo 2^64 for the HC family and 2^32 for the 32-bit one, so the total fits its width as each part does. Three parts near the top of their width summed past 2^64, which no observation can hold. The change between two totals, taken the same way, is the true change of the sum. So a total that went down is a wrap at its width when the wrapped change is possible at the line rate, the E.4 rule of a 32-bit counter. A 32-bit wrap keeps its `COUNTER_WRAP_32` flag; a 64-bit total's wrap has no flag, because it comes from the sum, not from a counter. A reset stays a reset: its wrapped change is far above any line rate.
21. **One interface's bad value drops that sample alone** (invariant 2). Each sample is derived on its own. When a value the device sent can't be stored, that sample is dropped, and its baseline stays as it was. Only a value the observation refuses (`ValidationError`) counts: any other error is the collector's own and still ends Stage 2. The poll gets `MISSING_FIELDS`, a device-side flag, never `COLLECTOR_DEGRADED`. The poll's first reason, such as `ifIndex 7: out_packets must be at most …`, reaches the log as `collector.sample_dropped` (WARNING), at most once an hour. It counts no fault, so the collector is not degraded; each drop is a device-side problem instead (#13). `vakr acceptance gaps` names such an interface's gap `snmp_error`, as it does any interface left out of a poll marked `MISSING_FIELDS`: the device left out a field, such as the interface's status, or sent one that can't be stored. Before, one such value ended Stage 2 for every interface of the device, the poll was `partial`, and the collector counted a fault each minute.
22. **A change of worker is a restart** (MVP-ACC-10). Each collector start makes a new worker ID, and each health report and poll record stores it. Two reports in a row from different workers mark the stretch between them as "collector stopped or restarting", whatever its length. A slot with no record that came due up to two intervals before such a stretch is the collector's too: a clean stop ends new polls at once, but its worker writes one more report as it ends. Before, only a silence of more than 150 s did, so a restart of seconds left the slot that came due in it unexplained. The rule reads data already stored, so gaps from before the update are explained too. No migration is needed.
23. **The resilience test runs `vakr acceptance gaps`** (MVP-ACC-06, MVP-ACC-10). After its own accounting, the harness waits until the report's window, which ends five minutes before now, covers the accounting's, and requires the report to pass: no unexplained gap. Before, the harness kept its own count from its stop times and never asked the product.
24. **A host restart is not yet told apart from a service restart.** The collector knows its kernel boot (`/proc/sys/kernel/random/boot_id`), but health reports don't store it. A cause of its own needs the boot ID in each health report: a new column of `obs_health` in a telemetry migration. Until then both read "collector stopped or restarting".

### E.45 Device state, interfaces, bulk add and the Health page

**Device state as a running status** (META-026, SEC-005, SEC-006, ADR-040; the Architect, 2026-12-17).

1. **State in two parts** (replaces E.44 #1). What is polled is the most restrictive of the two layers: all for Active and Maintenance, ICMP only for Ping, nothing for Disabled. Retired, in either layer, ends the device. The Maintenance mark holds while either layer says Maintenance. `stricter` keeps one order and gives Maintenance exactly when all is polled and the mark holds; `marked` gives the mark (`domain/source.py`). A poll carries `MAINTENANCE` when the mark holds, beside `PING` on a Ping device. Row 2 of the status table matches the mark, so a Ping device that hirdir puts in Maintenance reads "Ping: Maintenance (collection continues)". A Disabled device with the mark stays row 1, Disabled.
2. **`inventory.toml` writes the source layer** (`source_admin_state`), which may hold `ping`. An apply never writes vakr's own state, so it never undoes a person's change. A device left out of the file is disabled in the file's layer, so no person brings it back. A file that says `retired` keeps its meaning: it retires the device, and only the file takes it up again. The plan compares an entry with the file's layer, and an export writes the file's layer for a device the file manages, so `--owner file` still plans as no change. hirdir's layer is as before (E.43 #21).
3. **vakr's own state is open on every device** (replaces the refusal of E.44 #6). `POST /api/v1/devices/state`, a `PATCH` of `admin_state` alone, `vakr device state`, **Set state** on the device list and the **State** box on a device's page take a device of any source. Both stores allow an API write of a file device's own state alone (`permitted` in `domain/decides.py`). The inventory fields (name, address, site and the rest) stay with the source, and Move and Retire keep their checks.
4. **A person can't make a device less strict than its source.** vakr saves the person's state and says "saved, but the device stays disabled, as hirdir says". It counts as soon as the source lets go. vakr's own Maintenance always gives the Maintenance mark (#1), so then the note says "saved: it has the Maintenance mark, but the device stays ping, as hirdir says". The device page shows vakr's state, the source's state and what counts, such as "Disabled (by hirdir)".
5. **Retired stays with the owner and the admin.** An API write never retires a device that a file or hirdir manages, nor takes one up again. Only an admin takes up a retired device (`restore`); an operator gets 422 at `admin_state` (or `devices[n].admin_state`).
6. **Three roles.** `viewer`: `VIEW`. `operator`: `VIEW` and `SET_STATE` (replaced in part by E.49 #11, which adds `SET_ORDER`, E.56 #15, which adds `ANNOTATE`, and E.61 #17, which adds `EDIT_PAGES`). `admin`: every permission (`auth/principal.py`). A route declares `Viewer`, `Operator` or `Admin`. `PATCH /api/v1/devices/{uuid}` takes `Operator` and asks for `admin` when the body changes more than `admin_state`. On the local socket, `vakr`, the service group, maps to operator: its members can already read the SNMP credentials and `metadata.db`. `vakr-view` maps to viewer.
7. **A kiosk token is a viewer.** Its role is fixed in code (`KioskToken.role`). No stored record keeps it (`kiosk_token` has no role column), so no migration changes it. A kiosk could change nothing before, and now it can't set a state either.
8. **An account may be a viewer:** `vakr user add NAME --role viewer`, `vakr user role NAME viewer`. `local_user.role` has no CHECK, so no migration is needed. The web UI's `canSetState()` offers the state controls to operators and admins; `isAdmin()` guards everything else.
9. **Metadata migration 0016.** For each device that `inventory.toml` manages, today's `own_admin_state` moves to `source_admin_state`, and `own_admin_state` becomes `enabled`. Active is the mildest state, so the state that counts stays the same and no version moves. `source_admin_state` then takes `ping`. The steps are 0015's: the two columns go aside and come back.
10. **The gaps report** (MVP-ACC-10). A slot with no poll of a device that polls nothing, or that carries the mark, since before the slot is explained as `admin_state` (`DeviceEvidence.offline_since`). A Ping poll's missing SNMP samples carry `PING`, and a marked poll's carry `MAINTENANCE`: both explain them (E.44 #7). The Architect: "Maintenance and Disabled should not count against SLA."

**hirdir and the state of a device** (META-021, META-023; the Architect, 2026-12-17; netops-contract D-20, contract 1.1.0).

The Architect: "consider allowing hirdir as a second method to change state on devices it shares with vakr" and "consider hirdir being aware of all vakr state options."

| Setting or bound | Value |
|---|---|
| The first format version from which hirdir takes vakr's own state | 1.1.0 (`OWN_STATE_FROM` in `inventory/source/report.py`) |
| States in the contract, for hirdir's layer and for vakr's own | `enabled`, `maintenance`, `ping`, `disabled`, `retired` |

11. **hirdir may give `ping`.** Contract 1.1.0 adds `ping` to `Device.admin_state`, hirdir's state of a device: ICMP goes on, and SNMP polling stops. The pull stores it as `source_admin_state = ping`, as it stores the other four. This replaces E.44 #4. A vakr with contract 1.0.1 reads hirdir's `ping` as a word that it doesn't know: that device changes nothing, and the plan lists it (E.43 #3). So the order of the two releases is safe either way.
12. **hirdir sets vakr's state through its own layer, as before.** It never writes vakr's own state. A person in vakr can't make a device less strict than hirdir says: that change belongs in hirdir. Which layer counts is decided in #1 to #10. When hirdir takes over a device that `inventory.toml` managed, the file's state goes into vakr's own, the stricter of the two, as when hirdir lets a device go (`_stop_stays` in `inventory/source/join.py`). So a takeover makes no device poll more. A Ping device that the file put in Maintenance loses the mark then, as it does when hirdir lets go: one layer holds one state.
13. **The report gives vakr's own state.** Each row of the report has `own_admin_state`: the state that people set in vakr, one of the five. hirdir can then show it beside its own intent. The contract's name is `DeviceObservation.own_admin_state`: optional, owned by vakr, and part of what vakr observed. It never changes hirdir's record. The name is vakr's stored one (netops-contract D-05): in an observation, "own" is the observing tool's.
14. **vakr sends its own state only to a hirdir that takes it.** hirdir 0.9.26 and earlier refuse a whole import file that has a column that they don't know (hirdir's `src/hirdir/io/files.py`, called for each JSON record). A refused file would leave every device in it unreported. hirdir 0.9.27 takes the column (its decision P-389). So vakr reads the format version of hirdir's last bundle: from 1.1.0 each row has the state, and before it none has. hirdir writes that version as a constant (its `src/hirdir/io/bundle.py`), and 0.9.27, the release that takes the column, writes 1.1.0. `vakr inventory report --dry-run` shows each state, or ends with one line that says why they are left out.
15. **vakr's copy of the format is contract 1.1.0** (E.43 #1). It adds three examples: a bundle from hirdir with `ping`, a bundle from vakr with `own_admin_state`, and one that fails with an unknown state. vakr reads the new invalid one all the same, because vakr takes no observations from a bundle.
16. **hirdir's part is in hirdir 0.9.27** (2026-12-18): a device that it watches by ping only goes out as `ping`, it reads vakr's own state from the report and shows it, and its bundle says 1.1.0. With an older hirdir nothing changes, and vakr's report stays as it was. `make hirdir-test` checks both states end to end with 0.9.27 and later (CFG-025).

**Interfaces: Ignored, a tier for many interfaces at once, and the `ifIndex` column** (META-011, UI-017, MVP-ACC-10; the Architect, 2026-12-17). He asked for check boxes on a device's interface table, to change one, several or all interfaces at once, for Ignored interfaces that vakr need not poll, for the sections Primary (High priority first), Other and Ignored, and for the `ifIndex` beside each interface.

| Setting or bound | Value |
|---|---|
| Interfaces in one tier change | 1 to 1,000, all of one device (`MAX_TIER_INTERFACES`) |
| Rows of a page of the Ignored section | 25, as in Other |
| Rank of Ignored in every list | 5, after Other |
| Metadata migration | 0017 |

17. **Ignored is a fourth tier, `ignored`, and only a mark gives it** (the Architect, 2026-12-17; replaced by E.48 #20: a keyword may give it too). The collector's poll plan leaves an Ignored interface out (`build_plan`, one place), so it gets no counters and no status records. A keyword never ignores: `keyword_interest` keeps its CHECK, and `FromDescription` refuses `ignored`. A policy rule's `annotations` refuse it too, as they did before. Migration 0017 lets `interest_mark` hold it, with the column swap of 0015; no `version` moves. Discovery still walks the interface, so it keeps its identity, its name and its description, and stays in its device's list.
18. **No list, ranking or graph shows Ignored unless it asks.** `InterfaceScope` with no tier leaves Ignored out (`interest_listed`). So the device's Primary and Other tables, the graph cards, the interface list, the dashboards, the overview and both rankings leave it out, even with samples from before it was ignored. `interest=ignored` lists it. The store's filter (`InterfaceFilter`) still finds every tier, so discovery, apply and planning see the interface. A dashboard can't filter for Ignored: the form doesn't offer it, and the API refuses it (422). vakr has no interface alert, so none needs a change.
19. **An interface that carries a circuit can't be ignored:** the WAN rates need it. It carries one when it is marked a WAN circuit or has a circuit field (`CIRCUIT_MARKS`: the carrier, the two circuit IDs, the type, the three rates, or hirdir's key). The record refuses it (`InterfaceAnnotation`). Each way in says so, with the reason "it carries a circuit, so it can't be ignored: the WAN rates need it": the file's `[[interface_annotations]]` entry and an import, the file against hirdir's circuit, the API's `PATCH` and the tier route (422, by field), `vakr interface annotate|tier`, and the web UI. When hirdir lands a circuit on an Ignored interface, the Ignore goes: hirdir decides the circuit, and a circuit needs polling.
20. **One tier for many interfaces of a device, all or nothing.** `POST /api/v1/devices/{uuid}/interfaces/tier` (admin), `vakr interface tier` and the check boxes of a device's page set High priority, Primary, Other or Ignored on 1 to 1,000 interfaces of one device. 1,000 is more than the largest device in MVP scope: the stack in the plan has about 170 interfaces, and a stack of eight 48-port switches has about 600. The tag route keeps its 500 (E.37). The change reads the device's interfaces once. An interface that `inventory.toml` governs refuses the whole change by its place in the request (`interfaces[n]`, META-008), as an interface with a circuit does when the change ignores it (#19).
21. **Clearing Ignore takes the mark away.** The interface goes back to the tier its description gives, else Other (replaced in part by E.52 #20: then a policy rule's tier, else Other). vakr doesn't keep the tier it had before: that would be a second column for a rare case, and the admin sets it again in the same step. A clear leaves a mark that isn't Ignored as it is, so **Stop ignoring** on a mixed selection changes only the Ignored ones.
22. **The `ifIndex` column is for display only.** A device's interface tables show the `ifIndex` of the last discovery, for troubleshooting and for a comparison with other tools. It can change after the device restarts, and vakr never uses it as identity (invariant 6). The web UI guide says so.
23. **One audit event for each interface that changes:** `interface.ignore` when it becomes Ignored, `interface.unignore` when it stops being Ignored, else `interface.annotate`. The annotation `PATCH` uses the same names.
24. **`vakr interface tier DEVICE IFNAME... --tier TIER`** sets one tier on many interfaces of one device, and `--unignore` clears Ignore, as `vakr interface tag` does for tags. `vakr interface annotate --interest ignored` changes one interface.
25. **The acceptance reports expect nothing from an Ignored interface.** `read_inventory` leaves it out, so the gaps report (MVP-ACC-10) and the coverage report (MVP-ACC-02) don't judge it. Once its Ignore is cleared, the gaps report judges it from the last `interface.unignore` event, as a new interface: the time it was ignored is no gap. Every way that clears Ignore writes that event: the tier change and the annotation edit as their own event, and a file apply, a claim and hirdir's apply beside theirs (`note_unignore` in `inventory/writes.py`). hirdir may take an Ignore back only with the circuit it lands (`domain/decides.py`, #19).
26. **Its history starts again.** While an interface is Ignored, vakr stores nothing for it, so its graphs show no data for that time, never zero. Its counter baseline goes when it leaves the plan, so the first sample after it comes back has no baseline, and its first rate comes one interval later. Stage 1 forgets its last status too, so its first status record after it comes back is a baseline record, as after a collector start.

**Gaps.** A file's `interest = "ignored"` on an interface whose circuit hirdir decides, by an import or a claim, is refused by the record: the reason is given, without the line. The coverage report reads no audit events, so it judges an interface whose Ignore was cleared in its window over the whole window.

**Bulk add** (META-010, 27.4; the Architect, 2026-12-17). An admin adds many devices at once on the New device page: a list of names and poll addresses, and the fields they share.

| Setting or bound | Value |
|---|---|
| Devices in one bulk add | 1 to 500, as in one bulk change (E.37) |
| A request's size | `api.max_body_bytes` (64 KiB by default, E.30) |
| A name or a poll address | 255 characters at most, as in a device body |

27. **A switch on the New device page:** One device, or Several devices. Several shows a box, **Devices** ("Name and address, one per line"), to the right of the fields that every device gets, and below them on a narrow screen. The shared fields are site, SNMP credential, tags, groups, state, poll interval, reachability and comment. They are the one-device form's own fields, from one component (`DeviceFields.svelte`). The rediscovery interval and the address family stay in the one-device form: they suit one device.
28. **The checks of an import, and creates only.** Each line becomes the `[[devices]]` table that a CSV import row gives, with the shared fields, and goes through `parse_device` and `plan_import` (E.38). So a name or an address twice in the box, an address that another device polls, the target guardrails, the site and the credential are checked as an import checks them. A bulk add only creates: a name in use, by a retired device too, is a problem on its line (`creates_only`), never an update.
29. **Each problem where the admin finds it.** The API names a line's problem at `body.devices[n].<field>`, and a shared field's problem once, at `body.<field>`, not on every line. The page shows a table of line, name, address and "Ready" or "Problem:" with the words. A shared field's problem sits beside the field, and a message that names `devices[n]` says "line N" of the box. While a shared field fails its own check, the lines are still checked against storage, without that field.
30. **Bounded.** 1 to 500 lines in one request, the bulk bound of E.37. The page refuses more before it sends anything. The request also stays within `api.max_body_bytes`.
31. **Check, then all or none.** **Check** (`check_only`) writes nothing and answers 200 with every problem. **Add N devices** shows only after a clean check of the same box and fields. The add checks again in its own unit of work and adds every device or none (422, naming each problem).
32. **Owned and audited as an import.** A bulk add is an import of a list from the web (E.38 #1). Its devices are API-managed, `api:import`, and an admin edits them as any other. Each device gets its own `inventory.import.device.create` audit event with the admin's name and the request ID, and the list one `inventory.import` event, "bulk add: N create" (SEC-018, AUDIT-001).
33. **Admin only,** as every other device write (`POST /api/v1/devices/batch`). With hirdir as the source, hirdir adds the devices: 409 `refused` (E.43 #16), and the page says so in place of the form.
34. **The box takes a paste from anywhere.** A tab, else a comma, else spaces separate a name from its address. A cell may be in double quotes, with `""` for a quote inside. Blank lines are skipped, and so is a first line that is a header (`name`, or a second cell that says `address`). A spreadsheet's empty last columns are dropped. An IPv6 address holds no separator, so it reads as one cell. A line with no name, no address or more than two cells is named in the table and not sent.
35. **The state field writes vakr's own state** (`own_admin_state`), as the one-device form does. It never touches a source's state.
36. **After the add** the page lists each device added, linked to its page, and each warning once, such as a device with no SNMP credential. The device list has no filter for a set of devices, so the links lead to them.

**The Health page and its measures** (OBS-001, OBS-004, OBS-007, MVP-ACC-10; the Architect, 2026-12-17).

| Setting or bound | Value |
|---|---|
| Ranges of the graphs | 1 h, 24 h, 7 d |
| Points of one series | one per report up to 1 h; else at most 720 buckets (120 s at 24 h, 840 s at 7 d), each with mean, minimum and maximum |
| Health reports read for one collector | at most 20,160 (7 d at one each 30 s) |
| A gap in a series | no report for more than 150 s (the silence of E.44 #22), or a bucket with no value |
| Rows of the slowest devices | 20 |
| Rows of the slowest requests | 20, each kept 24 hours |

37. **Six measures in each health report.** The kernel boot ID, the collector's CPU in percent of one processor and the host's in percent of all its processors, both over the report's period, the collector's resident memory, and the host's memory in use (total less available) and in all. `vakr.app.collector.resources` reads them in a worker thread, with no new dependency: the host's from `/proc`, and the collector's own CPU time and memory from `vakr.metrics.process`, as its `/metrics` reads them. The first report after a start has no CPU values. A missing file, a short read, or a counter that went back gives no value: missing, never zero.
38. **Telemetry migration 0005 adds them to `obs_health_hot` alone**, and health reports stay in that staging table from then on, as interface status records do (E.35). **Contradiction recorded:** the build plan said "columns of `obs_health`". A day partition takes a new template, and a new template is breaking (E.14 #3): it would need the `manual-update-required` marker. The choice: `ALTER TABLE ... ADD COLUMN` on the staging table, which is additive, and the family joins `KEPT_FAMILIES`. The day partitions it had keep their rows until retention drops them, and read the new columns as `NULL` (`layout.HOT_ONLY`). Retention deletes kept health rows behind the native horizon. Health stays in `repl_log` (family 5), so a peer copies the measures. **Gap:** a report that the previous release moved to a day partition, and that replication sends again, is stored twice; reads then show it twice.
39. **The wire takes six new keys in schema version 1** (`Field.added`). A reader takes a missing one as `null`, so records of the previous release still read. That release refuses the new keys: between the two updates of a pair, the node still on it copies no observations from the updated one, and catches up after its own update. A rollback leaves the few health records still in the spool unread.
40. **A host restart** (MVP-ACC-10, E.44 #24). A stop across which two reports in a row have different boot IDs is `host_restarted`, "host restarted (a new boot ID between two health reports)". A stop with the same boot is `collector_stopped`, as before. Reports without a boot ID change nothing.
41. **`GET /api/v1/health/performance?range=1h|24h|7d`** (viewer) answers the graphs as graph views: CPU, memory (with the host's memory as a line), event-loop lag, polls late and missed, and spool use. Each collector keeps its own series (MPOS-008).
42. **The slowest devices** rank each polled device's latest poll from each collector, from its start to its end. A Disabled or Retired device is left out, since nothing polls it. A Maintenance device is listed, since it is polled. A Ping device's time is its ICMP cycle alone. A poll that did not run has no time and is left out.
43. **The slowest requests** are this API process's: at most 20, each for 24 hours, with the route group, the method (`other` for one outside the standard set), the status label, the end time, and the duration. Never a path, a query string, a header, or a body. A restart of the API empties the list.
44. **One page, Health** (`/health`; `/collectors` sends the browser there). It holds the collectors and their reasons, the API's components, then the recent problems, and for admins the checks (E.44 #15, #18; the API still checks the checks), then Performance. The Admin page keeps kiosk tokens and operations. The range picker is three buttons: `RangePicker`'s presets and custom ranges don't match the three bounded ranges.
45. **Who sees what.** The performance answer and `GET /api/v1/trouble` take `Permission.VIEW`, and the page shows the recent problems to every role: the night shift reads them, and a row holds a device name, a kind and a time, never an address or a secret. `GET /api/v1/health/checks` takes `Permission.ADMINISTER`, and only admins see the checks (the Architect, 2026-12-18).
46. **Words.** The navigation label is "Health". The graphs are "CPU (percent)", "Memory", "Event-loop lag", "Polls late and missed", and "Spool use (percent)"; the series are "Collector" and "Host" with the position.

### E.46 Observed hardware and object sets

vakr keeps what a device reports of its hardware, and reads more SNMP objects from the devices that need them (ADR-038; DISC-002, DISC-004, DISC-008, DISC-009, POLICY-003 to POLICY-005, META-001, META-016, META-018, META-019, META-023, MPOS-003, CFG-016, CFG-025, FIELD-002, FIELD-005, FIELD-009). It also takes hirdir's record of the hardware, and tells hirdir what it saw (hirdir P-336). The Architect accepted ADR-038 on 2026-12-17. Phase 1a is vakr alone; phase 1b adds hirdir's catalog once hirdir exports it. An **object set** is a named list of SNMP objects, and the devices that take it. Its **values** are what a device answered. The Architect confirmed the limits below on 2026-12-19.

| Setting or bound | Value | Why |
|---|---|---|
| Objects in one set | 32 (`MAX_OBJECTS_PER_SET`) | ENTITY-MIB's physical table has 19 columns; a set reads one table or a few |
| Sets one device takes | 16, the packaged ones included (`MAX_SETS_PER_DEVICE`) | Each set adds requests to an agent that may be weak (ADR-038, Risks) |
| Rows kept of one table object for one device | 256 (`MAX_ROWS_PER_OBJECT`) | A stack of nine has 10 chassis and stack rows and 18 stack ports; an LLDP table of a large switch fits |
| Rows one walk reads | the session's `snmp.max_walk_rows` (E.23: 10,000) | A large modular chassis has a few thousand ENTITY-MIB rows. A walk stopped there fails its object, which keeps its stored rows, and the read is partial. When the walk is an anchor's, or its table holds another of the set's objects, the whole read fails (#62) |
| Characters of one stored value | 1,024 (`MAX_VALUE_CHARS`); a longer value is cut there | `SnmpAdminString` holds 255 octets, and a hex value 3 characters for each |
| Changes kept in a device's history | the newest 200 (`MAX_CHANGES_PER_DEVICE`) | A swap of every member of a stack of eight changes about 80 values; a quiet device keeps none |
| Changes the device page shows at first | the newest 10 (`FIRST` in `HardwareChanges.svelte`); a button shows all | One member that goes or comes changes about 15 values |
| Tables in a set's `match` | 8 | A set matches on a few cases, not a list of devices |
| Members on record of one stack | 100 | hirdir takes at most 100 observed members of a stack |
| Devices in one read of the store | 1,000 (`MAX_DEVICES_PER_READ`) | A page of a device list or an export, in one query |
| Records of one walk of the field kit | 50,000 (`--max-walk-records`, 100 to 1,000,000) | An estimate, not yet measured: a stack of nine with every port in use has about 20,000 ENTITY-MIB records, and a large switch's `ifTable` about 15,000. The bundle stays a few megabytes a walk |
| Metadata migration | 0018 | |

**The store** (META-001, DISC-008).

1. **One store for every set** (the store's shape). `inventory_value` keeps one row for each value: device, set, object, row index, the value as text, and `since`, when it was first read as it is. `inventory_read` keeps the last read of each set on each device. `inventory_change` keeps the history. ADR-038's hardware is the `entity-physical` set's rows, and the observed model, serial number, form and members are derived from them in one place (`domain/observed.py`, `domain/observed_identity.py`). So phase 2's sets need no new table and no migration. ADR-038's `device_hardware` and `hardware_history` tables are not built.
2. **The system group is the set `system`.** Discovery writes it from the read it makes already (DISC-004): `sys_descr`, `sys_object_id`, `sys_name`, `sys_contact` and `sys_location`, at the row index `0`. It has no set file, so no rule can leave it out. `sysUpTime` is not kept: it changes at every poll.
3. **A row index is the OID suffix after the object's OID:** `0` for a scalar, `1000` for the row of `entPhysicalIndex` 1000. It is text, so a table with an index of several parts fits. It is where the row is now, never identity: ENTITY-MIB may number its rows again after a restart (invariant 6), and then the history shows the change.
4. **Values are stored as text, by the object's syntax:** `text` (UTF-8), `hex` (bytes as colon-separated hex, such as a MAC address), and `integer`, `gauge` and `counter` (decimal). ADR-038 named `text`, `gauge` and `counter`. `integer` is added because an enumeration such as `entPhysicalClass` is no gauge, and `hex` because a `MacAddress` is no text.
5. **A blank answer is kept as the device gave it; what is derived from it is missing.** ENTITY-MIB uses a zero-length string for "not known". The store keeps the answer, and a serial number, model or maker derived from it is `null` with the reason `blank`, never an empty string (invariant 1).
6. **Each missing value has a reason** (DISC-008): `not_read` (the set was never read), `unsupported` (the device has no such object, its walk is empty, or the set's `requires` did not answer), `read_failed` (the read failed), `blank`, and `not_found` (for example, a stack with no single active member, or a read that kept no row). A blank system group value is missing with the reason `blank` as well (`SystemGroup.reasons`).
7. **A read never erases what it could not read** (DISC-008). A failed read keeps every value. An object whose read failed keeps its rows, and the read replaces the rest. The read records the objects the device does not have (`unsupported`), for capability memory (DISC-009), and those that failed. A read that stops early in an anchor's table, or in a table of two or more of the set's objects, fails the whole read, so no table holds values of two reads (#62).
8. **The history.** A set's first read on a device is the baseline and writes no history. Each later change, appearance (the old value `null`) or disappearance (the new value `null`) adds one row, with its source and time. A value's `since` moves only when it changes. The store keeps the newest 200 changes of each device and deletes older ones as it writes.
9. **The peer copies the store** (MPOS-003). The three tables mirror the primary: what it pruned leaves the peer too. Each read moves `inventory_read.read_at`, so each discovery of a device changes the copy once: about 100 changes a day at the MVP's scale. A device holds about 15 to 70 values, and E.13's bound of 500,000 rows holds that at the 4,000-device design point. The product of the limits above is far larger, and the sets that operators add (phase 2) must be measured against it. The history is the largest part at its bound: 200 rows of each device, 20,000 at the MVP's 100 devices, but 800,000 at 4,000 devices, over E.13's bound, where the copy to the peer stops with an error. Before the design point, the history's bound, or its copy, is checked again: the Architect kept 200 for now (2026-12-19).

**hirdir's declared hardware** (META-016, E.43).

10. **What hirdir declares is columns of the device,** read-only, as `form` is (E.43 #30): `declared_vendor`, `declared_pid`, `declared_model_name`, `catalog_entry_hid`, `declared_kind`, `declared_type`, `declared_function`, `declared_serial_number`, `expected_members` and `declared_members` (`FromSource.hardware`, `DeclaredHardware`). A stack's members on record are one JSON list, `{hid, position, role, serial_number, pid, name}` each: no query reads inside it, and it goes with its device through the pull, the plan and the copy to the peer.

**What is derived** (ADR-038 decisions 1 and 3).

11. **The observed form.** More than one chassis(3) is `stack`. One chassis is `single`, also under a stack(11) entry: a Catalyst 9300 alone reports one (the Architect, 2026-12-19). No entry is `null`, with the reason. Clusters come later (the Architect, 2026-12-17).
12. **A stack's identity is its active member's.** The active member is the one master (`cswSwitchRole`). Its chassis row is the switch table's index, which is an `entPhysicalIndex`, and gives its serial number, model and maker name (each member's `vendor`, which the report to hirdir sends, P-336). With no master, or two, the identity is `null` with `not_found`: vakr never guesses among a stack's chassis. A switch number that two rows of the switch table give is a conflict: neither row is a member, so the device page, the API and the report to hirdir never show one number twice. On Cisco, an interface whose first number, before a slash, is a member's switch number is on that member: `TenGigabitEthernet2/1/4` is on member 2. `Vlan20`, `Port-channel1` and the management port `GigabitEthernet0/0` are on none.

**Matching** (POLICY-003, POLICY-005).

13. **Ten facts of the device** (an eleventh, `observed_catalog_entry_hid`, in E.49 #3): `vendor`, `enterprise_number`, `pid`, `catalog_entry_hid`, `kind`, `type`, `function`, `form`, `observed_form` and `sys_object_id` (`HardwareFacts`; `DEVICE_FIELDS` lists the facts of a device alone). Any policy rule may match on them too. `form` and `observed_form` take the fixed values `single`, `stack`, `cluster` and `cluster_member`.
14. **Each fact has one meaning.** A declared fact is hirdir's alone: without hirdir it is unknown and matches no pattern. vakr never fills it from what the device reports. A set for a device that hirdir does not describe matches on `enterprise_number`, `sys_object_id` or `observed_form`. Phase 1b adds the model that vakr recognizes from the catalog: `observed_catalog_entry_hid`, done in E.49 #3.

**The set files** (ADR-038 decision 4).

15. **TOML, one `[[object_sets]]` table for each set:** `name`, `class` (`inventory`), `match` (one table or a list of tables: a device takes the set when any one matches; none means every device), `requires` (the name of one of the set's objects: it is read first, and when it does not answer, nothing else is read and the set is `unsupported`), `rows` (`column` and `values`: only the rows whose value of that table object is listed are kept; the reader walks that column first and reads the other columns of those rows alone), and `objects` (`name`, `oid`, `table`, `syntax`, `unit`). A table object names a column: its OID without the last arc is the table's entry, which all the table's columns share. The reader finds a table that way, with no key in the file (#61). The packaged files are in `src/vakr/defaults/objects/`, and the package puts them in `/opt/vakr/share/defaults/objects/`. Each file names the MIB text that its OIDs were checked against: RFC 6933 for ENTITY-MIB, and Cisco's CISCO-STACKWISE-MIB and CISCO-SMI. `entity-physical` keeps the chassis(3) and stack(11) rows. `cisco-stackwise` matches `enterprise_number` 9 with `form` or `observed_form` `stack`. That is narrower than ADR-038's "`form` or `observed_form` `stack`", so vakr never asks another maker's stack for a Cisco table.

**Reading the sets** (DISC-002, DISC-009, POLICY-004, POLICY-005).

16. **The loader** (`policy/object_sets_file.py`) checks every key of a set file, the match facts against `DEVICE_FIELDS`, each pattern as the policies check theirs (POLICY-005), and the limits above. A file that breaks one is refused, with a message that names the file, the set and the limit, such as `big.toml: object_sets[big].objects: holds 1 to 32 objects (E.46)`. Two sets of one name are refused.
17. **The packaged sets load from the Python package** (`vakr/defaults/objects/`), as the option catalog does, in development and in the package alike. `vakr config defaults --output` writes a read-only copy to `/opt/vakr/share/defaults/objects/` for operators, so the package build installs it with the other defaults.
18. **Sets add up.** A device takes every set with no `match`, and every set one of whose match tables matches. It takes at most 16, in load order; the rest are not read, and `explain` says why.
19. **`object_sets_exclude` in a policy rule** names sets that the rule leaves out of the devices it matches. Every matching rule adds to the list; no rule takes a set back. Such a rule matches on the facts of the device alone (`DEVICE_FIELDS`, and `tags` as the device's tags): one that names an interface fact is refused. A rule that only leaves sets out is valid.
20. **`vakr policy explain`** shows, after the interfaces of each device in its facts file, each packaged set and why the device takes it or not: every device, the match table that matched, the first condition that failed in each table, the rule that left it out, or the limit.
21. **The read order:** `entity-physical` first, then the other sets in load order. Before each set, the facts are worked out again from the stored sets and the fresh reads, so `cisco-stackwise` matches on the `observed_form` of this discovery. A fresh read that failed counts as the stored one, as the store keeps it (#7).
22. **Inside a set:** the reader reads the anchors first: the `requires` object, then the row filter's column. An anchor that is a table object is walked, inside the session's `snmp.max_walk_rows`. The row filter picks its rows from the whole column, then keeps at most 256, so a large table keeps the rows it wants. A `requires` object in the filter's table keeps those rows too. The other columns of an anchor's table are read by GET at that anchor's rows, at most 256 (#61). A `requires` row whose value is of another type is still asked (#24). A column of a table with no anchor is walked whole, such as `cisco-stackwise`'s stack ports, which `ifIndex` indexes. A scalar is its `.0` instance. The scalars and the columns go in one GET list, which the session splits by its size limit (`snmp.max_varbinds`). A walk stopped at the row limit or by a timeout, or a GET with no answer, fails its object (#7). In an anchor's table, or a table of two or more of the set's objects, it fails the whole read (#62). A row index longer than the store keeps (256 characters) fails its object, never the device's discovery.
23. **The outcome:** `unsupported`, every object listed, when `requires` or the row filter's column gives no value, or no object answers; `failed`, every object listed, when nothing could be read, or when a read stopped early in an anchor's table or in a table of two or more of the set's objects (#62); `partial` when an object failed, a value was cut, or a limit stopped a read; else `complete`, with the objects that gave nothing listed as unsupported. A complete read with no row kept derives `not_found`.
24. **A value of another type** than the set's syntax (text where an integer is due) is never guessed at: its object is listed as failed, and the read is partial. In `requires`, the row stays: the table's other columns are still read there, and keep their values.
25. **Capability memory is kept for each set** (DISC-009). A set whose last read was `unsupported` is not asked again until `snmp.capability_reprobe_interval` (E.9: 7 days) has passed since that read. An object that one read finds unsupported is asked again at the next discovery: an empty walk costs one request. The memory holds for the address and the hirdir key that the read had: a device with a new one is asked again at once (#60), since new hardware may have what the old lacked.
26. **The system group is written from discovery's own read** (#2): a blank answer as `''`; an object the agent did not give is unsupported, or failed when the GET did not complete.
27. **The primary alone reads and writes sets.** The collector's inventory service on the primary offers the read; a peer's inventory does not, and copies the store (#9).
28. **All of one discovery's reads are written in one unit of work, before the new poll plan is built,** so the plan's policy facts see the fresh hardware.
29. **A stored set that a device no longer takes is dropped** at its next discovery: its values and its last read go, and its history stays. Why: a set left out by a rule, or a stack that became a single switch, would otherwise feed old members to the device page and to the report to hirdir as if they were current. The history records what the device changed, and vakr only stopped asking. A later read of the set is a new baseline.
30. **Policy facts carry the hardware.** The facts for a poll plan and for discovery take the device's hardware facts from its stored `system` and `entity-physical` sets, one query for each device's plan.

**hirdir: the pull, the first match and the report** (META-018, META-019, META-023, E.43).

31. **The pull copies what hirdir declares.** Of each device: `vendor`, `pid`, `model_name`, `catalog_entry_hid`, `kind`, `type`, `function` and `serial_number`. Of a stack: the device group with the device's `id` and the type `stack` gives `expected_members` and `members` (hirdir's bundle sends a stack as both). `null` clears a field of the copy, and a field left out keeps it (E.43 #4). A unit that breaks the format refuses the bundle (E.43 #2). A text that breaks vakr's rule for a name, such as a control character, or a stack of more than 100 units, makes that one device wait with the reason, and the rest is applied. A cluster's group is passed over (clusters come later).
32. **A device that is no stack has no units.** Where the bundle gives the form and it is not `stack`, the pull clears `expected_members` and the units on record. A stack whose group is missing from the bundle keeps its copy.
33. **A change of the declared fields is an update.** The plan shows each field that changed, such as `hirdir's pid: C9300-24P -> C9300-48P`, and the units by number and serial number, ten at most. The apply writes it, and the device's version moves, so the collector loads its plan again. That is wanted: policies and object sets match on `kind`, `type`, `function`, `catalog_entry_hid` and `form` (decision 13), so such a change can change what is polled. It comes when a person edits the record in hirdir. As after any change, the next two minutes of readings don't count for the status in the report (E.43 #31); the hardware that vakr saw still counts (#39).
34. **`adopt` keeps the copy; `match --undo` clears it.** `vakr inventory adopt` leaves it as hirdir gave it last, as it leaves the form (E.43 #33), and policies still match on it. A return to hirdir brings it up to date. `vakr inventory match --undo` takes it away with the rest of what only hirdir says of the device.
35. **`sysName` at the first match** (ADR-038 decision 5; E.43 #8). The pull reads the `sysName` of each device that is vakr's own from the store's set `system`, 1,000 devices to a query. It compares the first label with hirdir's host name, and the whole name with the FQDN, without regard to case and without a dot at the end. A blank `sysName`, or one never read, is not compared. The proposal names `sysName` as what agrees, and a person confirms it as a match on a name.
36. **An item's row gives the hardware that vakr saw** (P-336): `observed_vendor`, `observed_pid` and `observed_serial_number` of the chassis, or of a stack's active member (decision 12), with `hardware_observed_at`, when the `entity-physical` read began (#59). Only what was seen is sent, never a blank. hirdir takes the three together, so one left out is cleared there: it was not seen. Where nothing was seen, the row has none of them, and hirdir keeps what it had.
37. **A stack's row gives its members:** `observed_members`, each `{position, serial_number, vendor, pid, role}` with only the values seen, and `members_observed_at`, the earlier start of the `entity-physical` and `cisco-stackwise` reads. The roles are `master`, `standby` and `member`. A switch whose role is notMember, one only provisioned or gone, is left out: hirdir marks its unit `not_seen`. A cluster's row gives no hardware, even where its ENTITY-MIB shows two chassis: hirdir takes members on a stack alone, and refuses the whole row otherwise (#31). A member with no chassis row is sent with its number and role alone: it is there, and its serial number is not known. `observed_master` is not sent: the role says which member is master, and `observed_master` names an item by its serial number, which may fit none.
38. **A vendor left blank is not sent.** A Cisco stack leaves `entPhysicalMfgName` blank. vakr sends no vendor then, and hirdir compares the PID alone. vakr does not send the enterprise number in its place: hirdir finds a vendor by it only where its record has the number, and would mark the hardware as different otherwise.
39. **Which reads count.** A read counts while the device still has the address and the hirdir key that it had when the read began (#59), and its outcome is `complete`, or `partial` with no object failed. A read that failed, in part or whole, or kept nothing, sends nothing. So does a read with no address or no key on record. A rename, a change of state, or a pull that changes other fields keeps the hardware in the report. New hardware has a new key or a new address, so vakr never reports the old hardware for the new item. A row for new hardware that no apply has taken (E.43 #31) sends no hardware: what vakr saw was the old box. Why: until 2026-12-19 (the Architect), a read counted only when it ended two minutes or more after the device's last change, as a reading does for the status. A new device is discovered within a minute, and then once a day. So after a change hirdir waited up to a day for the hardware, and `make hirdir-test` never got it.
40. **A value that hirdir would refuse is left out:** one longer than hirdir takes (200 characters for a vendor, 100 for a PID or a serial number), or with a character that can't be printed or can't be seen. The second is E.41 #19's rule for a name, which hirdir's P-390 shares: some such characters, such as U+3164, still print. hirdir refuses a whole row for one such value (since 0.9.27, P-390). hirdir takes every column of decisions 36 and 37 since 0.9.20, so they need no newer bundle, unlike `own_admin_state` (E.45 #13).
41. **`vakr inventory report --dry-run`** shows in short what each row says of the hardware, such as `seen C9300-48P FOC0000A101` or `seen 3 members`. `--json` shows each row whole.
42. **The report reads the store 1,000 devices to a query:** five queries at the 5,000 devices of a report (E.43 #31), never one for each device.
43. **The shared format gains hirdir's catalog** (netops-contract D-21, contract 1.2.0): two optional lists, `vendors` and `catalog_entries`. vakr's copy in `contract/netops/` is 1.2.0 (replaced by E.50 #17: 1.4.0). Until phase 1b vakr passes the catalog over. A vakr with an older copy reads a 1.2.0 bundle too, and logs the two names as fields it doesn't know (E.43 #3). So the two releases may come in either order. What hirdir's exporter writes is in a brief to the hirdir session.

**The read side** (META-001, DISC-008, ADR-038 decision 1).

44. **One view of a device's hardware** (*amended by E.55 #18*: the page's Hardware part leaves the system group to the Summary). `GET /api/v1/devices/{uuid}/hardware`, `vakr device hardware` and the device page's Hardware part show one view (`HardwareView`, built in `query/hardware.py`): the system group, the chassis and stack entries, the observed form beside the declared `form`, a stack's members and stack ports (#65), the observed vendor, PID and serial number, hirdir's declared hardware, the differences, and when each set was last read. Every role that reads a device reads it, and its history (#63). `system.object_id` is `sysObjectID`, an OID and not a record's ID, so API-002's check of `_id` fields leaves it out.
45. **A missing value is `null`, and its reason is beside it,** in the `reasons` of its part, by field name: the system group's, the identity's, each entry's and each member's, and the view's own for `entries` and `observed_form`. A member's model, serial number and maker are `blank` when its chassis row is there and `not_found` when it is not. Its role, state and MAC are `not_found` when missing. An entry's missing text takes its reason from the store (`value_reason`). The lists, the CLI and the web UI show a reason in words (`REASON_WORDS`): not read yet, not supported, read failed, left blank, not found.
46. **The device list carries the observed values.** Each row gains `observed_vendor`, `observed_pid` and `observed_serial_number` as readings, and so does the device screen's row. One read of the store fills a whole page (at most 500 rows, E.19), never a query per row. A row that no such read filled holds `null` there.
47. **The device CSV export carries them too,** as three columns after `comment` that the import does not read, as it does not read `alias`. A missing value is an empty cell (E.38). The export reads the store once for each 1,000 devices (`MAX_DEVICES_PER_READ`). The TOML export leaves them out: `inventory.toml` has no such keys.
48. **What is compared.** A difference is listed for the device's PID and serial number, the count of a stack's members (a switch whose role is `not_member` is not counted), and the PID and serial number of each member that hirdir records at a position. Values are compared trimmed and without regard to case. A value missing on either side is no difference: missing data is never a value (invariant 1).
49. **The vendor is not compared in phase 1a.** hirdir's vendor is a catalog name, such as "Cisco". ENTITY-MIB gives "Cisco Systems Inc", or a blank on a stack. The catalog's other names for each vendor (phase 1b) make the comparison possible.
50. **The form is compared** where hirdir records `single` or `stack` (the Architect, 2026-12-19): a stack that hirdir records as single, or a stack that reports one chassis, is a difference. A cluster's form is not compared; clusters come later. The rule is in one place: `differences` in `query/hardware.py`.
51. **Text from a device is untrusted.** The store bounds each value at 1,024 characters. The web UI escapes it, the CLI prints a control character as `?`, and JSON carries it as text.
52. **The read side adds no schema and no migration.** It reads the store and the device's declared columns of migration 0018.
53. **The history and the stack ports are shown too** (the Architect, 2026-12-19). The history of changes (#8) has a route of its own (#63), `vakr device hardware DEVICE --history` and a Changes list on the device page (#64). Each stack port is shown with its state, named by an interface for display only (#65, #66).

**The field kit** (FIELD-002, FIELD-005, FIELD-009; the Architect's decision 8 of 2026-12-17).

54. **The `snmp` profile walks ENTITY-MIB's `entPhysicalTable` and CISCO-STACKWISE-MIB's `cswStackInfo`** for every listed device, into `entPhysicalTable.txt` and `cswStackInfo.txt`. They are walks of a device, as the others are, so no new profile is needed. A device without them answers the first request with the end of the subtree. The kit walks the whole tables, not only the rows that vakr keeps, so a fixture holds what the device really has. The operator guide says how to walk a stack, and a Catalyst 9300 alone, whose walk checks #11 on a real switch.
55. **Each walk is bounded in records and in time:** `--max-walk-records` (50,000, in the table above) and `--walk-timeout` (60 s). At either limit the kit stops the walk program, so the device gets no more requests, and keeps the records before it. A walk stopped at its record limit is noted in the manifest, and is no error; a timeout is a step error, as before. The record limit covers every walk of the profile, IF-MIB's and IP-MIB's too. The kit sends GET and GETBULK requests alone.
56. **What `--pseudonymize` replaces in the two MIBs** (FIELD-005). `entPhysicalSerialNum`, `entPhysicalAlias`, `entPhysicalAssetID`, `entPhysicalUris` and `entPhysicalUUID` have every word replaced, as `ifAlias` has. A serial number gets the replacement that a serial-shaped word gets in any other text of the run, so one unit has one pseudonym. `cswSwitchMacAddress` is a MAC address, mapped as `ifPhysAddress` is. `entPhysicalMfgDate` stays as it is: a date names no one, and text would break its octets. Names such as `Switch 1`, models, descriptions and software versions get the generic scrub: known host names, addresses and serial-shaped words go, and the rest stays. A blank value stays blank.
57. **A capture becomes simulator data.** `tools/snmpsim/walk2rec.py` reads `cswSwitchMacAddress` as octets by default, as it reads `ifPhysAddress`, for a host whose net-snmp prints it by its DISPLAY-HINT. A test writes the stack of `hardware_dataset` as a walk, pseudonymizes it, and converts it: every OID and tag stays, and only the serial numbers and MAC addresses change.
58. **The system test with hirdir** (CFG-025). `lab-stk-01` is the Catalyst 9300 stack of three of `hardware_dataset`, `lab-rtr-01` a router with ENTITY-MIB and no stack table, and the other devices have no ENTITY-MIB. A phase after Reporting checks, through hirdir's API (P-336), that hirdir holds the router's observed PID and serial number, each switch of the stack with its position, serial number, PID and role, and no PID or serial number for a router with no ENTITY-MIB. hirdir's record of the stack keeps its two units; the test does not check hirdir's comparison of the two.

**Which reads count for the report** (META-023, DISC-002; the Architect, 2026-12-19).

59. **Each read keeps when it began, and the device that it polled.** `inventory_read.read_at` is when the read began, not when it ended. `poll_address` and `hid` are the address and the hirdir key of the device as the collector polled it (`SetRead`; two columns of migration 0018, changed before its release). The system group's read began when the discovery did. A value's `since` and a change's `changed_at` are the read's start too. Why the start: a read that began before a change and ended after it may have seen the old hardware. The peer copies both columns with the rest (#9).
60. **A new address or a new hirdir key starts a discovery.** The collector discovers such a device within `discovery_spread_s` (60 s), as it does a new device, and not at its next slot, which may be a day away (`discovery_due.replaced`, E.27). A walk that was running at the change still leaves the device due within that minute. Both nodes do this. Why: the reads made before no longer count (#39), and hirdir would wait up to a day for the new hardware. A rename or a change of state keeps the slot. A device that the first match joins to hirdir gets a key, so it is discovered at once too: its reads had none. So is a device whose match is undone, which takes the key away. Many such devices queue for `discovery_concurrency` (2), as a bulk import's first discoveries do. The collector compares with the device as it last knew it, and keeps that while the device is out of discovery, such as in the Ping state or with no credential: a device back with a new key is discovered within the minute. It keeps nothing across a restart, so a change made while the collector is stopped waits for the device's slot. Done in E.48 #7: the primary's start compares each device with its stored reads.

**The reader's tables** (DISC-002, DISC-008; the Architect, 2026-12-19).

61. **The reader finds a table from its OIDs.** SMI puts every column of a table right under the table's entry, and all columns of one entry share its index. So table objects whose OIDs differ only in the last arc are one table. The reader reads the table's other columns by GET at the rows of its anchor's walk (#22): the switch table's role, state and MAC address come in one GET, not in three walks. No key in the set file marks a table: each object would need one, and a wrong key could join two tables, which the OIDs cannot. The rule needs each table object to name a column, as #3 and `SetObject` say; the packaged sets do. A stack of three takes 6 SNMP requests for both packaged sets, against 8 when each column of the switch table is walked: `entity-physical` a GETBULK and two GETs of 36 values, `cisco-stackwise` two GETBULKs and one GET of 9 values (counted through vakr's request engine, with `snmp.max_varbinds` 30 and `snmp.max_repetitions` 25). At the bounds, 31 more columns of a 256-row table take about 265 GETs, against about 341 GETBULKs for 31 walks.
62. **A read cut short in a table fails the read.** When the walk of `requires` or of the row filter's column stops early, at `snmp.max_walk_rows` or a timeout, its rows are only part of the table. Reading the other columns at those rows would give some members new values and drop the rest until the next read. So the reader asks nothing more: the read is `failed`, with every object listed, and the store keeps every value (#7). The same holds when a GET of an anchor's table gets no answer, or when one column's walk stops early in a table of which the set reads two or more objects. The stopped columns would keep their old values beside the others' new ones, such as a member's new serial number beside its old model (the Architect, 2026-12-19). The reader marks the stop with a flag of its own (`cut`). A value of another type still fails its object alone (#24), and so does a stopped scalar, or a lone column such as the stack ports. The outcome is `failed`, not `partial`, because the read keeps nothing: a failed fresh read counts as the stored one for the next set's facts (#21), so `cisco-stackwise` still matches the stack that the stored `entity-physical` rows show. The report leaves the read out (#39).

**The history, the stack ports and the list's columns** (META-001, DISC-008, ADR-038 decision 1; the Architect, 2026-12-19).

63. **The history has a route of its own:** `GET /api/v1/devices/{uuid}/hardware/history` gives a device's changes, newest first, at most 200 (#8), in one query. Each change gives the set, the object, the row index, the old and the new value, the source and the time. It is not a part of `HardwareView`: the device page reads the view at each refresh, and `vakr device hardware` and API clients read it too. Up to 200 changes, each with two values of up to 1,024 characters, would make each of those reads larger. Only a reader that shows the history reads it. An old value of `null` means the value appeared, and a new one of `null` means it went: neither is a missing reading. A blank answer is `""`, as the store keeps it (#5); the CLI and the web UI show it as "— (left blank)".
64. **Where the history shows.** `vakr device hardware DEVICE --history` prints one line for each change, newest first, in the master time zone (TIME-003), as `entity-physical serial_num.3000: FOC0000A103 -> — (discovery)`: the object and its row index read as an OID instance. `--json` prints the API's answer in UTC. The device page's Hardware part ends with a Changes list: the newest 10 at first (the table above), and a button to show all. A device whose values never changed says "None yet."
65. **A stack port is named by an interface, for display only.** `cisco-stackwise`'s port table is keyed by `ifIndex`, which is never identity (invariant 6). `HardwareView.stack_ports` gives each port's `if_index` and state, the name of the interface that has that `ifIndex` in vakr's last discovery, and the member that the name gives by #12's rule. A port with no such interface shows as "ifIndex N", and its name and member are `null` with the reason `not_found`. A name that gives no member, such as `StackSub-St1-1`, keeps its name and has no member: vakr does not guess. The ports are listed by member, then `ifIndex`; those with no member come last. The name may be wrong after a restart that numbered the interfaces again, until the next discovery: it labels the port, and never joins it to anything.
66. **One read of the interfaces, and only for a stack.** The names come from one read of the device's interfaces that have a stack port's `ifIndex` (`InterfaceFilter.if_indexes`), made only when the device has stack ports. So a refresh of the page reads a few rows, not every interface of the device. The read stops at E.29's `max_device_interfaces` (2,000), as a device view's does.
67. **The device list's hardware columns are off at first.** A "Show hardware" box beside "Compact rows" adds Vendor, PID and Serial after the poll address (and Model, E.49 #1), from the rows' `observed_*` readings (#46). The address keeps the choice as `columns=hardware`, as it keeps `density`, so a bookmark keeps it. The list had no columns to choose before; the three are off at first so the list stays as wide as it was. A missing value shows "—", with its reason read out and shown on hover, as the list's other cells do. A long value is cut with "…" on screen and kept whole for a screen reader and on hover.
68. **Text from a device in the new views follows #51:** the history's values, the ports' names and the list's columns.

**Gaps.** The catalog, model recognition and `observed_catalog_entry_hid` came in phase 1b (E.47). Clusters, operators' own sets (phase 2) and metric sets (phase 3) come later. Two points left open on 2026-12-19 are done in E.48: a change made while the collector was stopped (#60; E.48 #7 and #8), and the device page's Changes list, read every 30 s (#64; E.48 #9).

### E.47 The model catalog and the model recognized

vakr keeps a copy of hirdir's model catalog and recognizes each device's model from it (ADR-038 phase 1b; META-001, META-016, META-017, MPOS-003, SEC-018, CFG-016, DISC-008). The catalog comes in hirdir's bundle, as two lists of contract 1.2.0 (netops-contract D-21): `vendors` and `catalog_entries`.

| Setting or bound | Value | Why |
|---|---|---|
| Models in one bundle | 20,000 (`MAX_CATALOG_ENTRIES`); with more, the catalog is left out and the last copy kept (replaced by E.49 #5) | Twice the 10,000 of hirdir's own test; about 8 MB at 400 bytes a model, inside the 32 MiB of a bundle (E.43) |
| Vendors in one bundle | 2,000 (`MAX_CATALOG_VENDORS`); with more, the catalog is left out and the last copy kept (replaced by E.49 #5) | A catalog names a few hundred makers at most |
| Metadata migration | 0019 | |

1. **The store.** Two tables of migration 0019, `catalog_vendor` and `catalog_entry`, hold the copy: each vendor's `hid`, name, other names and enterprise number; each model's `hid`, vendor, PID, PID aliases, name, kind, type, function and `sysObjectID` values. The lists are JSON text, which no query reads inside. A new catalog replaces the whole copy in one transaction, and an unchanged one writes nothing. A change adds one audit event, `inventory.source.catalog`, with the counts. The peer copies both tables, as it copies every record from hirdir (MPOS-003). At its bounds the catalog adds at most 22,000 rows to E.13's 500,000.
2. **The pull keeps it.** `vakr inventory pull`, by hand or from the hourly timer, keeps the catalog once the bundle passed every check; it is no part of the plan. A catalog over a limit is left out, and the pull keeps the last copy (replaced by E.49 #5). A bundle without the two lists, as hirdir 0.9.27 and earlier write, leaves the copy as it was. A vendor or a model with `record_status` `retired` is left out, and so is each model of a retired vendor. A model whose `vendor_id` names no vendor of the bundle refuses the bundle, as any reference does (E.43 #2). vakr keeps a record by its `hid`, so a record without one refuses the bundle. So does an enterprise number above 4,294,967,295, since an arc of an OID is 32 bits. The other rules of the catalog (one enterprise number to a vendor, one `sysObjectID` to a model, one PID or alias to a vendor) refuse nothing: hirdir keeps them (P-337), and #3 never guesses where they are broken.
3. **Recognizing a model.** The vendor is the one whose enterprise number follows `1.3.6.1.4.1.` in the device's `sysObjectID`. The device's PID (`entPhysicalModelName` of its chassis, or of a stack's active member: E.46 #12) is looked up among that vendor's models, or among all where no vendor is known: first as a PID, then as a PID alias, both trimmed and without regard to case, as the contract's rule. Failing both, the `sysObjectID` is looked up among all models. Each step takes a model only where exactly one fits: two give none, and vakr never guesses. A model found without a vendor brings its own. The answer, the device's `observed_catalog_entry_hid`, is worked out when it is read, from the whole copy: nothing derived is stored, so a new catalog or a new read shows at once.
4. **The difference.** Where vakr recognizes a model and hirdir names another `catalog_entry_hid`, the hardware view lists a `model` difference, with each model's name and PID. Where hirdir's vendor is neither the name nor one of the other names of the vendor that vakr recognizes, it lists a `vendor` difference: this ends E.46 #49. A value missing on either side is no difference, and nor are two spellings of the recognized model's PID, such as hirdir's alias and the device's PID. Where the device names no vendor, the page and the command line show the vendor that vakr recognizes. The device page shows a Model row beside hirdir's; `GET /api/v1/devices/{uuid}/hardware` gives `model` (`catalog_entry_hid`, `vendor`, `pid`, `model_name`, `matched_by`, with a reason for each missing value); `vakr device hardware` prints a Model line.
5. **Nothing new goes to hirdir.** The contract has no `observed_catalog_entry_hid`, and hirdir compares the PID that vakr reports itself (P-336, E.46 #36). The report to hirdir stays as it is.

**Gaps.** A hand-written `/etc/vakr/catalog.toml` for a vakr without hirdir (ADR-038 section 2) is not built. Done in E.49: policy rules and object sets match on the recognized model (#3, #4), the device list and its export carry it (#1, #2), `vakr inventory report --dry-run` names a model difference (#6), and a browser test has a catalog in its seed (#7). `make hirdir-test`'s catalog phase ran with hirdir 0.9.28, 168 checks, on 2026-12-19.

### E.48 Discover now, keywords on a page, and header time limits

The Architect's requests of 2026-12-19, in four parts: header time limits (#1 to #6), the smaller ADR-038 points (#7 to #9), Discover now (#10 to #17) and keywords on a page (#18 to #30). Each new bound is a row of this table.

| Setting or bound | Value | Why or notes |
|---|---|---|
| Header time limit (`HEADER_LIMIT_S`): a whole request to `vakr-api`, head and body (TCP and the local socket); the head of each answer that vakr receives over HTTPS, and of a proxy's answer to CONNECT; `client_header_timeout` in the nginx example | 10 s, a constant | A head is a few hundred bytes, and a request's body at most `api.max_body_bytes` (64 KiB by default). An honest peer sends them in well under a second, also over a slow WAN link |
| Whole body of an answer read into memory (`ANSWER_LIMIT_S`): the update check, and replication between two nodes | 60 s, a constant | As the report's answer (`ANSWER_S`). A replication page is about 1 MB (E.13): 60 s allows a link of about 150 kbit/s. The hirdir pull keeps its 300 s; a download to a file has none (#2) |
| MPOS-T05: west's devices Active after the promote | 2 poll intervals of the harness (60 s quick, 120 s full) | One poll interval and as much again as a margin (#6) |
| Devices in one Discover now request | 1 to 500 entries | Constant (`vakr.operations.limits.MAX_BATCH`, the largest list page, as for every bulk change, E.37); a repeated device is queued once, but each entry counts toward the 500; more is 422 (API, CLI exit 1) |
| Device names in a request's audit event | 10 | Constant (`AUDIT_NAMES`); the count covers the rest |
| Queued without a claim | 1 h after the later of the request and the newest claim of any operation, then `expired` | Replaces E.32's 1 h after the request (#16); checked on every read and every collector pass |
| Keywords in the database | 256 (`MAX_STORED_KEYWORDS`) | As in one configuration (E.15) |
| A word, or the text of a contains keyword | 1 to 64 characters | As an `ifAlias` (RFC 2863) |
| A pattern | 1 to 253 characters | E.15's 256 less `re:` |
| A keyword's tag | 1 to 64 letters, digits, `.`, `_`, `:` or `-` | As a file keyword's |
| Interfaces in one batch of a keyword change | 500 (`BATCH`) | The API's largest page |
| Attempts of a batch that meets a discovery write | 3 | As a discovery write's own (E.26) |
| A description in the try box | 512 characters | The classifier's input bound (`MAX_INPUT_LENGTH`) |
| Metadata migration | 0020 | The keywords' table, Ignored from a keyword, and the mark "not a WAN circuit" (#18, #20, #24) |

**Header time limits** (EGRESS-001, SEC-019, MPOS-T05; the Architect, 2026-12-19). A server, a proxy or a client that sends the head of an HTTP message one byte at a time trips no socket timeout, because each read gets its byte in time. vakr now gives such a head 10 s as a whole, both ways: for every answer it receives over HTTPS, and for every request that `vakr-api` serves. The proxy example sets the same 10 s.

1. **One limit, a constant.** The three limits are one value, `HEADER_LIMIT_S` in `vakr.api.settings`: 10 s, the most the Architect allowed. It is not a config option. No admin has a reason to wait longer for a head, and a shorter limit would only cut off a slow but honest peer. The portable egress package has no default of its own: `EgressSettings.header_timeout` is `None` (no limit) unless its caller sets it, and vakr's `build_egress_settings` sets it, so the hirdir pull, the report to hirdir, the update check and the replication between two nodes all get it.
2. **Outgoing: from the end of the request to the last header.** The clock starts when vakr has sent the request, and stops when the status line and every header are in: for each hop of a redirect, and also for a proxy's answer to CONNECT. When the limit passes, a timer thread shuts the socket down, so the blocked read ends at once. The call fails with a message that names the address, without its query, which may hold a token, and the limit, such as `http: GET https://hirdir.example.net/...: the answer's header took longer than 10 s`, or `proxy: CONNECT hirdir.example.net:443 failed: ...` with the same end. The clock also counts the time a server takes to begin its answer. That is no trouble for the servers vakr calls: hirdir answers 503 when it is busy, and takes a report's file at once and lets vakr look at its work later (E.43). A partner node builds a replication page of at most 1,000 rows from its own database before it answers, which normally takes well under a second, and the 10 s hold for it too, in place of E.13's 20 s for the first byte. When a partner is too slow, the pull fails and tries again at its next pass, and `vakr node promote` says it cannot tell (E.39). The two-position test with 100 devices (`make mpos-test`) is the check. Every message of the egress package names an address the same way: scheme, host, port and path, never a user part or a query (`shown_url`). **The body.** An answer that vakr reads into memory gets 60 s as a whole (`ANSWER_LIMIT_S`), set by `build_egress_settings`: the update check and replication had only the time limit of each read, so a server that sent its body a byte at a time held them for hours. The hirdir pull keeps its 300 s and the report its 60 s. A download to a file (a release package) keeps the limit of each read (replaced by E.50 #9). `vakr doctor --network` and `vakr self-update --check` get the same limit for the CONNECT step and the HTTP status line.
3. **vakr's own server: both listeners.** `vakr-api` closes a connection whose request line, headers and body have not all come within 10 s. Without it, hirdir or another application on the same host, which may reach the loopback port or the socket without the proxy, could hold one of the 100 (32 on the socket) connections for good with a stuck or slow client. uvicorn has no such limit, so vakr's h11 protocol has it: `HeaderLimitProtocol` in `api/peer.py` serves the TCP listener, and `PeerProtocol` of the socket is built on it. This replaces E.30 #11's "stock h11 on TCP". The clock is one event-loop timer per connection, and it runs only while the connection waits for a request: from the connection's start, and again after each answer on a kept-open connection. It stops when the whole request, its body included, is in. Why the body too: vakr's middleware reads every body before it routes or checks a login, so a client that sent its head and held its body back would hold the connection for good. A body is at most `api.max_body_bytes` (64 KiB by default, 512 KiB at most), and nginx hands vakr a whole body at once. An idle kept-open connection still ends at the keep-alive's 5 s (E.30), before this limit.
4. **Closed with no answer, not 408.** The client has not finished its request, so it may not read an answer, and an answer would only help a client that is already broken. nginx does the same at its `client_header_timeout`: it logs 408 and closes. vakr logs the close at debug level only, so a flood of slow clients can't fill the journal.
5. **The proxy example.** The nginx server block in [web access](docs/operations/web-access.md#2-configure-nginx) sets `client_header_timeout 10s;` (nginx's own default is 60 s), with the reason beside it. No other guide has a proxy example.
6. **MPOS-T05 waits for west's next poll** (harness only). The test makes west's `credentials.toml` unreadable while `vakr node promote` refuses, so west's polls fail as collector trouble for about a minute, and the promote restarts west's collector. A device whose last poll was one of those is Active again at its next poll. So the check "west still shows every device Active" waits up to two poll intervals instead of looking once. vakr was not at fault: it never reported the collector's trouble as target-down.

**Gaps (header time limits).** The two extra handshakes of a failed TLS diagnosis (the certificate peek and the strict-profile confirmation, EGRESS-005) went through a proxy's CONNECT without the limit (closed by E.49 #24). The TLS handshake had no limit as a whole (closed by E.49 #23). The body of a download to a file, such as a release package, was bounded only by the timeout of each read (closed by E.50 #9).

**The smaller ADR-038 points** (DISC-002, META-001, ADR-038; the Architect, 2026-12-19). Two points that phase 1a left open (E.46 #60, #64).

7. **A change made while the collector was stopped starts a discovery too.** E.46 #60 held only while the collector ran: the runner keeps in memory each device as it last knew it. Now the primary's collector reads, at its start, the address and the hirdir key of each device's stored reads (E.46 #59). It gives them to the runner before its first plan (`app/collector/discovery_start.py`). The runner compares a device that it does not know yet with them, as it compares a device that it knows. A device whose address or key differs is discovered within `discovery_spread_s` (60 s). It takes the same path as in E.46 #60, within the same `discovery_concurrency` (2). The stored `system` set stands for every set: each discovery that answered writes it (E.46 #2), and all reads of one discovery have the same address and key. The start reads the store once, with one query for each 1,000 devices (E.46's `MAX_DEVICES_PER_READ`). When the store cannot be read, the collector logs the error type, and each device keeps its slot. Why: the reads at the old address or with the old key no longer count for the report (E.46 #39), and hirdir would wait up to a day for the new hardware.
8. **Who is compared at the start.** A device with no stored read keeps its schedule, and that schedule misses no device. A device never discovered is discovered within 60 s (`discovery_due` rule 3). A device with a plan from an earlier run is discovered at its next slot, within its rediscovery interval (24 h, rule 4). Such a device was last discovered before migration 0018 added the store. A device in the Ping state is not discovered. The runner keeps its stored address and key, and compares them when the device returns, as E.46 #60 does at run time. A Disabled or Retired device is not a poll target. The runner forgets it, as it does at run time, and the device keeps its slot when it returns. The peer compares nothing: it reads no sets, and its copy of the store is the primary's (E.46 #27).
9. **The device page reads a device's hardware changes only after a new read.** The Changes list (E.46 #64) read up to 200 changes every 30 s (E.31's detail refresh). The history changes only when a read lands, and each discovery that answered moves the `system` set's `read_at`. So the history's query is keyed on the newest `read_at` of any set in the hardware view, and it has no timer of its own. When the hardware view's 30 s refresh shows a new read, the page reads the history once more. The last list stays on screen while the next one loads, and a failed read tries again every 30 s until it answers (UI-013). A refresh by hand still reads it: a reload of the page, or a return to its window once the answer is 10 s old (`STALE_TIME`).

**Discover now** (DISC-003, DISC-010, API-011): the Architect's request of 2026-12-19, "add a discover-now feature on the device list page (allowing selection of one or more devices to rediscover), add discover-now button or link on the device detail page, and a command line option to discover (rediscover) a device", and his answer "Operators and admins (Recommended)": it reads the device and changes no record, like setting a state; up to 500 devices a request. The guides are [inventory: rediscovering a device now](docs/operations/inventory.md#rediscovering-a-device-now), [API](docs/operations/api.md) and [web UI](docs/operations/web-ui.md).

10. **One service, three ways in.** `OperationService.request_many` (`vakr.operations.batch`) serves the device list's **Discover now**, `POST /api/v1/devices/rediscovery` and `vakr device rediscover`. `request_rediscovery`, for one device, is the same call with one device, so the device page, `POST /api/v1/devices/{device_uuid}/rediscovery` and `vakr inventory rediscover` keep their answers.
11. **One operation per device.** E.32's record holds one device, its progress and its result; one record per device keeps `vakr inventory operations`, the Admin page, the overview feed and the device page's progress as they are, and keeps E.32's one active operation per device. A batch record would need a second table and would hide each device's result.
12. **All or none.** Every device is read first. An unknown device, and one that no collector would discover (Ping, Disabled, Retired, no SNMP credential, `icmp_only`: E.32 #3's reasons), refuses the whole request, and nothing is queued. The answer names each refused device at its first place in the request: 422 `invalid_request` with `body.devices[n]`, as `POST /api/v1/devices/state` does, so the device list shows it the same way. A full queue (E.32's 1,000) refuses the whole request with 409 `refused`. A peer refuses every request with 409 `peer_read_only` (MPOS-003); `vakr device rediscover` refuses on a peer too.
13. **Already waiting is no refusal.** A device that has a rediscovery queued or running is not queued again; the answer lists its operation under `waiting`. The API answers 202 when it queued any device and 200 when every device already waited.
14. **Operators and admins.** `Permission.SET_STATE` (ADR-040) admits both routes, with the CSRF token over the cookie. Viewers and kiosk tokens get 403. The device page shows **Discover now** to operators and admins; the device list offers it among the actions for the selected devices.
15. **One audit event per request** (SEC-018): `device.rediscover` with the requester. For one device it names the device and its operation, as before (E.32 #6); for many it names up to 10 devices and gives the counts queued and already waiting, with no object.
16. **The queue keeps `discovery_concurrency`, and a long batch does not expire.** The collector still claims only into a free discovery slot (E.27, two at once), oldest first. With 500 devices the last waits for 499 walks, which can take longer than E.32's hour. So a queued operation now expires only when the queue stands still: an hour after the later of its request and the newest claim of any operation (`last_claimed`, the newest `started_at`, a bounded scan of E.32's at most 11,000 rows). A stopped collector still shows as before. Each request, like each read, gives stale operations up first (`expire_stale`), so the rule lives in one place. Replaces E.32's row "Queued without a claim".
17. **The command line.** `vakr device rediscover DEVICE...` takes 1 to 500 names or UUIDs, `--wait`, `--timeout` and `--json` (`{"operations": [...]}`). Each refused device is printed with its reason. Exit codes are `vakr inventory rediscover`'s: 0 queued (with `--wait`, all succeeded); 1 refused or any failed; 2 usage; 3 no collector reporting, the timeout passed or any expired; 4 the database is unavailable. `vakr inventory rediscover DEVICE` stays, with its one-operation JSON. (Extended by E.49 #21 and #22: `--cancel`, and exit 3 also for a cancelled operation.)

**Gaps (Discover now).** Cancelling a queued operation was not offered (E.32 #8; closed by E.49 #20 to #22). The request reads each device and its active operation by key, in one unit of work, at most 500 of each.

**Keywords on a page** (META-012, META-013, MPOS-003, SEC-018, POLICY-005; the Architect, 2026-12-19). He asked for "a keyword mapping area where an admin can set which interface description strings and patterns trigger an interface to be grouped on the WAN page or other group assignment". His answers: keywords live in the database and are edited on a page; a keyword sets the tier, a tag and the WAN page; "Also allow Tier for Ignored such as any interface description that includes text 'shutdown', and allow simple text-only patterns to either be case-sensitive or case-insensitive with a toggle".

18. **Keywords in the database** (answer 1). Admins add, change and remove keywords on the **Keywords** page (`/admin/keywords`), by `GET`, `POST` `/api/v1/keywords`, `PATCH` and `DELETE` `/api/v1/keywords/{id}`, and by `vakr keyword list|add|set|remove|try`. Migration 0020's `description_keyword` holds the text, the match kind, Match case, the tier, the tag, the WAN page flag, sticky, `created_at`, `updated_at` and `version`. A keyword sets at least one of the tier, the tag and the WAN page. Two keywords never share a match kind and a text. A removal deletes the row: a keyword is configuration, not inventory, and the audit event keeps its text. The peer copies the whole table (MPOS-003). The configuration files' keywords and the packaged ones keep working; the page shows them read-only, each with its source.
19. **Three kinds of match, one matcher** (answer 2). A *word* is one whole token of letters and digits, as in E.15. *Contains* finds its text anywhere in the description, such as `shutdown`. A *pattern* is E.15's `re:`: it must match one whole token, under POLICY-005's checks. **Match case**, for word and contains, is off at first. The files keep their syntax and their meaning: a bare word is a word without case, `exact:` a word with Match case, `re:` a pattern. Contains is offered on the page, by the API and by the command line. Every source builds the same matcher (`policy/keyword_match.py`).
20. **A keyword may give Ignored** (replaces E.45 #17; the Architect, 2026-12-19). `keyword_interest` takes `ignored` (migration 0020, with 0017's column swap), and so does `FromDescription`. The poll plan leaves the interface out in one place (`build_plan`), as for a mark. A mark still wins over a keyword. A policy rule still never gives Ignored, and a file keyword's `interest` still takes `primary` or `secondary` only.
21. **A keyword's Ignored wins over a keyword's WAN page, never over a circuit** (the Architect, 2026-12-19: "shutdown wins"). Where an interface carries a circuit (E.45 #19: hirdir's circuit, or a mark "WAN circuit" or a circuit field), a keyword's Ignored doesn't count, and the interface is Other unless a mark says more. The stored `keyword_interest` stays `ignored`, so the tier follows at once when the circuit goes. A keyword's WAN page flag is no such shield: an interface described "WAN-ISP ... shutdown" is Ignored, and it leaves the WAN page (#23), since an Ignored interface has no counters to show there. Only a mark or a circuit keeps it.
22. **Several matches.** Ignored, the strictest tier, wins. Else E.15's rule holds: the later keyword in the list wins, and the list is the packaged keywords, then the files', then the database's, so a keyword of the page wins a tie. Tags, sticky and the WAN page come from every keyword that matches, as before.
23. **The WAN page takes keywords** (closes E.42's gap). An interface is on the WAN page when it is marked a WAN circuit, or when a keyword with the WAN page flag matches, no mark says "not a WAN circuit", and the interface is not Ignored (#21; `Interface.on_wan_page`). The WAN label, the order of every list (E.42 #4) and the overview's WAN count follow the same rule. The packaged ISP and WAN keywords have the flag, so an interface described with ISP or WAN joins the WAN page right after the update: discovery has stored the flag since schema 12 (E.42 #9). The release notes say so.
24. **A mark "not a WAN circuit"** (`not_wan_circuit`) takes an interface off the WAN page, whatever a keyword says. Admins set and clear it as every annotation field: the annotation `PATCH`, `vakr interface annotate --not-wan-circuit`, the interface page's form, and `not_wan_circuit = true` in `[[interface_annotations]]` and in a CSV. It is audited as `interface.annotate`, and the peer copies it with the interface. A WAN circuit can't be marked not one, so a circuit that hirdir lands clears the mark, as it clears an Ignore (E.45 #19). It is a column of migration 0020.
25. **A change counts at once** (proposal 5). Saving, changing or removing a keyword works out each interface's description tags, tier and flags again, from the `ifAlias` that the last discovery stored, with no SNMP request (`keywords/apply.py`). It runs in the API request's worker thread, or in the command's process, after the keyword's own unit of work commits. It reads the interfaces that are not retired in pages of 500, one unit of work each, and writes only those that change, as discovery does (`update_observed`). Why there: the admin sees the count in the answer, the primary's API already writes metadata, and the work is small (about 1,600 interfaces, 4 batches, in MVP scope). The collector follows at its next re-plan: the writes move the metadata change counter, which each scheduler cycle reads, so a newly Ignored interface leaves the next plan. Discovery reads the database's keywords at each discovery, so it keeps the result. Each batch reads the keywords afresh, so a keyword saved while another change applies is not undone.
26. **Ignore and unignore are audited.** A move into or out of Ignored by a keyword writes `interface.ignore` or `interface.unignore` (E.45 #23): by the admin for a keyword change, by `system` for a discovery that read a changed description. The event follows the tier that counts, not the mark: a mark, a circuit, a file apply or hirdir's apply that ends a keyword's Ignored writes `interface.unignore` too, and one that moves an interface into Ignored, such as a file apply that takes a WAN mark away under a keyword's Ignored, writes `interface.ignore`. One rule decides for every writer (`inventory/tier_events.py`: `tier_action`, `note_tier_move`). So the gaps report counts no gap while a keyword ignored an interface (E.45 #25).
27. **Counts and the try box.** Each keyword's row says how many interfaces that are not retired it matches now, read in pages of 500 each time the list is asked for. The answer to a change gives `changed`, the interfaces it moved, and leaves the keyword's `matches` null: the list reads the counts. The try box reads no database and no configuration, so `vakr keyword try` works before `vakr db migrate`. The try box (`POST /api/v1/keywords/try`, `vakr keyword try`) runs the one matcher on one description and stores and audits nothing; a try needs no tier.
28. **Admins only.** Reading the list needs an admin too: keywords are configuration. Changes need the CSRF token, carry the `version` (409 on a stale one, DB-003), and are audited as `keyword.create`, `keyword.update` and `keyword.delete` with the match kind, the text and what it gives.
29. **A keyword is untrusted text.** It holds no control character and no character that can't be seen (E.41 #19); a word is letters and digits only; a pattern passes `regex_safety`; a tag has the tag shape. The page shows it as text, the command line quotes it (`repr`, 64 characters), and an audit summary keeps 64 characters. A stored keyword that a later release refuses is left out of matching; discovery goes on.
30. **The pages say why.** The annotation answer's `keyword` names the keyword that gives the tier when no mark does, so the interface's page reads "Ignored (by keyword shutdown)". A device page's Ignored list names it on each row (`ref.keyword` of `GET /api/v1/devices/{uuid}/interfaces?interest=ignored`), from one read of the device's interfaces and one of the keywords, never one a row. No keyword is named where a mark or a circuit decides the tier.

**Gaps (keywords).** `vakr policy explain` reads the files' keywords only (closed by E.50 #14). `vakr-api` reads the files' keywords when it starts, as it reads the checks of an edit: after a change to them, restart it, or the next keyword change applies the old ones until the next discovery (closed by E.50 #15). A batch that meets a discovery write 3 times stops the change after the keyword is saved; saving again finishes it, and the next discovery does too.

### E.49 The recognized model, the display order by number, and smaller fixes

This round was planned on 2026-12-20, with the Architect's answers: the recognized model (#1 to #8), the display order by number (#9 to #19), smaller fixes (#20 to #28), names and gates (#29 to #38), and DISC-011 withdrawn (#39). Each new bound is a row of this table.

| Setting or bound | Value | Why or notes |
|---|---|---|
| Devices whose model the list's model filter works out | Those that pass the other filters: at most E.29's 5,000, one query for each 1,000 (`MAX_DEVICES_PER_READ`) | The filter is a derived value, so it is worked out when it is asked for (#2) |
| How often a process reads and indexes the catalog (`CATALOG_RECHECK_S`, `CatalogWatch`): the collector's plans, the device list, its filter, the dashboards and the metrics | 300 s at most, a constant; an export, the hardware view and a dry-run report read it once each | The pull runs hourly; a new catalog reaches the plans and the list within 5 minutes, with one re-plan. A page of 500 rows looks each device up in dictionaries, never in all 20,000 models (#1, #4, #8) |
| Models in one bundle (`MAX_CATALOG_ENTRIES`) | 20,000; with more, the catalog is left out and the last copy kept | Replaces E.47's refusal of the bundle (#5) |
| Vendors in one bundle (`MAX_CATALOG_VENDORS`) | 2,000; with more, the catalog is left out and the last copy kept | Replaces E.47's refusal of the bundle (#5) |
| An interface's number (`display_rank`) | 0 to 1,000,000, or none | `MIN_DISPLAY_RANK` and `MAX_DISPLAY_RANK` in `domain/interest.py`, the one place; the file's range since E.29 (#13) |
| Interfaces in one order change | 1 to 1,000, all of one device | As a tier change (`MAX_TIER_INTERFACES`, E.45 #20). The body is a map from UUID to number, so 1,000 fit in `api.max_body_bytes` (64 KiB by default, E.30) |
| A pinned interface's place in the dashboard editor | 1 to the widget's count (at most 50, E.31) | A place past either end means that end (#17) |
| Operations in one cancel | 1 (the API and the page); 1 to 500 devices on the command line, each its own write and audit event | The page cancels the one operation it shows; the command line takes `vakr device rediscover`'s 1 to 500 names (`MAX_BATCH`) (#21) |
| Whole TLS handshake of vakr's outgoing HTTPS, and of the diagnosis's two extra handshakes and their CONNECT | 10 s (`HEADER_LIMIT_S`), a constant | The same value as E.48 #1's header limit: an honest peer ends a handshake in well under a second (#23) |
| Metadata migration | 0021 | The operation state `cancelled` (#20) |

**The recognized model** (#1 to #8; META-001, META-010, META-016, META-017, POLICY-003, POLICY-005, POLICY-006, SCHED-010, UI-009, DISC-008): E.47's gaps, and "Skip the catalog only" (the Architect, 2026-12-20).

1. **The device list and its export carry the recognized model** (closes E.47's gap). Each row of `GET /api/v1/devices` gives `observed_catalog_entry_hid` and `observed_model`: the model's name and PID, such as `Catalyst 9300 (C9300-48P)`, worked out by E.47 #3's one rule (`recognized`, `seen_model`) when the page is read. The page's stored sets come in one query. The query service keeps one copy of the catalog, indexed once (`CatalogWatch`, #4), and reads it again at most every 300 s, so the list, its filter, the dashboards and the metrics don't read the catalog at each request: a new catalog shows on the list within 5 minutes. The export and the hardware view read it at each request. A device with no recognized model shows "—" with the reason, such as "not read yet": never a guess, and never hirdir's declared model (E.46 #14). The list's **Model** column is one of the hardware columns, after Serial, so it is off at first, as E.46 #67's are. The device CSV export adds two information columns, `observed_catalog_entry_hid` and `observed_model`, empty where none is recognized; an import reads neither. A model's name is hirdir's text: the page escapes it, and the export guards a cell that starts with `=`, `+`, `-` or `@` as it guards every cell (E.38).
2. **A filter by the recognized model.** `GET /api/v1/devices?model=<catalog entry hid>` keeps the devices whose recognized model is that entry, beside every other filter. The name in a row's Model column links to the list of that model, with the hardware columns on, and the list names the filter at the top ("Browsing by model ..."). The filter reads the hardware of the devices that pass the other filters, one query for each 1,000, and the catalog once. Why a link and no list of choices: a list of the models in use would read every device's hardware at each refresh of the page, every 30 s.
3. **Policy rules and object sets match on the recognized model** (E.46 #14: "Phase 1b adds the model that vakr recognizes from the catalog"; extends E.46 #13 to eleven facts). The device fact `observed_catalog_entry_hid` (`HardwareFacts`, `MatchField`, one of `DEVICE_FIELDS`) is the catalog entry that E.47 #3's rule finds from what the device reports. It is filled only from that, never from hirdir's `catalog_entry_hid`: each fact keeps one meaning. A device with no recognized model, or no catalog, matches no pattern on it. A facts file for `vakr policy explain` takes it in the `device` table, and the explanation shows it as every fact. The facts read all three hardware sets (`HARDWARE_SETS`), as the hardware view does, so a stack's PID is its active member's (E.46 #12) in both.
4. **How a change reaches the plan.** A new read of a device reaches its plan at once: discovery writes the read, then builds the plan (E.46 #28). A new catalog reaches every plan within 300 s: the collector's inventory service reads the catalog again at most that often (`CatalogWatch`), and only when it changed does it index it and move its change counter once, as a reload of the policies does. The collector then loads its plans again once: a re-plan reads the database, keeps each device's slot, sends no SNMP request and starts no discovery. Every plan of that re-plan uses the one index. The peer copies the catalog, and its collector does the same. A plan built before the first check of the change counter, as in `vakr collector once`, reads the catalog too. When the catalog can't be read, the last copy stays in use, one warning is logged (`inventory.catalog_unread`, with the error's type), and planning goes on. With no copy read yet, the process tries again each time it needs the catalog: a plan carries no recognized model, the list's Model cell shows "—" with the reason "catalog not read", and the list's model filter answers 503, as other storage trouble does, never an empty list. Why not the device's version, as for hirdir's declared fields (E.46 #33): that would write every device whose model changed, and a first catalog would write every device and copy each one to the peer.
5. **"Skip the catalog only"** (the Architect, 2026-12-20, on E.47's limits; replaces E.47's refusal in its table and in #2). A bundle whose catalog holds more than 20,000 models or 2,000 vendors keeps its devices: the pull takes them as usual and keeps vakr's last copy of the catalog. The pull's output says "Catalog over 20,000 models: kept the last copy." (or "Catalog over 2,000 vendors: kept the last copy."), and one log event, `inventory.source.catalog_skipped`, gives each list's count and no text from the bundle. The keys of a list over its limit are not gathered, and nothing else names them. The limits stay, and so does the bundle's 32 MiB (E.43), so memory stays bounded. Every other list over its limit still refuses the bundle.
6. **`vakr inventory report --dry-run` names a model difference** (closes E.47's gap). After the rows, it prints each difference of model or vendor between hirdir's record and the model that vakr recognizes, such as `core1: model differs: hirdir Catalyst 9300, vakr Catalyst 9300 (C9300-48P)`: the same differences that the hardware view lists, from the same function (`model_differences`). `--json` gives them as `differences`. Only `--dry-run` reads the catalog for them: the report that is sent does not. The report to hirdir stays as it is (E.47 #5).
7. **A browser test with a catalog in its seed** (closes E.47's gap). The `hirdir` scenario keeps the contract's example catalog, and hirdir names the C9300-24P's entry for the stack that reports a C9300-48P. `web/e2e/hardware.spec.ts` checks the device page's Model row and its difference, the list's Model column, and the filter from its link.
8. **One index, one rule.** `ModelIndex` indexes a catalog once by PID, by each other spelling of a PID and by `sysObjectID`, so each step of E.47 #3 is a dictionary lookup, with the same answer: a step takes a model only where exactly one fits. The device list, the export, the dry-run report, the policy facts and the hardware view all go through `recognized`.

**The display order by number** (#9 to #19; LIFE-007, LIFE-T03, META-007, SEC-006, SEC-018, MPOS-003, UI-004, UI-017; the Architect's answers 5 to 7 of 2026-12-20). Operators and admins set a number on interfaces while they look at the device: on the device page, by the API and by the command line. `inventory.toml` and the CSV keep setting the same field, `display_rank`. His answers: "Inside its tier (Recommended)", "Operators and admins", and "Follow the device order (Recommended)".

9. **One order, one function.** `order_key` in `query/interface_order.py` sorts every list of interfaces: the device page's Primary, Other and Ignored tables and its graph cards (`GET /api/v1/devices/{uuid}/interfaces`), the interface list's `priority` order (`GET /api/v1/interfaces`), the High-priority page, the overview and the kiosk (`CatalogQueries.high_priority`), the dashboards' interface selections, and the TUI's device screen (`QueryService.device_detail`). Today's rule stays (E.42 #4): by rank, then inside a rank sticky, then WAN circuits, then the number (none last), then the name in natural order, then the UUID. So sticky and WAN interfaces lead their tier, ordered among themselves by number; a sticky WAN circuit comes before a sticky interface that is not one, whatever their numbers. In a list of many devices, the device's name comes after the number and before the interface's name, as before (the Architect's answer 5: "today's sort rule stays"). `policy/ordering.py` held a second copy of the rule, for policy facts. No page used it, and it broke ties on `ifIndex`, against invariant 6. It is deleted, and its test moved to `order_key`. Some lists keep their own order by design: the WAN page (name order, so carrier and site groups stay stable), search hits, rankings, and a list a person sorts by name, traffic or utilization.
10. **The number counts inside the tier only.** It never moves an interface to another tier, and the tier comes from the mark, the keyword or neither, as before (E.42 #2).
11. **`Permission.SET_ORDER`, held by operators and admins** (replaces in part E.45 #6; E.56 #15 adds the comment and the tags). Operators get this one annotation field, not the others: `PATCH /api/v1/interfaces/{uuid}/annotation`, the tags and the tiers stay admin. Viewers and kiosk tokens never hold it. On the local socket, `vakr` maps to operator, as for the state. The route declares `Orderer`, and the web UI asks `canSetOrder()`.
12. **Many numbers in one request:** `POST /api/v1/devices/{device_uuid}/interfaces/order` with `{"interfaces": {"<uuid>": 10, "<uuid>": null}}`. A number sets it; `null` clears it. 1 to 1,000 interfaces of the device, all or nothing, in one unit of work with one read of the device's interfaces (`set_order`, through `change_many`, which the tier change uses too). An interface of another device is 404. An interface that `inventory.toml` governs refuses the whole change with 409 `managed_by_file` by `interfaces[n]`, counting from 0 in the request's order (META-008): the file and the CSV keep setting `display_rank`. A peer refuses with 409 `peer_read_only` (MPOS-003), and copies the change as it copies every annotation. CSRF over the cookie, as for every write. The answer is `changed` and `unchanged`, as for tags and tiers. The body is a map, so it names each interface once: JSON keeps the last value of a repeated key (replaced by E.50 #8: such a request is refused).
13. **One range on every way in: 0 to 1,000,000.** Before, the record took any number from 0 up, and the file and the CSV 0 to 1,000,000. Now the record (`require_rank`), the file, the CSV, the API's body, the command line and the page take 0 to 1,000,000, from the two constants. A policy fixture keeps its range: it is no way to store the number, and a fixture that loads today still loads. The fixture's number is only checked: with `policy/ordering.py` gone (#9), no policy fact holds it. Every `inventory.toml` and CSV that loads today still loads, and every stored number is in range, because the file's range was the only way in. The wider range is out: a peer one release behind refuses a number below 0 in a copied row, and that would stop replication between the two updates.
14. **The device page.** Each table, Primary, Other and Ignored, has an **Order** column for operators and admins: a box for each interface, labelled for a screen reader ("Order of core1 Gi0/0/1", WEB-T08). **Save order** sends every number that changed, from any table and any page of Other, in one request. A box that is not a whole number from 0 to 1,000,000 is named, and nothing is sent; an empty box clears the number. A refusal names each interface. The count of changed boxes is read out.
15. **A viewer sees no Order column.** The order itself shows the numbers' effect, and a column of empty boxes or bare numbers would crowd a table that most viewers read on a small screen. The number is in each row of the API's lists (`display_rank`) for anyone who needs it.
16. **The command line:** `vakr interface order DEVICE IFNAME=N...`; `IFNAME=` clears the number. The route's rules hold: one device, all or nothing, the same range, audited as `cli:<login>`, refused on a peer and for an interface that `inventory.toml` governs. A malformed argument is a usage error (exit 2).
17. **Dashboards.** An interface selection sorts as the pages do (#9). The pinned-interfaces widget keeps its own list order, with no stored number and no schema change: the list's order is the order. In the dashboard editor, each pinned interface has a **Place** box beside its arrows. A number moves the interface to that place when the admin presses Enter or leaves the box, and the others move down or up. Saving the dashboard stores the list in the order shown. Only admins edit dashboards, as before.
18. **One audit event for each interface that changes,** `interface.annotate`, such as "edge1 Gi0/0/2: display_rank: none -> 10" (SEC-018, E.45 #23).
19. **No migration.** `display_rank` exists (migration 0001) and has no CHECK, and the permission is in code, as E.45 #6's are.

**Smaller fixes** (#20 to #28; DISC-003, API-011, SEC-018, EGRESS-001, CONF-009, OPS-001, ICMP-012; the Architect's answer of 2026-12-20, "Operators and admins (Recommended)": the same roles that may ask for a rediscovery may cancel one; a cancel is audited, and a running discovery is never stopped).

20. **A queued rediscovery can be cancelled** (replaces E.32 #8's "Cancelling a queued operation is not offered"). The operation's new state `cancelled` is final, as `expired` is: `queued` → `cancelled`, with `finished_at` and `error` "by" the canceller, and no claim. Metadata migration 0021 makes the operation table again with the wider CHECK and the trigger that keeps a finished row final, and keeps every row as it was; a second run does nothing. Operations stay an operational log: a cancel never moves the change counter (E.32 #7).
21. **Three ways in, one at a time.** The device page shows **Cancel** beside a queued operation. `POST /api/v1/operations/{operation_uuid}/cancel` answers 200 with the cancelled operation, 409 `refused` naming the state, or 404. `vakr device rediscover --cancel DEVICE...` cancels each named device's queued rediscovery; an unknown name stops it before anything is cancelled, and a device with none queued or one running is named (exit 1). No bulk cancel is offered on the device list: the Architect asked for none, and the queue drains in the collector's two slots, or expires (E.48 #16). So the service cancels one operation per call (`OperationService.cancel`, `operations/cancel.py`), and the command line loops over at most 500 names.
22. **One conditional write; a running discovery is never stopped.** A cancel writes the queued row with a compare-and-set on `version`, the same write with which a collector claims it (E.32 #2). Of a claim and a cancel at the same moment, exactly one commits; the loser reads the row again and is refused with its state: "the rediscovery is running: only a queued one can be cancelled, and a running discovery is never stopped". `Permission.SET_STATE` admits operators and admins, as for asking (E.48 #14), with the CSRF token over the cookie. A peer refuses it with 409 `peer_read_only`, and the command line on a peer refuses too (MPOS-003). Each cancel appends `device.rediscover.cancel` on the device, with the canceller and the operation (SEC-018). The Admin page's list, the overview feed, `vakr inventory operations` and `--wait` show the new state; `--wait` counts a cancelled operation as it counts an expired one (exit 3).
23. **The TLS handshake has a limit as a whole** (closes the second gap of E.48's header time limits). vakr's outgoing HTTPS fails when its handshake has not ended 10 s after it began: "tls: handshake with hirdir.example.net:443 failed: the TLS handshake took longer than 10 s". The handshake runs on the wrapped socket (`do_handshake_on_connect=False`), so the timer of E.48 #2 can shut it down. That timer is now one function for every step that waits on the peer, `within` in `lifecycle/egress/header_limit.py` (it was `header_within`), with the step's name in its message. The handshake takes E.48 #1's field, `EgressSettings.header_timeout`, which now bounds each step that waits on the peer: one field, so no caller can bound the header and forget the handshake. The portable package has no default: the field is `None` unless its caller sets it, and `build_egress_settings` sets it to `HEADER_LIMIT_S`, so the hirdir pull, the report, the update check, replication and `vakr doctor --network` get it.
24. **The diagnosis's two extra handshakes take the limit too** (closes the first gap of E.48's header time limits). The certificate peek and the strict-profile confirmation (EGRESS-005) pass the same limit to their CONNECT and to their handshake. The peek now uses the shared `tls_wrap` with its non-verifying context, which stays inside `peek_presented_certificate` (EGRESS-004). The body of a download to a file keeps the time limit of each read: it stays out of scope (replaced by E.50 #9).
25. **`vakr config validate` checks that the API can serve** (replaces E.14 decision 8's note on "the API's address, port, and socket folder", and closes the follow-up that the health line was OK although the API could not bind). It checks a `vakr-api` that systemd says runs or is enabled:
   - The address is one of this host's: a bind to port 0 succeeds.
   - The port is free, or the running `vakr-api` holds it. The test bind is closed before any listen.
   - A port below `net.ipv4.ip_unprivileged_port_start` (1024 by default) needs `CAP_NET_BIND_SERVICE` in the unit's `AmbientCapabilities`. The packaged unit gives no capability.
   - The socket folder exists, and the `vakr` account may make a socket in it. The folder's owner and mode decide, whoever runs the check; access control lists are not read. The run folder may be missing: systemd-tmpfiles makes it at boot (`vakr`, 0751).
   - A file at the socket's path is a socket, and nothing answers on it while `vakr-api` is down.

   A problem exits with 78, "the API could not serve". A node may run without the API, so one that is neither running nor enabled is not checked: it gets the old notes, as when systemd gives no answer. Run by root, `vakr config validate` runs as the `vakr` user, so the binds are judged with the service's own rights; without root it works for the account that runs it. No socket and no file is left behind.
26. **How `vakr-api` is told from another program: the socket's owner.** The kernel's TCP table (`/proc/net/tcp` and `tcp6`, readable by every account) gives the owner of each listening socket. A port in the way of the configured address (the same address, or a wildcard on either side) is fine only when every such socket belongs to the `vakr` user and systemd says that `vakr-api` runs. vakr's only TCP listener is `vakr-api`, so this is enough, and it needs no process list, which another account can't read. The unit's state alone is not: a running `vakr-api` on its old port says nothing of a new port that another program holds. The table is read once, a line at a time.
27. **The health check gives the same answer** (E.14 decision 10). `next_start` is the check of `vakr config validate`, so it warns with "the API could not serve: N problems", and gives no text from a file.
28. **The install guide names `net.ipv4.ping_group_range` for an unprivileged LXC container** (ICMP-012). A container in a user namespace keeps the kernel default, `1 0`, which admits no group. The guide gives `vakr doctor`'s line, the fix inside the container, and the setting in the container's configuration on the host.

**Gaps (smaller fixes).** The device list offers no bulk cancel (#21). The check of the socket folder did not read the unit's `ReadWritePaths`: a socket folder outside `/run/vakr` that the account may write passed, while `ProtectSystem=strict` keeps the service from writing it without a drop-in (closed by E.50 #6). The body of a download to a file kept the limit of each read (closed by E.50 #9).

**Names and gates** (#29 to #38; the Architect, 2026-12-20: "Refuse and normalize (Recommended)" and "Both (Recommended)"). They add no new bound.

29. **No look-alike space in a typed name** (the Architect, 2026-12-20). Where E.41 #19 applies, a name may not hold a space other than U+0020 either: the 16 other characters of Unicode category Zs (U+00A0, U+1680, U+2000 to U+200A, U+202F, U+205F and U+3000). Each looks like a plain space, so `edge 1` with U+00A0 and with U+0020 would be two names that look the same. Zl and Zp, the tab and the other controls are refused already (E.41 #19). The refusal names the field and the character by its code and its Unicode name, never the text: "name must not contain U+00A0 (no-break space): use a plain space". It judges the characters as typed, before NFC, so it names what the person typed: NFC turns U+2000 and U+2001 into U+2002 and U+2003. One function, `typed_name` in `vakr.domain.hidden`, holds E.41 #19's rule, this one and NFC (#30); `require_typed_name` raises its refusal for the callers that raise.
30. **vakr keeps a typed name in NFC form** (the Architect, 2026-12-20). Where vakr judges a typed name, it first puts it in Unicode's NFC form, before the length check and before the check for a name already taken. So `Zürich` typed with one letter ü, or with u and a combining mark, is one name, and the bound counts the name as stored. It covers E.41 #19's fields, by every way in. The API's own bound on a field still counts the text as sent, so a name typed in NFD near its bound may be refused there first (replaced by E.50 #7).
31. **A reference in a file or an edit is read in NFC too, but not judged** (2026-12-20). A device's site, a site's region, a region's parent, and an annotation's device and interface are read in NFC form, so a file written wholly in NFD still names its own records, which are now kept in NFC. As in E.41 #19, a reference is not judged for hidden characters or look-alike spaces: it can only name a record that exists. A credential name and an `ifName` are ASCII (the credential rule, and SNMP's `DisplayString`), so NFC changes neither. Names are compared in NFC on both sides (`same_form` in `vakr.domain.hidden`): a device's, a site's and a region's name (`fold_case`), as a file or an edit gives it and as it is stored. So a record stored before E.49 in another form, or from hirdir, is the one that a file names, and a reference finds it.
32. **A stored name stays as stored** (the Architect, 2026-12-20: "names already stored still load"). Records neither judge nor normalize a name, so a name stored before E.49, or brought by the pull, loads, shows and is polled as before. No migration rewrites one. An edit that keeps a stored name passes it on as stored (`parse_fields.Stored`), so it is neither judged nor changed; only a name that the edit gives is. A dashboard's edit judges only a name or a title that the stored dashboard doesn't have, as in E.41 #19. `vakr inventory apply` renames a file-managed record once where the file holds its name in another form: the plan shows the change. The Architect sees no concern in names left in another form (2026-12-20): vakr is new, and no installation holds such names from before E.49.
33. **A lookup by name compares the text as given** (2026-12-20). `vakr device show NAME`, search and the filters don't normalize. A lookup only reads, so it can't make a second name. The text as given finds every stored name in the form it has, also a name stored before E.49, a name from hirdir, and a name copied from vakr's own output. Terminals and browsers send NFC, the form of every name typed from now on.
34. **Names from the hirdir pull are taken as hirdir sends them** (2026-12-20). They are not typed in vakr, so vakr neither judges nor normalizes them. A bundle is taken whole or not at all (E.41 #19), so one such name would stop every pull, and hirdir keeps the same rule for the names that people type there.
35. **The other names that people type keep their rules** (2026-12-20). A username, a credential name, a kiosk token's label, a tag, a group, an object set's name, a policy rule's name and a node's position name allow ASCII letters, digits and a few signs only. Each rule refuses every look-alike space and every hidden character already, and NFC changes no ASCII text. A session has no label of its own: the kiosk token's label is the only one, and a session's source is the client's address, which vakr sets. A keyword's text is no name: it is matched against the descriptions that devices report, so its matching stays as E.48 says, with E.41 #19's check for hidden characters and nothing more. A keyword's tag keeps the tag rule.
36. **An inventory file with a look-alike space is refused like any other mistake** (2026-12-20), as E.41 #19 says for a hidden character: `vakr config validate` exits 78, so a self-update waits for a person and collection goes on, and the collector and `vakr-api` refuse to start on such a file, with the same message. A file in NFD is no mistake: vakr reads it in NFC.
37. **`make check` runs `make web-audit`** (the Architect, 2026-12-20; QG-008). It runs `npm audit` once, on every npm package, and high or critical fails, as on its own. The runtime packages are among them, so the second scan of those alone, which `make web-audit` ran before, could never fail after the first passed: it is gone, and so is its extra call over the network. It needs the network, as `make audit` does. It shares the `npm ci` stamp with `web-check`; one make run builds the stamp once for both, so the two never run `npm ci` at the same time.
38. **`make check` runs shellcheck on every tracked shell script** (the Architect, 2026-12-20; QG-015). The scripts are each tracked `*.sh` file and each tracked file whose first line runs `sh`, `bash` or `dash`, such as the package's `postinst`: 24 files. Every note fails, style and info notes too (`--severity=style`, shellcheck's lowest level). The scripts had 21 notes, none at warning level or above, so the strictest level cost little. One note was fixed (SC2001: a bash substitution in place of `sed`). Twenty were justified on the line above, each with its reason (SC2016: text that another program expands, such as a `bash -c` script, Perl for needrestart, and dpkg-query's `${Version}`). Without shellcheck the gate fails and says to install it. CI's gates job uses the runner's apt package and installs it where an image lacks one. The runner's version (0.9.0 on Ubuntu 24.04) is older than a developer's (0.11.0 on Ubuntu 26.04), so a note that only one version finds fails only there.

**Withdrawn** (#39; DISC-011, META-012).

39. **No hourly re-read of descriptions** (the Architect, 2026-12-20: it "is not needed when the operator or admin can perform an on-demand rediscovery for a host if waiting until the daily discovery is too far away"). DISC-011 is withdrawn. Discovery reads each known interface's `ifAlias`, `ifName` and `ifDescr` once a day, and an operator or an admin reads them at once with Discover now (E.48 #10 to #17). So no `discovery.alias_refresh_interval` option is added.

### E.50 The traceability record, smaller fixes, and test races

This round was planned on 2026-12-20, with the Architect's answers: smaller fixes (#1 to #9); sites, exports, keywords, status lines and contract 1.4.0 (#10 to #17); the flaky tests (#18 and #19); and the traceability record (#20 and #21). His decisions on the rows that are not built (#22 to #30) came the same day. Each new bound is a row of this table.

| Setting or bound | Value | Why or notes |
|---|---|---|
| Whole body of a download to a file over HTTPS, such as a release package (`DOWNLOAD_LIMIT_S`, `EgressSettings.download_timeout`) | 1,800 s, a constant | It ends well inside `vakr-update.service`'s `TimeoutStartSec` of 1 h, which also covers the install and the services' settle time. The largest package (`MAX_PACKAGE_BYTES`, 512 MiB) needs 0.3 MB/s; a real one is far smaller (#9) |
| Age of a spool's `status.json` that names refused writes in the views (`SpoolSettings.status_stale_s`) | max(3 ingest intervals, 60 s): 60 s at the default 10 s interval | E.24's rule for the `spool` check of `vakr check health`, now one rule for both. The collector writes the file at each cycle's end and before each backoff, so a longer ingest interval keeps an older file current (#2, #3) |
| Writes of `status.json` in a cycle whose writes fail | One before each backoff: at most `WRITE_ATTEMPTS` - 1 (4) more than the cycle's own write at its end | Small files, written in a worker thread (#3) |
| Records that a refused export names (`MAX_NAMED` in `inventory/export_check.py`) | 5, then a count of the rest | As E.41's paths that one refused reference lists (#13) |
| How often `vakr-api` looks at the configuration files for a change to the keywords (`RECHECK_S` in `keywords/files.py`) | 5 s at most, a constant; the files are read again only when one changed | The pace of the metadata change counter (E.27), so a keyword in a file counts about as soon as one on the page (#15) |
| Sites that `vakr site list` reads | Every site, at most E.26's 10,000, in one bounded read | As `GET /api/v1/sites` reads them (#10) |

**Smaller fixes** (#1 to #9; PKG-003, OBS-003, OBS-007, OPS-001, CONF-009, META-006, LIFE-007, EGRESS-001): each item was checked against the code first.

1. **An upgrade restarts only the services that ran** (PKG-003; closes the follow-up of 2026-12-12). The package's `postinst` ran `systemctl try-restart vakr.target` with both services. A restart of an active target starts each service that it wants, so a service that a person had stopped, and left enabled, started again. Now `postinst` asks systemd for each service's state before it clears the start counters (clearing ends the state `failed`). It restarts by name each service that is `active`, `activating` or `reloading`. It also starts a service that is `failed` and enabled while `vakr.target` is active: systemd gave up on it, and nobody stopped it (SVC-009, E.14 decision 7). It never restarts the target itself. Self-update's own restart after a rollback keeps its behaviour (E.36): it still runs `systemctl try-restart vakr.target` with both services, because it must start a service that had failed. `packaging/container/systemd-test.sh` checks both sides: a service stopped by hand stays stopped across the upgrade, and the one that ran is a new run.
2. **Refused writes are named in the views** (OBS-003, 13.4, invariant 3; closes the first M6 issue of 2026-10-27). While the telemetry database refuses writes, nothing new is stored: no reading, and no health report of the collector. So a device read "Unknown — no fresh observation" or "Unknown — collector unavailable" once its data was old. Now it reads **Unknown — telemetry refusing writes**. One rule in the query layer does it for every view: `vakr status`, the TUI, the device list and page, and the overview. `read_telemetry` reads each collector's spool status on this node (`refusing`, `query/storage_status.py`), where `QuerySettings.spool` says. A status that says the last write was refused (`refuses_writes`, the `spool` check's rule) marks that collector, while it is no older than the `spool` check allows: max(3 ingest intervals, 60 s), E.24's rule (`SpoolSettings.status_stale_s`). Then `telemetry_refuses` relabels a row-3 Unknown of that position; every other row stays, because a fresh reading is still true. A telemetry database that can't be read keeps "Unknown — telemetry unavailable". A partner position's spool is on its own node, so its view stays as it is. A file that the account can't read counts as no trouble. The cells of a device's ICMP and SNMP readings still say "unknown (collector)".
3. **Why `vakr check health` lagged about 50 s** (OBS-007; closes the second M6 issue). The ingester wrote `status.json`, which the `spool` check reads, only at the end of each ingest cycle. A cycle whose writes are refused makes 5 attempts, each waiting SQLite's 5 s busy timeout, with 1, 2, 4 and 8 s of backoff between them: about 40 s, after the 10 s ingest interval. Now it writes `status.json` before each backoff too, so the check reads the refusal within about one ingest interval and one busy timeout. E.36's bound of 90 s for S3 stays.
4. **The health advice for exit code 78 names the cause** (OPS-001, OPS-T01; replaces in part E.27 decision 19). A service exits with 78 for a saved file, for the API's address, port or socket, and for a database schema. The `services` check said "run `sudo vakr config validate`" for each, and that command says "valid" for a schema. Now, when a service failed with 78, the check makes the check of the saved files (`next_start`'s, `refusal_step`). It names what that check found, such as "the API could not serve: 1 problem; run `sudo vakr config validate`". When the saved files pass, it says that the cause may be a database schema, and gives `sudo vakr db status`. When this account can't make the check, it gives both commands. The check runs only when a service failed with 78, so a healthy node pays nothing.
5. **A refused file at the current version names the line** (CONF-009, CFGM-006; closes the follow-up of 0.8.0's re-check). `config.toml` and its drop-ins named the line already, and so did an older inventory or `policies.toml` (`config upgrade`). A problem of the inventory or of `policies.toml` at the current version named the file and the key only. Now it names the line too, as `/etc/vakr/inventory.toml:9: interface_annotations[0].down_mbps: ...`, in `vakr config validate`, the package's message and `vakr policy validate`. One function finds the line (`PolicyIssue.where`, through `line_of`). A reason that names its line already, such as a file's version, keeps it once.
6. **`vakr config validate` reads `vakr-api`'s `ReadWritePaths`** (CONF-009, 15.3; closes the first gap of E.49's smaller fixes). The packaged unit sets `ProtectSystem=strict`, so the service may write only the folders of `ReadWritePaths` (`/var/lib/vakr` and `/run/vakr`). The check asks systemd for both properties (`systemctl show`), which merges the unit and its drop-ins as systemd itself does. A socket folder that the unit keeps read-only is a problem: "api.socket_path: vakr-api may not write /srv/vakr: its unit makes it read-only (ProtectSystem=strict); add a drop-in with ReadWritePaths=/srv/vakr". `full` and `yes` are judged as systemd defines them. Symlinks and `..` in the folder and in `ReadWritePaths` are followed, as systemd follows them, so `/var/run/vakr` is `/run/vakr`. Without systemd's answer the API's options are not checked at all (E.49 #25), so the unit files are never read in its place. `next_start` gives the same answer.
7. **The API counts a name's length in NFC form** (META-006, UI-004; replaces E.49 #30's last sentence). The API's bound on a name (`Name` of the inventory, the sites and the regions; a name in a bulk add; a dashboard's name and a widget's title) counted the text as sent, so a name typed in NFD near its bound was refused before vakr put it in NFC. Now the API counts it as vakr keeps it, through `typed_length` in `vakr.domain.hidden`, the module of E.49's one check of typed names. The text stays as sent, so `typed_name` still names a refused character as typed (E.49 #29). The body's own bound (`api.max_body_bytes`, 64 KiB, E.30) bounds the text as sent. The OpenAPI document keeps each `maxLength`.
8. **One order request that names an interface twice is refused** (LIFE-007, META-007; replaces E.49 #12's last sentence). JSON keeps the last value of a repeated key, and two spellings of one UUID make one key, so such a request kept the last number. Now it gets 422 before anything is saved, naming the interface by its UUID: "interface ... is named twice". The route reads the body as sent once more for this (`named_twice`).
9. **A download to a file has a limit as a whole** (EGRESS-001; replaces E.48 #2's and E.49 #24's "keeps the limit of each read", and closes the last gap of E.48's header time limits and of E.49). A server that sent a release package a byte at a time held a self-update for as long as it liked. Now the body of a download gets 1,800 s as a whole (`EgressSettings.download_timeout`). `within`, E.49 #23's timer, shuts the socket down when the limit passes. The connection keeps its socket for this (`held`), because `http.client` lets go of it when an answer closes the connection (`Connection: close`, HTTP/1.0). The message names the address and the limit: "https://assets.example.net/vakr.deb: the download took longer than 1800 s". The portable package has no default: `build_egress_settings` sets `DOWNLOAD_LIMIT_S`. The part file is removed, as after any failed download.

**Sites from the command line** (META-006, META-008, META-009, MPOS-003, SEC-018; E.37 #19).

10. **`vakr site`** (closes E.37 #19's first gap). `vakr site list [--retired]`, `show SITE`, `add NAME`, `set SITE` (`--name`, `--code`, `--region`, `--time-zone`, `--description`; `""` clears a field), `rename SITE NAME`, `retire SITE` and `restore SITE`, each with `--json` (the API's `SiteRecordOut`; the list gives the fields of `GET /api/v1/sites`). It is `vakr device`'s style: the same exit codes (0; 1 refused or invalid; 2 usage; 4 no database), `cli:<login>` in the audit, and a refusal on a peer that names the primary. It goes through `SiteEditor`, the API's and the web UI's one code path, so the checks, the refusals (a site that `inventory.toml` or hirdir manages names its source; a retirement names how many devices, retired ones included, still hold the site) and the audit events (`site.create`, `site.update`, `site.retire`) are theirs. The command lives in `cli/cmd_site.py` and its output in `cli/site_render.py`. Every text that can't be printed, such as a name or a code from hirdir or a description with a terminal escape, is shown through `repr`. A refusal of `vakr site` or `vakr device` that names such a record shows each of those characters by its code (`tell` in `cli/inventory_support.py`).
11. **Who may run it, and how a site is named.** As `vakr device`, it writes the database as the service user (`guarded`), so it needs root on a node: the node's admins. The API's admin role is not asked, as for every command that writes the database. `SITE` is read as a device's `site` is (a name, a code, a path or a UUID; `same_form`), but it finds a retired site too, so `restore` can name it. A name that two sites share is refused with both paths, as for a device's `site`.
12. **An import restores no site** (replaces E.37 #19's second gap). A TOML import whose `[[sites]]` row names a retired site, by its UUID too, is refused: "site 'dal1' (UUID) is retired: rename or restore it first (`vakr site restore UUID`, or its page in the web UI)". Until now a row with the UUID changed the site's fields and left it retired. **Why refuse and not restore:** an export leaves retired sites out, so a file that names one is an older export or a copy of one. Restoring from it would undo an admin's retirement without a word, and the plan would not show it as a change of state. A refusal names the site and the way out, and a person decides. A site that hirdir retired is restored in hirdir, so its refusal says so and names no `vakr site restore`, which hirdir's site refuses. `inventory.toml` refused such a site already. The rule is `_owner_problem` in `inventory/placing_sites.py`.

**Exports of names that vakr refuses** (META-010, E.38, E.41 #19, E.49).

13. **An export that vakr would refuse to read is refused** (the follow-up of 2026-12-16). vakr reads each export back with the file's own reader (`parse_inventory`, the reader that `vakr config validate` uses) before it writes it (`require_importable` in `inventory/export_check.py`). A problem in a table that the output holds stops the export with exit 1. So does a table with more entries than one file holds (E.26), such as more than 1,000 sites, where the database holds up to 10,000; that message says to narrow the export with `--owner`. The message names up to 5 records, each with its UUID, the field and the character by its code (E.41 #19's and E.49 #29's own words), and the fix: rename the record (`vakr device set --name`, `vakr site rename`, the web UI), or in hirdir for a record that it manages. **Why refuse:** E.38 says that every export can be imported; a file with such a name breaks that. Writing the name escaped changes nothing, because TOML reads an escape back as the same character. Writing it cleaned (a plain space, the hidden character left out) would rename the record at the next import or apply without a person choosing the new name, and could collide with another name. Refusing keeps E.38's rule of "refused, not truncated" for the bounds. A name in NFD form is no problem (E.49 #36): it is written as stored, the reader puts it in NFC, and the records compare in NFC (E.49 #31), so the file names the same records. An import or an apply then renames such a record once to NFC, as E.49 #32 says of apply. A CSV export is judged by the same rules, for its own table only: a device CSV doesn't stop on a site's name.

**Keywords** (META-012, POLICY-004; E.48 "Gaps (keywords)").

14. **One reader of the database's keywords** (closes E.48's first keyword gap). `KeywordSet.in_force(uow)` gives the packaged keywords, the files', then the database's (at most `MAX_STORED_KEYWORDS`), in E.48 #22's order. The collector's plans (`inventory/planning.py`), discovery (`discovery/reconcile/persist.py`), `vakr-api` (`KeywordService`) and now `vakr policy explain` all use it, so all of them match alike. `vakr policy explain` reads the facts, the policies and the configuration as the caller, then the database as the service user (as `guarded` does, so root leaves no WAL file that the services can't write). A node without a database has no page keywords, so explain says nothing of it. A database that exists but can't be read exits 4, with the reason: an explanation without the keywords in force would be wrong.
15. **`vakr-api` reads the files' keywords again when a file changes** (closes E.48's second keyword gap). `FileKeywords` (`keywords/files.py`) looks at the path, time, size and inode of `config.toml` and each `conf.d/*.toml` at most every 5 s, and reads the configuration again only when one changed. **Why this way:** reading the files at each keyword change alone would leave the Keywords page and the try box on the old keywords until a change; a look of a few `stat` calls costs little and bounds the delay. It runs in the request's worker thread (`call`), never on the event loop, one read at a time. A file that can't be read, or a configuration that is not valid, keeps the last good keywords and logs `keywords.config_unread` once for each change; an invalid keyword gives the packaged ones, as at start. `ApiContext.keywords` is now a function that gives the keywords, and `KeywordService` calls it in each read. Other options of `vakr-api` still apply at its start.

**Status lines** (UI-011).

16. **A status line's sentences keep their space.** Svelte drops the white space at the start of a block, so `{n} selected.{#if outcome} {outcome}{/if}` showed "2 selected.Changed 2". The status lines of **Change selected interfaces** (`InterfaceTierActions.svelte`), **Tag selected interfaces** (`BulkTag.svelte`) and **Change selected devices** (`BulkDevices.svelte`) join their sentences with `sentences()` (`web/src/lib/format/sentences.ts`), and so does **Save order** (`InterfaceOrderActions.svelte`), which did it by hand. The admin's note of **Change selected devices** ran two sentences together the same way; it keeps its space now.

**Contract 1.4.0** (CFG-016, META-017, META-018; netops-contract `f9c68bd`, tag `v1.4.0`; the Architect, 2026-12-20: "1.4.0 not 1.3.0").

17. **vakr's copy is contract 1.4.0, and vakr passes `platform` over.** `contract/`, `tools/contract.py` and `LICENSE.md` are copied word for word into `contract/netops/`; `contract/README.md` names the commit. `interface-names.json` did not change, so `src/vakr/defaults/interface-names.json` still equals the copy. From 1.2.0 to 1.4.0, for vakr: (a) **Unknown fields** (E.43 #3): the rule is unchanged. The invalid example `unknown-field.json` now sends `model`, and vakr still reads it and logs the name. (b) **`platform`** (D-10, owner hirdir): `CatalogEntry.platform` and `Device.platform` replace `Device.os_family`, which 1.2.0 had with no owner and vakr knew and passed over (1.3.0 named it on the catalog entry too). vakr monitors without a platform, so it stays known and passed over: `DEVICE_FIELDS` names `platform` in place of `os_family`, and the catalog's `ENTRY_FIELDS` add it, so neither is logged as unknown. The new valid example `13-hirdir-platform.json` reads with no unknown field. (c) **No field that vakr owns or sends to hirdir changed**, so the report to hirdir stays as it is. (d) **D-23**, a tool that connects to devices passes over a device with no management address and names it. vakr does so for a new device with neither a primary address nor an FQDN: it waits, and the plan says "it has no primary management address and no FQDN in hirdir" (E.43). Read word for word, D-23 and D-24 differ from vakr in three cases, which wait for the Architect's word: a new device with an FQDN and no address is added and polled at its FQDN (CFG-018); a stored device whose address hirdir drops keeps vakr's address, with a note; and a device whose addresses are none of them primary waits, where D-24 takes the first. vakr keeps its behaviour until he decides. (e) **D-24**, `contract.py devices`: a list for tools that have no reader of their own; vakr has one, so it doesn't use it. The copy carries the command. *Since 2026-12-25 the copy is contract 1.4.1* (`7b43bb6`, tag `v1.4.1`): it mends `contract.py devices` and changes no field, so (a) to (e) stand.

**Gaps (sites, exports, keywords).** E.37 #19's other gaps stay: a device that `inventory.toml` manages, once dropped from the file, still holds its site, and an interface's `site_override` does not count as holding a site. `vakr site` has no bulk move or retirement of devices; the web UI and the API have them. An export refused for a name from hirdir waits for hirdir to change that name, or for `--owner file` or `--owner api`, which leave hirdir's records out. A TOML import that names a retired region by its UUID still changed its fields and left it retired, as it did for a site before #12. The Architect chose to refuse such an import, as #12 does for a site (#29), and E.51 #27 does so.

**Test races** (#18 and #19; QG-013, SNMP-T12, SNMP-015, OBS-001). This round's three flaky tests were each run as 20 copies at once on 16 workers (`uv run pytest --count 20 -n 16`), and each passed 20 of 20. The cause of #18 was then reproduced for SNMP-T12 with the unchanged test. The race of #19 was never seen to fail. No new bound: the timing tests keep theirs.

18. **A test that times the event loop or a deadline freezes the objects that earlier tests left** (`frozen_heap` in `tests/conftest.py`). In the full suite, each worker holds 450,000 to 760,000 objects from earlier tests. A full garbage collection over them stopped a worker for more than 0.1 s, and up to 0.55 s, 9 to 13 times in each of 16 workers in one run with coverage (2026-12-20). When one lands in a timed window, the test fails for a cause outside the code under test. SNMP-T12 saw 0.167 s of lag against its 0.1 s on 2026-12-10, at load 2.9, and `test_registration_and_health_cadence` saw its first report 515 ms after the start against its 0.5 s. Reproduced for SNMP-T12 with a heap of that size and a full collection from another thread every 0.3 s: it failed 16 of 16 copies, and passed 16 of 16 with the fixture. The cadence test failed only under a harder setup: a heap of 1.1 million objects with a full collection every 0.05 s. Then it failed at least 15 of 16 copies, on its 0.9 s bound for the gap between reports, and passed 16 of 16 with the fixture. Its real failure, the first report at 515 ms, was not reproduced, so for that test the cause is likely, not shown. `gc.freeze()` takes the objects that exist when the test starts out of the collector's reach until the test ends. The objects that the test makes are still collected, as in production, where the heap is the collector's own. The bounds stay: SNMP-T12's 0.1 s (SNMP-015), and the cadence test's 0.5 s and 0.9 s. Why not a baseline measured in the same run: a collection lands at random, so a baseline taken before the poll does not see it. Why not `gc.disable()`: the test would then no longer count the collections of the code under test.
19. **A test server's port is held, never probed and let go.** A port that a test binds, reads and closes can be taken by another worker before the server binds it. The API and configuration tests ask for the `loopback_port` fixture, which holds the port with the web tests' `hold_port` (E.40 #5) until the test ends. The holder sets `SO_REUSEADDR` and never listens. On Linux, no bind to port 0 and no connect then gets the port, and `vakr-api`, which sets `SO_REUSEADDR` too, binds and listens on it (checked on 2026-12-20: 20,000 binds to port 0 and 3,000 connects never got it). snmpsim can't take a held port: it can't share one, and on a port in use it says "Listening" and answers nothing until the 60 s wait ends. So snmpsim binds port 0, and the test reads the port that the kernel gave it from `/proc/net/udp` and the process's open files. A test of a silent device holds a socket that is never read. No failure of this race was seen in this round (about 45 full runs): the fix closes it before one is.

**Gaps (test races).** `test_col_stop_in_flight.py::test_a_clean_stop_while_storage_refuses_writes_loses_nothing_it_spooled` was not reproduced: 368 copies passed in this round, at 16 to 48 workers, with and without coverage, and with the full collections of #18. Its one failure (2026-12-17) left an `IcmpObservation` unstored. That is a lost record, not a late one, so #18 does not explain it. The `SQLITE_BUSY` warnings beside it are the test's own: its writer refuses every batch with that message. It stays as it is until it fails again.

**The traceability record** (#20 and #21; QG-012, section 26 #1 and #5; the Architect's answer of 2026-12-20, "List every one": each row that is not built comes to him for a decision, also where 27.4's "Deferred past MVP" covers it). It adds no bound.

20. **How a row's status is judged** (extends Appendix B's list of statuses; *extended in part by E.52 #24* for a broad requirement, a scope statement and a requirement for room). The person who judges a row reads the code, the tests and the documents at one commit, not the row's old note. Each status means one thing:
   - `Implemented`: the code does each thing the requirement asks, and a test in `make check` shows it. The row names the code, the test and the document. For a rule of the release process, the step of the release guide that asks for it stands in for the test (VER-004).
   - `Verified`: `Implemented`, and a run outside `make check` passed too: a system test on a built package (the package, resilience, two-position or hirdir test), a measurement, or production's evidence. The note names the run and its date.
   - `Pass`: a test row, such as WEB-T03 or a phase of a system test, whose test passes.
   - `In progress`: a part is built. The note says what is built, then "Left:" and exactly what is missing.
   - `Not started`: nothing is built.
   - `Deferred`: what the requirement asks is not built, and 27.4 or a decision puts it past the MVP.
   - `Not used`: the requirement only allows something (a "may"), and a decision says that vakr does not do it.
   - `Approved`: the row records a decision of the Architect, not a requirement.

   A status carries no qualifier. A row's scope, such as "(collector)" or "(manual entry)", goes in the requirement cell, and the rest goes in the note. Each path that a row names is a tracked file, and each test name is found by `git grep`. Each row that is not built in full goes to the Architect with what is missing, whether 27.4 covers it, and a proposal: build, defer or not applicable. Only his word makes a row `Deferred-approved` or `Not applicable-approved`. Why: the old statuses mixed the scope, the evidence and the state, such as "Implemented (query)" and "Pass (full run)", and many notes still said what an early milestone had not built yet.
21. **What the first pass by this rule found** (2026-12-20, at the base of this round). Of the record's 557 rows, 151 had a status other than a plain Implemented, Pass or Verified: 73 In progress, 5 Partial, 2 Deferred, 2 Approved, 1 Not started, 1 Simulated, 1 Not used, and 66 with a qualifier. After the pass these 151 are 74 Implemented, 22 Verified, 7 Pass, 41 In progress, 3 Deferred, 2 Approved, 1 Not started and 1 Not used. At the base, the whole record held 456 Implemented, 24 Verified, 29 Pass, 41 In progress, 3 Deferred, 2 Approved, 1 Not started and 1 Not used. The 46 rows that are not built in full went to the Architect: 27.4 covers 9 of them in full and 10 in part, and the proposals are 25 build, 18 defer and 3 not applicable. This pass judged only those 151 rows. It did not sweep the blueprint for requirements with no row: a later check found 42 requirement IDs that the record names nowhere, such as SEC-004, CONF-005 and SVC-008, and MVP-ACC-09 has none either. QG-009, QG-011 and QG-012 are test IDs of 26.x, with no row of their own. Those IDs went to the Architect too. When the round's lanes were joined, six rows outside the 151 that said Implemented, while their notes named a part not built, became In progress: PKG-003 (holding collection until setup), PKG-005 (`vakr data purge`), TIME-001/005/006 (TIME-006's settings), TUI-002 (the most recent change), the E.2 status (row 8) and ICMP-013/014 (ICMP-T05 at the integration layer). They went to the Architect as well. After the join, with the 14 rows that this round's fixes and sites added, the record holds 571 rows: 464 Implemented, 24 Verified, 29 Pass, 47 In progress, 3 Deferred, 2 Approved, 1 Not started and 1 Not used. His answers become later decisions of E.50, and the rows cite them.

**The rows not built** (#22 to #30; QG-012, section 26 #1; the Architect, 2026-12-20: "go through the not-built list with me, and drop the NetOps sign-off, drop the MRTG and Smokeping compare"). He went through the list of #21 and answered each question in turn. These decisions change no code: each item to build comes in a later round, and its guide changes with it. They add no bound.

22. **MVP acceptance drops the NetOps sign-off and the compare with MRTG and SmokePing** (MVP-ACC-03, MVP-ACC-04, MVP-ACC-10; replaces E.34). The Architect: "drop the NetOps sign-off, drop the MRTG and Smokeping compare".
   - MVP-ACC-10 needs no confirmation from NetOps. Its gaps part passed on production on 2026-12-17 (0.11.0): 30 days, 0 of 109 gap rows unexplained. So the row is `Verified`.
   - MVP-ACC-03 (traffic within 2% of MRTG) and MVP-ACC-04 (RTT and loss against SmokePing) are no longer MVP criteria: `Not applicable-approved`. E.34 stays as the record of the compare tooling until that tooling goes.
   - A later round removes the compare tooling, with its tests and guides (his answer: "Remove it"; built by E.51 #26): `vakr acceptance export` (`vakr.query.parallel_*`, `cli/acceptance_export.py`), the field kit's `mrtg`, `smokeping` and `acceptance` profiles, and `tools/acceptance/`. FIELD-002 (28.5) and the `acceptance` row of 29.2 change with it.
   - His other MVP steps stay: the timed install (MVP-ACC-07), CheckMK or Nagios on `vakr check health` (MVP-ACC-09), and the coverage report from production (MVP-ACC-02).
   - Passing MVP acceptance still lets him retire MRTG and SmokePing, and still starts `.rpm` packaging (27.6, PKG-006).
23. **The manual screen-reader pass is dropped** (UI-011, WEB-T08, WEB-T09; replaces E.31 #18). His answer: "Drop". These manual steps are dropped: UI-011's scripted review with a screen reader, the manual parts of WEB-T08 and WEB-T09, and the manual pass that three web page rows waited on (the forms of META-013, the site pages of META-006, and the region pages of META-014 and META-015). The rest of each row is built and checked by machine, so UI-011 and the three web page rows read `Implemented`, and WEB-T08 and WEB-T09 read `Pass`. Each note names the dropped part (#25's rule). Pages are still built to UI-011. The automated checks stay in every change: axe in both themes, the keyboard paths, focus after each step, the narrow widths, and text and an icon with each colour. TEST-015's formal WCAG audit stays deferred past the MVP (27.4, #25). Section 26's criterion 8, for v1, is unchanged.
24. **SNMPv3 is in the MVP** (SNMP-001, SNMP-003, SNMP-016; changes 27.4 and 27.7). His answer: "Move SNMPv3 into MVP while other topics remain later". SNMPv3 polling with USM authentication and privacy (SNMP-001, SNMP-003, SNMP-T02) and SNMP-016's context name are MVP scope, to build in the next round. SNMP-016's other missing parts, a UDP port for the devices that name a credential and a source address for each collector, are built with it (his answer: "Build with SNMPv3"). How, as he agreed on 2026-12-20 ("Agreed on all points; 1 and 2 proceed"): the port and the context name go on the credential entry that a device names (`credential_ref`), as an optional `port`, else `snmp.port` (161), and SNMPv3's context name. The word stays "credential": "profile" already names the storage profile and the field kit's profiles. The source address is a setting of each collector, in its own `config.toml`, one for IPv4 and one for IPv6, because each collector host has its own address and both positions poll the same device. Not decided, perhaps for after the MVP: choosing which collectors poll a device, and more than two collectors (MPOS-001 allows one or two positions). "SNMPv3." leaves 27.4's Deferred list and joins its MVP list, and the first item of 27.7 moves into the MVP. SNMPv3 polling and discovery are built by E.51 #1 to #8, so the collector no longer refuses an SNMPv3 credential. The credential's port and context name, each collector's source addresses, and the one rule that builds every target are built by E.51 #9 to #12.
25. **The other deferrals are approved** (section 26 #1; *extended by E.55 #19*: SCALE-004, SEC-008, ARCH-003 and API-003). His answers: "Move SNMPv3 into MVP while other topics remain later" for 27.4's list, and "Defer all" for the items that 27.4 does not name. These are `Deferred-approved`:
   - From 27.4's Deferred list: `.rpm` packaging (PKG-006); the PostgreSQL, TimescaleDB and ClickHouse adapters (DB-001 to DB-007 on those backends, STORE-001, STORE-002, and their connection options under CONF-009); the asynchronous export (API-012, API-T09); Server-Sent Events (API-009); public dashboards (UI-007, API-010, DASH-008, DASH-009, SEC-014, and the audit of a publication under SEC-018); Enterprise scale (TEST-004, SCALE-001); several worker processes in one collector (SCHED-014); adaptive interval changes (ADAPT-002 to ADAPT-007, and `adaptive_polling` under POLICY-007); Go components (VER-001's `-ldflags`); OIDC and SSO; and the formal WCAG audit (TEST-015).
   - Not named in 27.4: the field kit's field allowlist, with its test OBS-T05 (SEC-020); policy explain in the API and the web UI (POLICY-004); the collector applying a rule's settings (POLICY-007, E.25 #10); probe, SNMP and restart counts in each rollup bucket (RET-006); an identity score (IFID-005); the API routes for policies, policy explain, events and imports (API-001); import, projection rebuild and maintenance as operations with an ID (API-011); holding collection until `vakr setup` has run (PKG-003); `vakr data purge` (PKG-005); E.2 row 8's discovery and identity-review parts; and estimated-cost ordering (SCHED-015, which E.25 #9 calls post-MVP; his answer: "Defer").

   **How a row reads** (the Architect, 2026-12-20: "Judge on the rest"; extends #20; *extended by E.52 #25*: one piece of evidence has one row). A row that is built except for a part he deferred or dropped reads `Implemented` when the rest is built, or `Pass` for a test ID. Its note names the deferred or dropped part and its decision. `Deferred-approved` and `Not applicable-approved` are only for a row deferred or dropped whole, such as PKG-006, UI-007, TEST-004 and SCHED-014/015, or QG-010, CONF-006, RET-005, MVP-ACC-03 and MVP-ACC-04. A row with a part still to build stays `In progress`, and its note names the deferred part too. The IDs with no row yet, such as STORE-001, SCALE-001 and API-009, are judged the same way in the rows of #27.
26. **Three rows are not applicable** (QG-010, CONF-006, RET-005). His answer: "Approve all three". They are `Not applicable-approved`:
   - QG-010's sdist: vakr ships only the `.deb` and the field kit (PKG-001), so nobody installs an sdist.
   - CONF-006's environment and one-shot command-line overrides: the services read only their files, so `vakr config validate` checks what runs. vakr supports no environment override.
   - RET-005 only allows dropping packet and error rollups early. vakr keeps them, because MVP-ACC-02 needs them (ADR-021 amendment 3).

   A later round may remove the sdist target in `pyproject.toml` and the unused `overrides` argument of `load_config`. *Replaced in part by E.52 #8 and #9: the sdist target is gone; `overrides` stays, because the checked editor uses it.*
27. **The next round builds these** (his answers chose every item offered). Their rows stay `In progress` until then.
   - Collection: settings for the freshness multiplier and minimum margin (TIME-005, TIME-006); a stored record of each lifecycle transition, and `lifecycle.stale_after` (LIFE-006, LIFE-003), with TUI-002's sort by the most recent change, which needs that record; target guardrails: loopback refused by default, and a resolved name checked against both lists (SEC-015); and ICMP-T05 against the SNMP simulator (ICMP-013, ICMP-014). Built in E.51 #15 to #24.
   - Operations and gates: an event ID on every log call, with LOG-T01 (SVC-006; built by E.52 #1); a time-sync check (SVC-007; built by E.52 #2); a licence check of the Python packages and an SBOM in each release (QG-008, QG-011, SEC-017; built by E.52 #12 to #14); and a 95% branch-coverage gate on the critical modules of 17.8 (QG-006; built by E.52 #15 and #16).
   - Pages and records: a compact recent graph for each interface on the High-priority page (DASH-001, UI-008; built by E.52 #17 to #19); a policy rule's interest on the pages (META-012; built by E.52 #20 and #21); an audit event for each change to `policies.toml` and each migration (SEC-018; built by E.52 #3 to #5); and a restore test that checks users, policy records and identity history (BAK-T01; built by E.52 #6).
   - Two small items: the version in the published documentation's footer (VER-001; built by E.52 #10), and refusing a `profile.name` other than `compact` (CONF-009; built by E.52 #7).
   - A row in `docs/traceability.md` for each of the 42 requirement IDs that have none (his answer: "Add rows next round"), such as PROD-001 to PROD-005, SCALE-002 to SCALE-004, CONF-001, SEC-004, MPOL-002 to MPOL-005, MPOL-007 and OBS-008. Each gets a status, and any row not built comes back to him. Built by E.52 #23.
28. **MVP-ACC-01 measures the scheduler** (SCHED-012; replaces E.35 decision 2 and E.35's "Healthy-device slot" row). He asked what the schedule report measures, then said "yes, record it that way". The report judges whether vakr starts each poll on time:
   - It counts every poll of every device that vakr polls: full polling (ping, then SNMP), Ping only, SNMP only, and Maintenance.
   - It leaves out only a slot that vakr skipped because the same device's previous poll was still running (SCHED-012). In practice that is a slow SNMP exchange, or SNMP timeouts with retries: a poll may run to its 90 s deadline, while a ping cycle takes 1 to 2 s.
   - A poll that the collector did not start for lack of capacity counts against vakr.
   - Disabled and retired devices have no polls.
   - A poll starts when its first packet leaves.

   Where 27.6 and E.35 say "healthy-device" polls or slots for MVP-ACC-01, they mean the slots this rule counts. Device health stays in the views that show it: the status, ping loss and latency, the gaps report and the Health page. The report (`unhealthy_reason` in `query/acceptance_schedule.py`) and the acceptance guide change in the next round (built by E.51 #25). Production's evidence of 2026-12-17 left out 6 of 60,917 slots, all of them on time. The MVP-ACC-01 row is `In progress` until the report counts by this rule and runs on production again.
29. **An import restores no region** (META-014, META-015; replaces the region sentence of "Gaps (sites, exports, keywords)"). His answer: "Refuse like sites". A TOML import that names a retired region, by its UUID too, is refused with the way to restore it, as #12 does for a site. Built by E.51 #27.
30. **A command refuses a database folder that it can't search** (exit 4). His answer: "Refuse and say why". The inventory plan, the import's dry run, the two reads of the inventory source, and validation against storage exit 4 when this account can't search the database folder. The message names the folder and says to run the command with `sudo`, as `vakr policy explain` does (#14). Built by E.51 #28.

### E.51 SNMPv3, collection, and acceptance

This round's decisions: SNMPv3 (#1 to #8); the credential's port and context, and each collector's source address (#9 to #14); collection (#15 to #24); and acceptance with smaller fixes (#25 to #29). Every new setting and bound is a row of this table.

| Setting or bound | Value | Why or notes |
|---|---|---|
| SNMPv3 engines kept, one per credential (`MAX_ENGINES` in `adapters/snmp/usm_registry.py`) | 32, a constant; idle ones go oldest first | Each engine costs about 70 ms and 1 MB to build (#1, #3) |
| Agents, or reports, one engine takes before it is rebuilt (`MAX_PEERS` in `adapters/snmp/usm.py`) | 4,096, a constant | PySNMP keeps a localized key and a clock for each agent engine ID it learns from a report, and never drops them (#3) |
| A learned engine ID is kept | 300 s of open-socket time, PySNMP's own | A device that is gone is forgotten (#2) |
| Exchanges in one SNMPv3 attempt | 3 at most, inside one `snmp.timeout` | One to learn the engine ID, one after a reply outside the time window (#2) |
| A credential's UDP port (`port` of a `[credentials.NAME]` table) | Optional; else `snmp.port` (161). 1 – 65535 | SNMP-016: the devices that name the credential listen there (#9) |
| A credential's SNMPv3 user name (`username`) | 1 – 32 octets | RFC 3414's `usmUserName`, an `SnmpAdminString`: PySNMP refuses a longer one, so `vakr credentials check` does (#9) |
| A credential's SNMPv3 context name (`context`; `MAX_CONTEXT_OCTETS` in `ports/snmp/target.py`) | Optional; else the default context. 1 – 32 octets of printable text | RFC 3411's `SnmpAdminString`; refused on a v2c entry; sent in every SNMPv3 request (#7, #9) |
| `snmp.source_ipv4` / `snmp.source_ipv6` | Empty: the kernel chooses. One unicast address of the family, in its standard form | Each collector's own `config.toml` (#10, #11) |
| Credentials in one answer of `GET /api/v1/credentials` (`MAX_LISTED`) | 1,000, a constant | The device form's list; a credentials file holds far fewer (#13) |
| The field kit's `--snmp-port` | Optional; else 161. 1 – 65535 | Written as net-snmp's `defaultPort` (#14) |
| The field kit's SNMPv3 user name and context / passphrases | 1 – 32 / 8 – 255 characters of printable ASCII | What net-snmp's `snmp.conf` carries verbatim; RFC 3414's 8 characters (#14) |
| Unknown keys that one error of the field kit's SNMPv3 file names (`MAX_UNKNOWN_KEYS`) | 5, each cut at 32 characters | Names only, never a value (#14) |
| `freshness.stale_multiplier` | 2.5; 1 to 10 | E.3's multiple of the poll interval, now a setting. vakr-api reads it at its start (#15) |
| `freshness.min_margin` | 30 s; 0 to 600 s | E.3's smallest margin over one interval, now a setting (#15) |
| Lifecycle transitions kept per interface (`MAX_TRANSITIONS` in `vakr.domain.lifecycle`) | 100, a constant; the oldest go first | A link that flaps every poll fills it in 100 minutes and stays at 100 rows. At the MVP's 1,600 interfaces that is at most about 160,000 rows (#16) |
| Actor name a transition keeps (`MAX_ACTOR`) | 255 characters | E.26's name length (#16) |
| `lifecycle.stale_after` | 10 d; 1 d to 365 d | E.6's threshold, now a setting. The collector reads it at its start (#17) |
| Devices whose newest change one device list reads | E.29's 5,000 (`max_devices`), in one query | The same bound as the devices the list reads (#18) |
| `security.allow_loopback_targets` | `false` | Loopback is refused as a poll target unless a lab or a test allows it (#19) |
| Unknown field names that one warning of a pull names (`MAX_LOGGED` in `inventory/source/pull.py`) | 5, each quoted, then "and N more", a constant | A reading keeps at most 20 names, each cut at 64 characters and made printable (E.43 #3); 5 tell an operator what changed, and the line stays short (#29) |

**SNMPv3** (#1 to #8; SNMP-001, SNMP-003, SNMP-016, SNMP-T02; builds what E.50 #24 says the next round builds). The adapter polls and discovers with SNMPv3 and USM at every security level and with every protocol the credentials file accepts. `make snmp-load VAKR_SNMP_LOAD_V3=1` polls the 100-device fleet with authPriv (SHA-256, AES-128): discovery 12.7 s, poll cycle 4.8 s, per-device poll p95 2.66 s, against 10.0 s, 3.9 s, and 2.22 s for SNMPv2c in the same hour (load about 8 on 64 CPUs).

1. **One PySNMP v3arch engine for each SNMPv3 credential, kept for the process.** PySNMP's v1arch API, which SNMPv2c keeps, has no USM. Building a v3arch `SnmpEngine` with its user takes about 70 ms and 1 MB (measured at load 9 on 64 CPUs), and turning one passphrase into a master key hashes 1 MB. Per session, that would hold the event loop for about 70 ms at each poll: 7 s a minute for 100 devices. So vakr builds the engine in a worker thread, once per credential, and every session with that credential uses it. A changed credential gets a new engine; the old one serves its open sessions to their end. The engine sends each attempt through the same request engine as SNMPv2c, so one request in flight per device (SNMP-012), complete-attempt retries (SNMP-011), size halving (SNMP-017), and the counts (SNMP-018) hold for both. Why not one engine for all credentials: PySNMP indexes a user by its name alone, so two credentials with the same user name and different passphrases would collide.
2. **The engine ID is learned by the first exchange and kept** (RFC 3414 section 4). PySNMP keeps each agent's engine ID and clock. It drops an engine ID 300 s after it learned it, counting only the time the engine has a socket open, so a device that is gone is forgotten. A device that reboots or gets a new engine ID answers with a report, and vakr learns again in the same attempt: it is never refused for good. Each attempt may take up to three exchanges inside its one timeout: one to learn the engine ID, one more after a reply outside the time window. A second report of the same kind in one attempt is a credential problem.
3. **Every kept item is bounded.** At most 32 engines are kept; an idle one goes, oldest first. PySNMP keeps a localized key and a clock for each agent engine ID it has seen, and never drops them, so an engine is rebuilt after it has talked to 4,096 agents or taken 4,096 reports. PySNMP learns an engine ID only from a report that it matches to a request, so every such report counts: a handshake, a refusal, a late report, and a report from another agent (#6). An agent that keeps changing its engine ID adds a row each time, and its reports count. A report of an engine ID that PySNMP knows counts too, so the bound is an upper one; a rebuild costs about 70 ms in a worker thread. An engine's UDP socket for each source address opens with its first session and closes with its last.
4. **The engine holds master keys, never a passphrase.** Given a passphrase, PySNMP keeps it in a table. vakr hashes each passphrase in the worker thread and gives PySNMP the master key. A credential is compared with a keyed hash (BLAKE2b with a random key for this process), so the registry keeps no passphrase.
5. **USM refusals are credential problems** (blueprint 4.3). An unknown user, a wrong authentication key, a decryption error, a security level the agent refuses, a reply that stays outside the time window, and an unknown or unavailable context are `credential` errors, which are collector-side: the device is never down for them. The message names the problem and the context, never a key. A timeout stays a timeout. snmpsim drops a request for a context it does not serve, so against snmpsim a wrong context is a timeout; a real agent answers with an `snmpUnknownContexts` report.
6. **Replies only from an agent with an open session.** One socket serves all of an engine's sessions. A datagram from an address and port with no open session is dropped and counted, and one that does not decode is dropped and counted, as `GuardedDispatcher` does for SNMPv2c. A reply must also come from the agent that the request went to, and match the request's security level, context, and request ID. PySNMP matches a reply by its message ID alone, so a reply from another agent of the same engine is dropped and counted; that request then times out, and the attempt is retried (SNMP-011).
7. **The context name goes in every SNMPv3 request** (SNMP-016): `SnmpTarget.context`, empty for the default context, and the reply must carry the same one. A context stays refused for SNMPv2c. The resolved credential alone decides the version: the session sets its target's version from it, and each poll records the session's version. A target built from an older description of the credential (#12) needs no other rule, and no session is refused for its version.
8. **AES-192 and AES-256 extend the key as Cisco IOS XE does** (PySNMP's `usmAesCfb192Protocol` and `usmAesCfb256Protocol`, the Reeder draft), because IOS XE is the MVP's platform. The other variant (Blumenthal) is not offered.

**The credential's port and context, and each collector's source address** (SNMP-016, SNMP-T11, MPOS-001, FIELD-002; builds that part of E.50 #24, as the Architect agreed on 2026-12-20).

9. **A credential names its agents' port and its SNMPv3 context.** A `[credentials.NAME]` table takes two optional keys: `port`, a whole number from 1 to 65535, and, on an SNMPv3 entry only, `context`, 1 to 32 octets of printable text. A v2c entry with `context` is refused: "context applies only to SNMPv3 (version = "3")". Without `port`, the devices are polled at `snmp.port`; without `context`, in the default context. A `username` is 1 to 32 octets, RFC 3414's `usmUserName`: PySNMP refuses a longer one. Both keys are optional, so an old file stays valid: no configuration migration. `vakr credentials check` and `list` show each entry's PORT and CONTEXT (a dash means `snmp.port` or the default context), never a secret, and keep the posture note for MD5, SHA-1 and DES. The word stays "credential" (E.50 #24).
10. **Each collector has a source address for each family.** `snmp.source_ipv4` and `snmp.source_ipv6` are options of the collector's own `config.toml`, so each position of a two-position site sets its own (MPOS-001). Empty, the default, lets the kernel choose, as before. A value must be one unicast address of its family in its standard form (`2001:db8::7`, not `2001:DB8::7`): the option catalog's formats `ipv4` and `ipv6` refuse anything else, so `vakr config validate` exits 78 and `next_start` warns. A change applies at the collector's next reload. "Polled from" and more than two collectors stay undecided (E.50 #24).
11. **An address that this host doesn't have is a note, not a refusal.** `vakr config validate` prints "note: not checked: snmp.source_ipv4: this host can't use 192.0.2.77 now", and `next_start` stays OK. **Why:** the host may get the address later: a VRRP or keepalived address, an interface that comes up after the collector, or a lab. A refusal would stop the collector and hold an update for something that the host fixes without vakr. The collector checks the address at each session (`_check_source` in the adapter): it can't bind, so the poll is collector trouble (`TRANSPORT`, "cannot send from ..."), never target-down (invariant 2).
12. **One rule builds every SNMP target** (`SnmpConfig.target` in `collectors/snmp/config.py`), for polling, discovery, rediscovery and `vakr snmp`. Stage 2 reuses Stage 1's target.
    - The port: `vakr snmp --port`, else the credential's, else `snmp.port`. The SNMP version and the context: the credential's.
    - The source: `vakr snmp --source`, else this collector's key for the target's family. A DNS name with no address family resolves in the family of its source: IPv4 when `snmp.source_ipv4` is set, else IPv6 when only `snmp.source_ipv6` is. So once `snmp.source_ipv4` is set, a device named by a DNS name with only IPv6 addresses needs `address_family = "ipv6"`; without it, its lookup finds no IPv4 address, and the poll is a resolution problem of the collector, never target-down. **Why:** a source is set because the network expects requests from it; a request from another address meets the device's access list, and reads as a device that does not answer.
    - The credential is read where it is read today: `FileCredentialProvider.summary` gives its version, level, port and context, never a secret. It uses the provider's parsed file, which a `stat` of the file and its folder keeps current, so no poll reads the file again. The collector asks in a worker thread, never on the event loop. A credential that it can't describe gets `snmp.port` and SNMPv2c; the adapter then names the problem when it resolves the credential at session open, so the message stays in one place.
    - The SNMP adapter builds the context into each SNMPv3 request (E.51's SNMPv3 decisions).
13. **The device form names the credential's kind.** `GET /api/v1/credentials` (admin) lists each SNMP credential's name, version, security level, port and context, at most 1,000, from the read of the credentials file that each edit makes. The SNMP credential field offers those names, and its note starts with "SNMPv3, authPriv." or "SNMPv2c." for a name in the list. It never holds a secret. A file that can't be read gives an empty list; the save names the problem.
14. **The field kit's `snmp` profile walks SNMPv3 devices** (FIELD-002, FIELD-004; the Architect's answer "Field kit with SNMPv3"). `--snmpv3-file FILE` takes a TOML file that only its owner can read (mode 0600), with the key names of a vakr credential: `username`, `security_level`, `auth_protocol`, `auth_secret`, `privacy_protocol`, `privacy_secret` and `context`. It replaces `--community-file`; both together are refused. `--snmp-port` sets the port for either version. The settings reach net-snmp only through the private `snmp.conf`: `defVersion 3`, `defSecurityName`, `defSecurityLevel`, `defAuthType` and `defAuthPassphrase`, `defPrivType` and `defPrivPassphrase`, `defContext`, and `defaultPort`. vakr's protocol names become net-snmp's (`SHA256` is `SHA-256`, `AES128` is `AES`, and `AES192` and `AES256` are `AES-192-C` and `AES-256-C`, the key extension of Cisco IOS XE that the poller uses, #8). A file's unknown keys are named, at most 5, never a value. The walks no longer pass `-v2c`: `defVersion` decides. No secret goes on a command line, in a message, in the step log or in the bundle: each passphrase is a redacted secret of the bundle writer, and the manifest records only `snmp_credentials` (version, source and port). A TOML error keeps only its line number. The kit still imports nothing from vakr.

**Collection** (#15 to #24; TIME-005, TIME-006, LIFE-003, LIFE-006, TUI-002, SEC-015, NETSEC-001, ICMP-013, ICMP-014, ICMP-T05): E.50 #27's collection items, each checked against the code first.

15. **One freshness rule, with settings** (TIME-005, TIME-006; replaces in part E.3, and closes E.17's "the freshness multiplier and minimum margin"). Two copies of E.3 were constants: `stale_after` in `domain/state.py` and `stale_threshold_s` in `logic/freshness.py`. Now `FreshnessRule` in `vakr.domain.state` is the one rule, with `freshness.stale_multiplier` and `freshness.min_margin` as its settings and E.3's values as their defaults, so nothing changes by default. The current-state read models no longer carry a verdict: they carry the age and the effective interval, and the query layer judges both with the rule from `QuerySettings`. So the device list, the freshness filter, the device and interface rows, E.2's row 3, and a collector's health report ("unavailable", E.29 decision 4) all read the configured rule. `vakr collector once` judges the poll it has just made with E.3's defaults: its age is a few seconds, so no setting changes the answer. The acceptance reports and the Health page's graphs take their "collector silent" bound (`HEALTH_SILENCE_US`, E.27) from the rule's defaults too, not from the settings, so acceptance evidence does not change with a setting; it was a third copy of the numbers.
16. **A record of each lifecycle transition** (LIFE-006; metadata migration 0022). `vakr.logic.lifecycle` computed the transitions, and the writers dropped them. Now `InterfaceRepository.set_lifecycle` stores them in the same unit of work as the new state: the interface, the prior and new state, the reason, the effective time, the source (`stage1`, `discovery`, `timer`, `admin`), and the administrator for an admin action. Stage 1, discovery, and an administrator's review decision (a taken `ifIndex`, a mapped identity) write them. A move to `STALE` is recorded when the next Stage 1 or discovery applies the timer, with the time the threshold passed. Each interface keeps its newest 100; the adapter deletes the rest after each write. The table is `WITHOUT ROWID` with a UUIDv7 key, so no row number leaves it (DB-007), and its rows go with their interface, which vakr never deletes (META-009). **The peer does not copy the record** (E.13 #3). It is history of decisions that only the primary makes (a peer never writes lifecycle, E.6 "Peers"), like the audit log, which stays on each node. Copying it would bring a table whose rows are deleted after each write into the replica's row-for-row digest. A peer's device list then has no change times, and orders by name within a severity (#18). Each interface's state, with `inactive_since`, still replicates.
17. **`lifecycle.stale_after` is a setting** (LIFE-003; E.6, E.17). The collector reads it at its start and hands it to the inventory service, where `STALE_AFTER` was used; 10 days by default. The policy setting `stale_after` in `policies.toml` stays validated and not applied (E.25 #10).
18. **The device list's most recent change** (TUI-002, 7.7; replaces E.29 decision 1's sentence "State changes are not recorded yet"). **Interpretation recorded:** vakr records interface lifecycle, not device status. A device's most recent change is the newest lifecycle transition of its interfaces. One query reads it for every device the list reads, with one index seek per device, never one query per row. A device with no recorded change sorts after those with one, then by name. The TUI, the web UI, and the API share this order.
19. **Loopback is refused by default** (SEC-015, NETSEC-001; replaces in part E.26 #2 and E.26's `security.allowed_target_cidrs` row). SEC-015 denies loopback by default; E.26 #2's "any unicast address" admitted `127.0.0.0/8` and `::1`. Now `security.allow_loopback_targets = true` allows it, for a lab or a test. An IPv4-mapped loopback address counts as loopback. The setting lifts only this refusal: the allow and deny lists still apply, and multicast, unspecified, and broadcast addresses stay refused. The inventory refuses a loopback literal unless the setting allows it, so a lab whose inventory polls `127.0.0.1` sets it before it upgrades.
20. **Each poll checks the address it sends to** (SEC-015). The rule moved from `inventory/guardrails.py` to `vakr.domain.targets`; `vakr.config.targets.target_policy` reads its three settings for every reader. The ICMP step checks the address it resolves, and the SNMP session checks the address its own lookup gives (`SnmpSettings.targets`, `adapters/snmp/factory.py`). Neither makes a lookup of its own. So a DNS name is checked against both lists once it resolves, and a literal that a narrowed list refuses after it was stored is refused at its next poll. The keys reload live in the collector.
21. **A refused target is a configuration problem of that device, never target-down** (invariants 2 and 3). It sends no packet. The ICMP step raises `IcmpRefusedError`, a `StepRefusedError`: the scheduler records the step as skipped with the error named and flags that poll `COLLECTOR_DEGRADED`, but counts no step error, so the collector stays healthy and its other devices are not affected. The collector lists the device among its problems as `icmp_refused`. Under `icmp_gated` SNMP then runs, as for any probe that was not sent (E.25 #5), and its session fails with the collector-side kind `refused`. The SNMP step lists the device as `snmp_refused`, in Stage 1 and in Stage 2 (a DNS name that resolves elsewhere), and counts no collector fault either. The device reads Unknown (E.2 row 3), and the message names the address and the setting, such as "the address is a loopback address; security.allow_loopback_targets = true allows it".
22. **`vakr snmp` and `vakr icmp probe` apply only the fixed rules.** A person runs them by hand, at an address they name, to diagnose a device; the guardrails guard what the inventory makes vakr poll. Their settings carry no policy (`targets = None`): they read no guardrail key, so a malformed entry neither stops `vakr snmp` nor drops the `[icmp]` settings of `vakr icmp probe` (`guarded=False` of `snmp_config` and of the ICMP `settings_from_config`).
23. **The tests and the simulator poll `127.0.0.1` with one setting.** The collector lab's configuration (`tests/integration/collector/collector_lab.py`) sets `security.allow_loopback_targets = true` once. Tests that build the ICMP or SNMP settings themselves pass no policy, as the diagnostic commands do (#22).
24. **ICMP-T05 runs against the SNMP simulator** (ICMP-013, ICMP-014). `tests/simulators/snmp/test_snmp_fallback_icmp_t05.py` polls the in-process agent through the scheduler and the collector's steps under `snmp_fallback`: 0 of 5 ICMP replies, then the fallback's one Stage 1 request, which the agent answers. ICMP stays `UNREACHABLE`, SNMP is `RESPONDING`, and the device reads "ICMP lost, SNMP OK" (E.2 row 5).

**Acceptance and smaller fixes** (#25 to #29; MVP-ACC-01, MVP-ACC-03, MVP-ACC-04, FIELD-002, META-014, META-015, META-017, CFG-010; the Architect's decisions E.50 #22 and #28 to #30, and his answer of 2026-12-20, "Small leftovers"). Each item was checked against the code first.

25. **MVP-ACC-01 counts every slot of every device that vakr polls** (builds E.50 #28; replaces E.35's "Healthy-device slot" row and decision 2 in full). `vakr acceptance schedule` counts each slot toward the on-time share whatever the device answered: full polling, Ping only, SNMP only, and Maintenance. It leaves out only a slot whose record is `missed_overrun`: the scheduler skipped it because the same device's previous poll was still running (SCHED-012). A slot `not_attempted` for lack of capacity counts against the share, as before. Disabled and retired devices have no plan, so they have no records. A poll's start time is stamped when the worker hands the poll to its first step, which sends the first packet, so "a poll starts when its first packet leaves" needs no change to the scheduler. The rule is `left_out` in `query/acceptance_schedule.py`. It reads the execution state alone, so the checks of device trouble and the flag lookups went. The report's JSON and text say `counted` where they said `healthy`, and `excluded` holds only `previous_poll_running`. **Why rename:** "healthy" no longer describes the slots counted, and a reader of the JSON would think device health still decides. The reads are unchanged: one bounded read of poll marks for each device (E.35's read bounds). On the same 1,008,000 marks (100 devices, 7 days at 60 s), the tally took 1.39 s before and 1.01 s after. The whole report on one SQLite test database of those polls took 8.9 to 10.3 s before and 8.5 to 9.2 s after: the reads take most of it. MVP-ACC-01 runs on production again after the release (the Architect's step).
26. **The compare tooling is removed** (builds E.50 #22's last step; replaces E.34, FIELD-002's `mrtg`, `smokeping` and `acceptance` profiles, 29.2's `acceptance` row and TIME-T15). Removed: `vakr acceptance export` (`vakr.query.parallel_*`, `query/member_stream.py`, `cli/acceptance_export.py`); the field kit's `mrtg`, `smokeping` and `acceptance` profiles with their modules and options (`--mrtg-config`, `--smokeping-config`, `--compare-hours`, `--max-targets`, `--acceptance-targets`, `--acceptance-max-rows`, `--rrdtool`); the column scrub of tables, which only those profiles wrote (`fieldkit_tablescrub.py`); the build value `acceptance_command` and `[fieldkit.acceptance]` in `fieldkit.toml`; `tools/acceptance/` and `make acceptance-report`; the check that a tracked parallel-run report is pseudonymized; their tests and test data; `docs/development/parallel-run.md` and the parallel run in the field data guide. That is 64 tracked files. `vakr acceptance schedule`, `gaps` and `coverage`, and the field kit's `host`, `snmp`, `paths` and `vakr` profiles stay. A field kit run with `--profile mrtg` now stops with "unknown profile". E.34 stays as the record of what the tooling did. **Why:** MVP-ACC-03 and MVP-ACC-04 are no longer MVP criteria, and code that nobody runs costs each check and each reader.
27. **An import restores no region** (builds E.50 #29; META-014, META-015). An import or `inventory.toml` that names a retired region, by its name or by its UUID, is refused: "region 'Texas' (UUID) is retired: rename or restore it first (its page in the web UI)". A region that hirdir retired says "is retired in hirdir: restore it there". Before, an import row with the UUID changed the region's fields and left it retired, and a file's row by name got a message without the way out. Sites and regions share one rule and one message (`retired_problem` in `inventory/placing_match.py`); only the way to restore differs, because vakr has no `vakr region` command. Why refuse and not restore: as #12 of E.50 says for a site.
28. **A command refuses a database folder that it can't search** (builds E.50 #30; CFG-010, META-010). `open_store` in `cli/inventory_support.py` looks for the metadata database with `stat`, not `exists`, which says "no" for a folder that this account can't search. Such a folder now stops the command with exit 4: "/var/lib/vakr: Permission denied; run it with sudo". This holds for the inventory plan, the import's dry run, both reads of the inventory source, and validation against storage. Before, each read the folder as "no database yet" and planned against nothing. `vakr policy explain` uses the same function now (E.50 #14), so there is one rule, and every command that needs the database gives this message for a folder it can't search. Only a refused permission adds "run it with sudo"; another error, such as a file where the folder should be, names the folder and the error. A database that does not exist still means "none yet" where the command allows it.
29. **A pull's warning names five unknown fields** (E.43 #3; the follow-up of 2026-12-20). A reading keeps at most 20 unknown field names, each cut at 64 characters and made printable (E.43 #3). The pull's warning now names the first 5, each quoted, then "and N more", or "and at least N more" when the reading kept all 20 it may. Before, it joined all 20, about 1,300 characters in one line. A value is never logged.

### E.52 Operations, gates, pages, and the record

This round's decisions: operations (#1 to #11), supply (#12 to #14), coverage (#15 and #16), pages (#17 to #19), interest and the system group (#20 to #22), and the record (#23 to #25). Every new setting and bound is a row of this table; the round adds no configuration key.

| Setting or bound | Value | Why or notes |
|---|---|---|
| Time that `timedatectl` has for the `time_sync` check's answer (`ANSWER_S` of the `services` check) | 2 s, a constant | The same question to systemd as the `services` check (E.27 #19); it answers in about 5 ms, 40 ms at most when `systemd-timedated` starts (#2) |
| Audit events that the collector reads to judge a change of `policies.toml` | 1: the newest one of the file, by one index seek (`audit_event_by_actor`) | At its start and at each reload only (#3) |
| `db.migrate` events that one run of `vakr db migrate` writes | 1 for each database that it migrated, at most 2; the summary is cut at 500 characters (`auth.audit`'s bound) | A fresh install applies every migration in one run (#4) |
| An input file of `tools/sbom`: an SBOM, the allow list, or the copyright file (`FILE_LIMIT` in `tools/sbom/sbom_licenses.py`) | 32 MiB, a constant | npm's SBOM of every locked package is about 0.3 MB and uv's about 0.1 MB (#12, #13) |
| Components, and dependency entries, in one input SBOM (`COMPONENT_LIMIT` in `tools/sbom/sbom_bom.py`) | 10,000 each, a constant | `web/package-lock.json` holds about 320 packages and the venv 30 (#13) |
| A name or licence from package metadata in a message (`SHOWN_LIMIT` in `tools/sbom/sbom_licenses.py`) | 100 characters, made printable | Metadata is untrusted text (#12) |
| A `License` field read as an SPDX expression (`EXPRESSION_LIMIT` in `tools/sbom/sbom_metadata.py`) | 200 characters, one line, and well formed | A longer or wrapped field is the licence's own text, not an expression (#12) |
| Members read from one `.deb` (`NAMES_LIMIT` in `tools/release/release_versions.py`) | 200,000, a constant | vakr's package holds far fewer; more means it is not vakr's (#14) |
| Branch coverage of each critical module (`fail-under` of `[tool.check-coverage]` in `pyproject.toml`) | 95%: covered branches over all branches, for each module alone | 17.8, QG-006. A module with no branches has nothing to miss (#15, #16) |
| Critical modules (`modules` of `[tool.check-coverage]`) | 28, listed in #15 | 17.8's six areas, the pure logic only. A listed module that the coverage data does not hold fails the gate (#15, #16) |
| Time the gate adds to `make test` and `make check` | None: it takes about 0.4 s, one `coverage json` of the 28 modules, beside `coverage report`, which takes about 3 s | Measured on 2026-12-21: the two gates took 3.4 s one after the other and 3.0 to 3.1 s side by side (#16) |
| Interfaces in one request for several graphs (`GET /api/v1/interfaces/history/traffic`; `GRAPHS_PER_REQUEST` in `query/history_limits.py` and `web/src/lib/query/reads-history.ts`) | 1 to 12, a constant; more, or none, is 422 | E.31's 12 graph cards to a page: a group of rows costs what a page of cards costs (#18) |
| Points of each series, and the range, in one request for several graphs (`BATCH_POINTS` and `BATCH_MAX_SPAN` in `query/history_limits.py`) | 120 points, a constant: more is cut to 120; at most 7 days, a constant: longer is 422 | A graph card's points (E.31) and the range a row needs, so 12 graphs never cost 12 full-size graphs (#18) |
| A High-priority row's recent graph (`RECENT`) | The last 24 h at a card's 120 points a series: 15-minute buckets | A graph card's points (E.31); the range a dashboard's cards show (#17) |
| How near the screen a row or a card starts its graph (`NEAR` in `web/src/lib/query/reads-history.ts`) | 200 px, a constant | The graph cards' margin, now one constant for both (#18) |
| Refresh of a group's graphs | 60 s | E.31's graph refresh; paused while the tab is hidden (#18) |
| Characters of one system value in a device's summary (`SHOWN_CHARS` in `query/system_facts.py`) | 255, a constant; a longer value ends in "…" | A `DisplayString` holds 255 (RFC 2579). The store keeps 1,024 (E.46); the Hardware part shows the whole value (#22) |
| Metadata migration | 0023: `interface.rule_interest` | The tier that policy rules give (#21). The peer copies it with the interface |

**Operations** (#1 to #11; SVC-006, SVC-007, SEC-018, BAK-T01, LOG-T01, CONF-009, CONF-006, CONF-010, QG-010, VER-001, MPOL-005; builds the operations items of E.50 #26 and #27). Each item was checked against the code first.

1. **Every log call names a stable event ID** (SVC-006, 17.9; builds E.50 #27's first item). On 2026-12-21 `src/` held 99 log calls, and 25 in 14 modules named none, so their lines began with `[log]`. Each now names one, in the form the others use; a write that failed ends in `_unsaved`, as `spool.loss_unsaved` did before, so one search finds them all: `snmp.debug_disabled`, `snmp.unexpected_datagram`, `snmp.undecodable_answer` and `snmp.close_failed` for both SNMP dispatchers; `auth.kiosk_use_unsaved`, `auth.session_use_unsaved`, `auth.replication_token_use_unsaved` and `auth.password_hash_invalid`; `api.header_timeout`; `metrics.storage_check_failed` and `metrics.metadata_unavailable`; `collector.trouble_unsaved`; `spool.status_unsaved`; `credentials.development_mode`; `inventory.report_unsaved`; `inventory.source.unknown_fields`; and `inventory.source.record_unsaved` for the five lines of a pull's record that can't be written. The message of each line is unchanged. **LOG-T01** reads every log call under `src/` and fails on one whose `extra` gives no event ID of lower-case words joined by dots. An f-string counts when its first part is fixed, such as `telemetry.{kind}_failed`, whose kind comes from a closed set. A second test sends a sign-in and a failed one through the API with the services' journald formatter and no secret given to the redacting filter. Each line has its priority, event ID and component; the request line has the request ID that the answer carries; and neither password nor any cookie value appears. So the absence of a secret is by construction, and the filter stays the second line of defence (SEC-003). *Extended by E.55 #6: a line about one poll carries the poll's ID.*
2. **A time-sync check** (SVC-007, MPOL-005; builds E.50 #27's second item). `vakr doctor` and `vakr check health` run `time_sync` after `python`. It asks `timedatectl show --property=NTPSynchronized`: the kernel's own flag, which systemd-timedated reads for chrony and for systemd-timesyncd alike. Any account may ask, and no packet leaves the host. `yes` is OK; `no` is WARNING, "the clock is not synchronized, so poll times may be wrong; see `timedatectl status`", and collection goes on: a clock out of step is this host's trouble, never a device's (blueprint 4.3). No answer within 2 s, no `timedatectl`, or an answer that it can't read is OK with "not known" and the reason. **Why OK and not UNKNOWN:** the `services` check does the same when systemd doesn't answer (E.27 #19), so a slow D-Bus on a loaded host pages nobody, and the line still says that nothing is known. The check is never CRITICAL, so an update's gate never rolls back for it (`HOST_CHECKS` is unchanged). It costs one short process: a median of 5 ms in 20 runs on the development host, and up to 40 ms when systemd must start `systemd-timedated` first.
3. **A change of `policies.toml` is audited when the collector takes it up** (SEC-018; builds E.50 #27's audit of a policy change). **Rule:** at its start and at each reload, the collector reads the file once, and the rules and the file's SHA-256 come from the same bytes (`load_policy_digest`). It reads the newest audit event whose actor is the file, such as `file:/etc/vakr/policies.toml`. When that event names another version, or none exists and the file does, it appends `policy.change` (object type `policies_file`). The event's object is the version: the first 16 bytes of the digest, as a UUID. A file that is gone after a recorded version is recorded too; a node that never had the file records nothing. The summary is "policies.toml: N rules now, SHA-256 <first 12 hex digits>" ("1 rule" for one), or "policies.toml removed: no rules now", never a rule. So each version that the collector runs with has one record, a restart without a change adds none, and the first start after an upgrade records the file as it is. The file is the actor because a person may change it with any editor; `vakr config edit` keeps no record of its own. A write that fails is logged as `collector.policy_audit_unsaved`, and the next load tries again; it never stops the collector or a reload. `vakr collector once` reads the file too, but records nothing: only the running collector's inventory context writes (`writes`), so the diagnostic cycle stays read-only, and it stores no rule's tier either (#21). The action list is `auth.audit.ACTIONS`, and the audit table takes any action, so no migration is needed.
4. **Each run of `vakr db migrate` that changes a schema is audited** (SEC-018, MIG-002; builds E.50 #27's audit of a migration). A migration is already recorded in its own database's `schema_migrations` journal, with the release that applied it. The audit log adds who ran it: one `db.migrate` event (object type `database`) for each database that the run migrated, in the metadata database, such as "/var/lib/vakr/telemetry.db: schema 4 to 5 (0005 health_measures)". For the telemetry database it is the `metadata.db` in the same folder, migrated first by the same run. The actor is the person who ran it, as `vakr user` names one (`cli:alice (sudo)`), read before the command switches to the services' user, so a root run with no login name in its environment is still `cli:root`; the package's `postinst` runs the command as root, so an unattended update is `cli:root`, and an install or upgrade with `sudo` names the person. A record that can't be written, such as for a telemetry database with no metadata database beside it, is a note on stderr: the migration stands, and the exit status stays 0, so no upgrade stops for its record. A run with nothing to migrate writes none. **Why after the migration and not in its transaction:** the telemetry database has no audit table, and one rule for both databases is simpler; the journal stays the record that the schema changed.
5. **Both new actions are node-local.** `policies.toml` and each node's databases are its own, so a demoted node's resync does not list `policy.` and `db.` events among the edits that it gives up (`LOCAL_ACTIONS` in `replication/resync.py`), as for `auth.` and `node.` events.
6. **BAK-T01 checks every kind of record after a restore** (SVC-008; builds E.50 #27's restore test). The test writes a user, a device and its interface with an identity decision, a keyword, a dashboard, a collection policy record and a `policy.change` event. It backs the database up with `vakr db backup`'s function and restores it as the database guide says: the file and its WAL aside, the copy in their place. Each record then reads back equal, under its UUID, and the audit log is the same. The dashboard test stays.
7. **Only the `compact` profile is accepted** (CONF-009; builds E.50 #27's last item). The option catalog lists one value for `profile.name`: `compact`. `vakr config validate` exits 78, the services' start check refuses, and `next_start` warns, each with "profile.name: expected one of: compact" and the file and line. **Why the catalog and not a rule between options:** the profiles of 27.4 that come after the MVP are not choices of this release, and one list in one place says so. No configuration migration: no release has read the option, so a file that names another profile is refused, as any other mistake is, and not changed behind the person's back.
8. **The sdist target is removed** (QG-010; builds E.50 #26's last sentence in part). Nothing builds an sdist: the package build runs `uv build --wheel` (`packaging/container/build.sh`), and neither the `Makefile`, CI, nor `tools/release/` names one. `[tool.hatch.build.targets.sdist]` is gone from `pyproject.toml`. QG-010 stays `Not applicable-approved` (E.50 #26).
9. **`load_config` keeps its `overrides` argument** (CONF-006; replaces in part E.50 #26's last sentence). It has a caller: the checked editor (`config/edit_check.py`, CONF-011, E.14 #9) passes the inventory file that the edited file names when it judges the other option files alone, so that a mistake in that inventory is not taken for one of the edited file. Removing it would put the same rule in the editor as a change to the merged result. No environment or command-line value reaches it, so CONF-006 stays `Not applicable-approved`. Its description no longer names such overrides.
10. **The published documentation names its release** (VER-001; builds E.50 #27's footer item). md2html takes `--release TEXT`, as a portable tool takes each project value (29), and each page's footer reads "Release 1.2.3 · Source: docs/x.md"; the "All docs" listing names the release alone. The `Makefile`'s `docs` and `docs-check` read the release from `VERSION` (`DOCS_ARGS`), and the Pages workflow runs `make docs-check SITE=_site`, so the site has one list of options. Without `--release`, the footer is as before. VER-001's Go `-ldflags` part stays deferred (E.50 #25).
11. **Both retention options wait for a restart** (CONF-010, E.10; found by the record's check, #23). The collector's telemetry store takes its retention when it opens, and a reload does not open it again. The option catalog marked `telemetry.native_retention_days` and `telemetry.rollup_retention_days` `live`, so a reload neither applied a new value nor said that it waited. Both are now `restart` options: a reload that changes one names it in `collector.reloaded` ("needs a restart"), and the configuration reference says `restart`. **Why not apply it on a reload:** a shorter retention deletes data, and CONF-010 asks that a reload not make a destructive change; a restart is the explicit step. No configuration migration: the keys and values are unchanged. CONF-010's structured diff of a reload is still not built (its row). *Amended by E.55 #1 to #4: the diff is built, and a `restart` option keeps its running value.*

**Supply** (#12 to #14; QG-008, QG-011, SEC-017; builds E.50 #27's licence check and SBOM): a licence check of the Python packages, an SBOM in each release, and a check of each release's contents.

12. **A licence check of the Python packages** (QG-008; builds E.50 #27's licence check). *Amended by E.55 #14: the file has a table of its own for the runtime.* `packaging/licenses.json` is now the one allow list for the Python and the npm packages. `shipped` holds the licences a shipped package may carry: 0BSD, Apache-2.0, BSD-2-Clause, BSD-3-Clause, ISC, MIT, MIT-0 and PSF-2.0. `tools` adds those allowed for build and test tools, which never ship: BlueOak-1.0.0, CC0-1.0, CC-BY-3.0, CC-BY-4.0, MPL-2.0, Python-2.0 and Unlicense. Before, the two lists were constants in `web/scripts/check-licenses.js`, without PSF-2.0, which `typing-extensions` carries. `make licenses`, a gate of `make check` and so of CI, checks each Python package the `.deb` ships: `uv.lock` without the development and tools groups, as `packaging/container/build.sh` installs them. The portable tool `tools/sbom` reads each package's licence from its metadata: `License-Expression` (PEP 639), else a short one-line `License` field that is an SPDX expression, else the one licence classifier that names an SPDX licence. So free text such as `License: MIT License` gives way to the classifier. A package whose metadata names none of these needs a `declared` entry, read from its licence file by a person: pysnmp is BSD-2-Clause. Where the metadata says something that is no SPDX expression, such as `License: BSD`, the entry records it too (`{"licence": "BSD-3-Clause", "metadata": "BSD"}`). The check refuses an entry once the metadata says something else than it records (for a plain licence: anything), so a later change is seen, and an entry for a package not shipped. `packaging/copyright` must name each package, as the npm check requires for each bundled package. Ten paragraphs were added: pysnmp and pyasn1, textual and rich, markdown-it-py, mdit-py-plugins, mdurl and linkify-it-py, pygments, and platformdirs. Before, they fell under `Files: *`, as if they were vakr's own Apache-2.0 code. Both checks apply one rule to an SPDX expression (`tools/sbom/sbom_spdx.py` and `web/scripts/check-licenses.js`). Only a well-formed expression can pass: licence IDs joined by `AND` or `OR`, in balanced parentheses, so free text such as `MIT License` or `GPL-3.0-only and MIT` fails. Every term on the list passes, and so does a choice (`OR` only) with one term on it. An `AND` with a term off the list fails, as does `WITH`. Before, the npm check dropped the parentheses, so `(MIT OR GPL-3.0-only) AND LicenseRef-x` passed on its MIT. No locked package changes its result: 320 npm and 30 Python packages pass. The Python development tools are not checked: none ships. The package build runs the same check against the venv it packages (#13). `make licenses` takes about 0.4 s, beside the other gates. **Why the metadata and not a new dependency:** uv and the installed packages give every licence vakr ships, with the one entry above.
13. **Each release has an SBOM** (SEC-017; QG-008's "SBOM is generated"; QG-011; replaces E.31 #13). *Amended by E.55 #12: it lists CPython and its libraries too.* `make deb` writes `vakr-sbom.cdx.json` beside the `.deb`, in CycloneDX 1.5 JSON. Its root component is vakr, with the release's version and Apache-2.0. Its components are the Python packages of the package's venv, from `uv export --format cyclonedx1.5`, each with the licence #12 found: uv's export carries none. Then come the npm packages the web UI bundles (`bundled` in `web/build/vakr-web.json`), from `npm sbom --package-lock-only`, with their licences. npm's build and test tools are left out, and so is every dependency link that leads to them. `tools/sbom build` joins the two in the build container, with the venv's own interpreter, so it reads the metadata of what ships. It runs #12's check first and writes nothing when it fails. The date is `SOURCE_DATE_EPOCH`, the commit time, and the serial number follows from the release and that date, so two builds of one commit write the same file. A string that looks like a local path stops the build. The release lists the SBOM in `SHA256SUMS`, so the signature covers it, and CI's package job uploads it with the package. It is a release asset, not a file in the `.deb`. **Why `--package-lock-only`:** `npm sbom` that reads `node_modules` stops on a package name `$app` (`EINVALIDPACKAGENAME`), and `--omit dev` leaves out svelte, SvelteKit and devalue, which the web UI bundles. `make package-test` with `PACKAGE_TEST_REPRO=1` compares the SBOMs of the two builds byte for byte, as it does the packages. **Not yet in it:** the bundled CPython, the libraries it links (such as OpenSSL and SQLite), and the build tools; each release's versions table names them (VER-007). So SEC-017's row reads `In progress`: which libraries to list, and their licences, go to the Architect.
14. **A check of each release's contents** (QG-011). The optional `[contents]` table of `tools/release/release.toml` names the `.deb` and 16 member patterns it must hold: the seven units, the web UI's `index.html` and built files, the sample configuration and the defaults, `copyright`, `LICENSE`, `NOTICE` and the web licences, and the release signers. Its `each` list adds every migration of both databases: each `.sql` file that a glob of the repository finds must be a member at its place, so a package that lost a later migration fails too, and a glob that finds nothing fails. Every required artifact is an asset the release must have. The field kit and the SBOM are now required artifacts; the field kit was optional while it was new. After it signs, the release checks its folder: the `.deb`, the field kit, the SBOM, `SHA256SUMS` and `SHA256SUMS.sig`, and the members. Only a regular file counts as a member: a link, a folder, or a path with a `..` part matches no pattern, so none can stand in for a missing file. A gap stops it before it tags or publishes. `tools/release/release.py --check-contents DIR` runs the same check on a build's folder, without the signature files. `make package-test` runs it on release N beside its install tests, and so does CI's package job, on the folder `make deb` wrote. The `.deb` is read with the standard library, as for the versions table. 16.2's wheel and source distribution are not assets: vakr ships only the `.deb` and the field kit (E.50 #26), and the SBOM holds the locked dependency metadata.

**Coverage of the critical modules** (#15, #16; QG-006, 17.8; builds the QG-006 item of E.50 #27).

15. **The critical modules.** 17.8 names six areas of critical pure logic. Each maps to the modules that decide, not to the adapters, routes or commands around them:
   - Counter math: `logic/counters.py`, `logic/baseline.py`, `logic/rates.py` and `logic/uptime.py` (the `sysUpTime` wrap and reset).
   - Interface reconciliation: `evidence.py`, `candidates.py` and `match.py` in `discovery/reconcile/`.
   - Scheduling calculations: `hashing.py`, `phase.py`, `plan.py`, `timeline.py` and `admission.py` in `scheduler/`.
   - Policy precedence: `policy/resolve.py`, `policy/engine.py` and `domain/interest.py`.
   - Auth decisions: `principal.py`, `throttle.py`, `csrf.py`, `login.py`, `sessions.py`, `kiosk.py` and `replication_tokens.py` in `auth/`.
   - Spool replay: `framing.py`, `scan.py`, `cursor.py`, `reader.py`, `recovery.py` and `losses.py` in `ingest/`.

   The list is `modules` in `[tool.check-coverage]`; a change to it changes this decision. Left out: what stores or carries a decision, such as the SQLite adapters, `api/principals.py`, the persistence of a reconciliation and the spool's writer, and what only shows one. `auth/peercred.py` is left out too: its role decision (`role_for_peer`) sits beside the operating system's read of a socket's peer, and that read's fallback is reached only on another OS (13 of 14 branches). A test pins `[tool.check-coverage]` to this list and floor (`tests/unit/test_testrun_defaults.py`).

   **Measured first** (2026-12-21, the full suite at the release with E.51): 20 of the 27 first listed met 95%, most at 100%. Seven did not: `auth/login.py` 12 of 14 branches, `auth/sessions.py` 15 of 18, `auth/kiosk.py` 13 of 14, `auth/replication_tokens.py` 9 of 12, `ingest/cursor.py` 20 of 24, `ingest/recovery.py` 15 of 16 and `ingest/losses.py` 11 of 12. New scenario tests close each gap: an account disabled, or given a new password, while its old password is checked; a stored session of an account disabled outside vakr; a foreign token at rotation, logout and kiosk setup; a kiosk token revoked during setup; storage trouble while vakr records a display's or a partner's use; the replication tokens' bound, lifetimes and revocation; damage inside the newest spool segment at start; a segment header that goes bad while the collector runs; ingestion that starts before the first segment exists; and records that are not observations in an unclean stop's estimate. A new reconciliation case covers `match.py`'s last branch: a new MAC at the same port, as after a module swap. `logic/uptime.py` joined the list in review, at 16 of 16 branches. Now every module is at 100% but two. `ingest/cursor.py` is at 21 of 22: it logs a segment that overlaps the one before it (`spool.sequence_overlap`), which vakr's writer never makes. `ingest/scan.py` is at 27 of 28: `classify_tail` checks that a whole frame header is left before it decodes one. Both branches stay: the first guards against segment files that vakr's writer never makes, and the second against a file that gets shorter between two reads during recovery. One branch was dead and is gone: `_finish` in `ingest/cursor.py` is only called with a segment open. So `ingest/cursor.py` sits at the floor: one more missed branch there fails the gate.
16. **The gate.** `make test`, and so `make check` and CI's `gates` job, runs `tools/check-coverage` beside the 90% gate of E.40, on the same data file, so no test runs twice and the gate adds no time. The tool asks coverage.py for its JSON report of the 28 modules. It fails when a module is under 95%, and names the module and its figure. It also fails when the data does not hold a module, so a move or a rename can't drop one from the gate. Both gates report, even when the other fails. **Why each module alone, not each area's total:** a total lets a well-tested module hide one with few tests. **Why branches only:** 17.8 asks for branch coverage, and coverage's own figure mixes lines and branches; the lines count in the 90% gate. **Why a tool:** it keeps the rule out of the `Makefile`, reads its modules and floor from `[tool.check-coverage]`, and is portable (29.1): standard library only, and it runs coverage.py with the same interpreter, the one that wrote the data.

**Pages** (#17 to #19; DASH-001, UI-008; builds what E.50 #27 says for the High-priority page).

17. **Each High-priority row has a compact recent graph** (DASH-001, UI-008). The column **Last 24 h** stands beside the row's state and utilization. It shows the last 24 hours of inbound and outbound traffic. The graph cards' chart (UI-016) draws it, without axes, legend, cursor or slider: `TimeSeriesChart` with `spark`. It keeps their rules: a gap is a break in the line over a shaded band, never 0, and inbound is solid over a light fill while outbound is dashed. The chart's code loads with the first graph, so the rows never wait for it. Its text alternative names the span, the last value of each series and when, to the minute with the zone's short name, and how many points have no data. When the series' last values come from different minutes, each value has its own time, so an older value never reads as current. The row's link opens the full graph. The kiosk's High-priority board stays one read per refresh (E.31's "Kiosk reads per refresh", DASH-T06), so it shows no graph.
18. **One request for a group of rows** (E.31 #11 for a list). `GET /api/v1/interfaces/history/traffic?interface=…` (viewer) answers the traffic graphs of 1 to 12 interfaces. Each graph is what the one-interface route answers, in the order asked. An interface that does not exist is in `missing`, and one asked twice is read once. The page cuts its rows, in page order, into groups of 12. It asks for a group once one of the group's rows is within 200 px of the screen, then refreshes the group every 60 s. So a page of 100 rows costs at most 9 graph requests, and only for the rows a person reaches. The service reads the graphs one after another, each as the one-interface route does: one request saves the browser 11 requests, not the server's work, and 12 bounds it. The route serves only the rows' small graphs, so each series has at most a card's 120 points (`BATCH_POINTS`: more is cut to 120, the default included), and the range is at most 7 days (`BATCH_MAX_SPAN`: longer is 422). So one request never costs 12 graphs of 1,200 points over 400 days. A vitest test holds the page's group size to the route's largest number of interfaces in `docs/api/openapi.json`. The device page's cards keep one request a card (E.31 #11). Measured on 2026-12-21 with 50 rows (the end-to-end seed's 44 interfaces and 6 unknown ones), in Chromium at 1400 × 1000: the rows show in 440 ms, against 428 ms before (medians of 8 loads, inside the noise), with the same 33 script files. The graphs of the first 24 rows follow about 150 ms later, from 2 requests; scrolling to the end adds 3. One request for 12 graphs (24 h, 120 points) takes 52 ms and 220 KB, against 74 ms for 12 single requests. E.60 #11 adds `grid=true`, for one time grid with the pings.
19. **A row without a graph says why, in a few words** (UI-014, UI-015, invariant 2). "Loads when shown" before its group is asked for, "Loading…", "Load failed: Backend unavailable" (the reason after the read's retries), "No such interface", "Not available" (telemetry trouble, never a device that is down; the reason is in the title and in the notice over the list, E.59 #17), and "No data" (every point is a gap). A refresh that fails keeps the graph and adds "Stale".

**Interest and the system group** (#20 to #22; META-011, META-012, POLICY-004, DISC-004, TUI-004; builds what E.50 #27 lists under "Pages and records" for META-012, and the detail view's system description, the Architect's answer of 2026-12-20: "Small leftovers").

20. **A policy rule's tier counts on the pages** (META-012, POLICY-004; closes E.42's gap "A policy rule sets no tier on the pages"). The tier that counts is, in META-012's order: a mark, then a description keyword, then the highest-precedence matching policy rule, then Other (`secondary`). So a rule's tier now comes before Other where E.42 #2 (the mark, then the keyword, else Other) and E.45 #21 (clearing Ignore gives back the description's tier, else Other) said Other: both are replaced in part. One function decides it, `effective_interest` in `domain/interest.py`: `Interface.interest` (every page, the API, the TUI, the plans' Ignored check) and `vakr policy explain`'s decision call it. In a rule, `high_priority = true` means `high`, `false` means `secondary`, and `interest = "primary"` stays Primary (E.42). Ignored stays the strictest: a mark or a keyword that ignores an interface wins over any rule, and a rule never ignores one (E.48 #20). A keyword's Ignored never counts on an interface with a circuit (E.48 #21); `vakr policy explain` now agrees there too, and names the rule or the default in its place. The annotation answer gives `rule_interest` beside `keyword_interest`, and the interface page says "by a policy rule" where a rule gives the tier. **Contradiction recorded:** META-011 said that only a person or the inventory file gives High priority, while META-012 and E.42's gap put a rule's `high_priority = true` in the order. The choice: a rule is a person's choice, written in `policies.toml`, so it may give High priority; a keyword still never does (E.42 #3, replaced in part), and only a mark or a keyword ignores an interface. **Gap:** a rule's `sticky` and `wan_circuit` still count only in `vakr policy explain`; the pages take them from a mark or a keyword (E.42's second gap). **The update moves interfaces:** a `policies.toml` whose rules set `interest` or `high_priority` moves each interface that no mark and no keyword places, at the collector's first plan of its device after the update. The release notes say so. A circuit counts in `vakr policy explain` as it does on the pages: the policy facts carry hirdir's circuit key (`circuit_hid`) too, so no keyword ignores an interface that holds only that key. The annotation answer gives `unmarked_interest`, the tier from the same rule without the mark, so the form's "Not marked" hint keeps no rule of its own.
21. **The collector stores a rule's tier when it plans a device** (META-012; `interface.rule_interest`, metadata migration 0023). Each plan already decides the rules for every interface from the device's facts: its site, tags, groups and hardware. `build_plan` now keeps each decision's `rule_interest` and, for every interface that is not retired, Ignored and inactive ones included, lists those whose stored tier differs. `record_rule_tiers` (`inventory/rule_tiers.py`) writes them in one unit of work through `update_observed`, as discovery writes what it finds. The write moves the metadata change counter, so the collectors plan once more and find nothing to write. **Why at the plan, and not when a page reads:** a plan is where every change that a rule matches on arrives: a reload of `policies.toml` (the services take it up, as E.48 #25's keyword change does), a tag, a site, a group, a description, the hardware. A page that worked the rules out would need `policies.toml` and each device's facts in every process, a query for each device's hardware, and a list that can't filter on one stored column. **Only the primary writes** (`InventoryService(rule_tiers=...)`, off on a peer, ADR-024); the peer copies the column with the interface. A write that meets another writer, or a store that fails, is dropped and logged (`inventory.rule_tiers_unsaved`, with the error's type only); the plan stands, and the service moves its own change counter, so the collector plans again at its next look at the counter (`change_poll_s`) and tries again. `rule_tiers` is off by default: only `open_service` turns it on, for the running primary. No audit event: a rule never moves an interface into or out of Ignored, so E.45 #23's events don't apply. **Limits:** a device that vakr does not poll (Disabled, Retired) keeps the tier of its last plan; a rule that matches `admin_status` or `oper_status` never matches here, since a plan reads stored facts only (as for collection). **Measured** on 100 devices and 1,600 interfaces, SQLite, three rules, medians (2026-12-21, load average 1.5 to 4): a plan of all 100 devices 126.5 ms before and 126.4 to 127.3 ms after; the first plan after a rule change, which writes 400 tiers, 196 to 198 ms, once; the interface list, read cold, 52.1 ms before and 52.4 to 52.6 ms after; the High-priority selection, read cold, 42.8 ms before and 43.2 to 43.5 ms after (warm: 1.3 ms for 10 rows before, 1.5 ms for the 19 rows that the rules add up to after). A peer and `vakr collector once` store no tier, so their plans skip the rules for interfaces that they don't poll, as before this round.
22. **A device's summary shows its system group** (DISC-004, TUI-004, 12.4; closes the gap "not kept in inventory yet"). `vakr status DEVICE`, `vakr tui`, `GET /api/v1/devices/{uuid}` and the web page's Summary show five lines from the `system` set that discovery stored (E.46 #2): System name, System description, Object ID, Contact and Location. A missing value is "—" with E.46 #6's reason in words ("left blank", "not supported", "read failed", "not found"); a device whose system group was never read says "not discovered yet" on each line. Each value comes from the agent: the summary puts it on one line, shows each character that can't be printed as "?", and cuts it at 255 characters (`query/system_facts.py`); the web page shows it as text. The device's one extra read is one query. E.46's reason words (`REASON_WORDS`) move to `query/labels.py`, so the summary and the Hardware part share them. The web pages' missing values keep the space before their reason ("— (left blank)"): Svelte dropped it at the start of the reason's element, as E.50 #16 found elsewhere (`ReadingText.svelte`).

**The record** (#23 to #25; QG-012, E.50 #20, #21, #25 and #27; the Architect's answer of 2026-12-20, "Add rows next round"). It adds no bound.

23. **Each requirement has a row** (builds E.50 #27's last item). The 42 requirement IDs that `docs/traceability.md` named nowhere each have a row, judged by E.50 #20 and #25 at this round's base. SEC-017's row comes with this round's licence check and SBOM. The other 41 IDs have 30 new rows, and SCALE-003 and ICMP-009 joined existing rows (#25). As this round joined them, they read: 20 `Implemented`; 3 `Verified` (SEC-004 by the package test, MPOL-004 and MPOL-007 by the two-position test, both on the release package of 2026-12-20); 4 `In progress`; 2 `Deferred`; and 12 `Deferred-approved`. The 4 `In progress` are ARCH-003 (the all-in-one Lite mode), CONF-010 (a reload's structured diff and refusal), API-003 (a reader for other tools) and SVC-008 (BAK-T02 and two restore runbooks). MPOL-005 reads `Implemented` with this round's time-sync check (#2). The 2 `Deferred` are SEC-008 and SCALE-004 (#25). *Amended by E.55:* ARCH-003, API-003, SEC-008 and SCALE-004 are deferred since, with his word (#19), and CONF-010, SVC-008 and SEC-017 are built (#1 to #14). Each ID not built in full went to the Architect with what is missing and a proposal: the four, the two, the 12 deferred whole, and six built but for a deferred part (PROD-005, SCALE-002, CONF-002, STORE-001, STORE-002 and OBS-008). SEC-017 reads `In progress` too (#13).
24. **How a broad requirement, a scope statement and a requirement for room are judged** (extends E.50 #20). A broad requirement, such as PROD-001, PROD-004 or CONF-001, reads `Implemented` when each row that it names is built or approved. Its row names those rows and adds no test of its own. A scope statement, such as PROD-002 and PROD-003, asks for an absence, which no test can show. It is judged by the document that states the boundary (`docs/features.md`, "Out of scope") and by a `git grep` of `src/` at the commit judged, as E.50 #20 lets the release guide stand in for VER-004's test. A requirement that only asks the design to leave room, such as SEC-007, is judged by the code's boundary, the tests of that boundary and a search. **Why:** a row that copied the evidence of twenty other rows would go stale with each of them, and a test that searches for features vakr does not have tests only the search.
25. **One piece of evidence has one row** (extends E.50 #25's "How a row reads"). An ID whose evidence is another row's joins that row's requirement cell: SCALE-003 joins SCHED-013 (one queue and one pool), and ICMP-009 joins the 12.6 latency smoke row. Requirements deferred or built together share a row: PROD-002/003, ADAPT-002..007, and API-010, DASH-008, DASH-009 and SEC-014 (public dashboards). STORE-001 and STORE-002 read `Implemented`, as E.50 #25 says of the IDs with no row: SQLite for the Compact profile is built, and the PostgreSQL, ClickHouse and TimescaleDB adapters are deferred. SEC-008 reads `Deferred`, not `Deferred-approved`: its roles come with the PostgreSQL adapters that 27.4 defers, but E.50 #25 does not name it, so his word decides. SCALE-004 is in the same place: it asks for SCHED-015's cost model, which E.50 #25 defers, but E.50 #25 does not name it, so it has its own row and reads `Deferred` until his word. *Amended by E.55 #19*: both read `Deferred-approved`.

### E.53 Themes of the web UI

This round's decisions: where the themes come from (#1), the menu and the choice (#2 to #5), what a theme may change (#6 and #7), the build and its checks (#8 and #9), and the limits (#10). They build UI-018 and ADR-035 decision 22. Every new setting and bound is a row of this table; the round adds no configuration key and changes nothing on the server.

| Setting or bound | Value | Why or notes |
|---|---|---|
| Themes | Seven: Light, Dark, America, Energy, Federal, Military, Texas | The set that vakr shares with other tools (#1) |
| Look of a person who has chosen none | Match system: Light, or Dark where the device asks for dark | The owner's choice of 2026-12-21; vakr followed the device before too (#4) |
| `vakr.theme` in the browser's local storage | One theme's name, or `system` | The only thing kept. No cookie, no request, nothing in the database (#3) |
| The theme files (`web/static/themes/`) | Seven files, 63 KB, with `SHA256SUMS` and `SOURCE` | A copy that nobody edits (#1) |
| What they add to the first load, gzip | 3.0 KiB of script and 10.6 KiB of CSS | Counted in the budgets of E.31 (#8) |
| Cache header of the theme files | `no-cache` with an `ETag` | Their names stay when they change, so a browser asks each time (#8) |
| Contrast of words / of edges, marks and graph lines | 4.5 to 1 / 3 to 1, in every theme | WCAG 2.2, 1.4.3 and 1.4.11 (#9). A graph's line is measured against the page and a box, not against a marker's band |

1. **The themes are a pinned copy** (the owner, 2026-12-21). They come from `texas2step-themes`, which other tools of the owner use too, so one change there reaches each tool at its next copy. `web/static/themes/` holds the files whole and unchanged: the colours (`themes.css`), the parts and controls (`theme-parts.css`, `theme-controls.css`), two pictures, the menu (`theme.js`) and its types. `SOURCE` names the version and the commit. A test compares each file with `SHA256SUMS`, so a change made here fails `make check`. **Why a copy and no package:** the browser loads nothing from elsewhere (UI-012), and plain CSS and one script serve tools that share no framework. ESLint, Prettier, the version check and the line count leave the copy out.
2. **The menu is one button.** `<theme-menu>` is an element of `theme.js`. It stands last in the navigation bar, and in the top right corner of the sign-in page and of `/kiosk/setup` (`ThemeCorner.svelte`), where it takes no room from the page. Its accessible name says what is chosen ("Theme: Texas"). It offers Match system and the seven themes as a menu of choices: the arrow keys, Home and End move, Enter chooses, Escape closes.
3. **The choice stays in the browser** (the owner, 2026-12-21). Local storage keeps it under `vakr.theme`. It follows the browser, not the account: another browser has its own, and signing out leaves it. Another open tab changes with it. Where the browser blocks storage, no choice could be kept, so the button is not shown and the page follows the device (the owner, 2026-12-22). **Why no cookie and no field of the account:** a look is no secret and no setting of the monitor, and the server would gain a write, a migration and an audit question for it.
4. **With no choice, the page follows the device,** and changes when the device does.
5. **The theme is there before the first paint.** `theme.js` is a plain script in the head, before the body, and it sets the theme on `<html>` at once. So a person never sees the page flash from one look to another. It is a file of vakr's own origin, so the policy needs no new hash (ADR-035 #13).
6. **A theme never changes a meaning.** Red, amber, green and gray keep the meanings of 12.8 in every theme, each with its icon and words. Inbound stays a solid line and outbound a dashed one. No page gains, loses or moves a value. A heading keeps its letters in every theme, for it is often a name, such as `Gi0/0/1`.
7. **A graph draws again when the theme changes.** Graphs are drawn on a canvas, which keeps the colours it was drawn with. Each one listens for the shared `themechange` event, reads the colours again and draws, with its range and its cursor as they were, and with the lines that a person switched off in its legend still off. It asks the API for nothing. The words on a graph take an ink colour and never a line's: `ink-secondary` where a marker's band may be behind them. A graph's drawing has the colour of what is behind it, the state timeline too, so a saved picture can be read. The event also comes when the device changes, another tab chooses, or the page is printed: a page prints in Light.
8. **The first load counts the theme files.** `csp-manifest.js` counted the stylesheets and modules that the page names. It now counts a script that the head names too, so the budget holds all that loads before the app runs.
9. **The contrast is checked twice.** `web/scripts/themes.test.js` holds the pairs of colours that vakr uses and measures each in all seven themes. It also reads vakr's own styles: a rule fails that colours words or an edge with a colour that no pair names, or that writes a colour out. axe checks the main pages in all seven themes (`a11y.spec.ts`, `themes-a11y.spec.ts`).
10. **A kiosk display has no menu** but at its setup. Nobody stands at a wall display, and a stray tap must not change it (E.31 #14). The display follows its device until someone opens `/kiosk/setup` on it and chooses; the choice then stays with that browser, and a new token does not change it.

**Not built:** a theme for an account or for everyone, a theme in a kiosk address, and themes of a site's own. Each would be a new decision.

### E.54 Small faults of the pages

This round mends places where a page said something that was not so, or left something out. No page changes its layout. The round adds no setting, no bound and no configuration key.

1. **A field that a file manages is no problem** (META-008, UI-011). On the edit page of a record that `inventory.toml` manages, the note of each field says "Managed by inventory.toml." in the plain style of a note. It read "Problem: Managed by inventory.toml." in the colour of an error, though nothing was wrong. "Problem:" and the colour now stand for a real problem alone. This holds for devices, sites, regions and an interface's annotation.
2. **The Admin page says what is true now** (DISC-003, META-008). It names the button as the button reads, **Discover now**; it said "Rediscover now". It says that devices, sites, regions and interfaces are edited on their pages, except what the file or hirdir manages. It said that such editing was not in this release, which stopped being true with E.37. Accounts, the inventory file and the configuration are still managed on the node, and the page still says so.
3. **The summary of a refused save says "Correct the marked fields."** (UI-011). It said "Correct the fields marked below.", but it stands under the fields, above the buttons. The new words are true wherever it stands.
4. **Use over the capacity has a mark and words** (RATE-008, UI-011, WEB-T09). A row whose use is over 100% in a direction shows **▲ Over capacity**, in amber, once for the row. It read "150.7%" in the same plain style as "15.1%". The mark is on the interface lists, the interface's page, the WAN circuits, the utilization rankings (by their p95) and a dashboard's pinned interfaces, on kiosk displays too.
   - **No threshold is set.** 100% is no choice: it is the capacity that the page itself divides by and names (E.41). A mark below it, such as "nearly full", would need a threshold, which would be a new decision.
   - **It is a view and no finding.** It changes no device state and sets no quality flag: only what the port can carry judges a sample (E.41 #14, RATE-T10). Use that is not known has no mark.
   - **Where it stands.** It has a line of its own, under the use where that column has the room, and under the capacity in the interface lists and the rankings. So no table is wider than before.
5. **A value above 0 never reads as 0** (DASH-004, 12.5). The errors per million packets in the rankings keep their decimals while they are small, such as 0.95 or 0.04, and read "under 0.01" below that. They were rounded to a whole number, so 18 errors stood beside "0". The API's texts had the same fault: a rate that rounds to 0 now reads "under 1 pps" or "under 1 b/s", in the web UI, `vakr status` and `vakr tui`. A plain "0" is a measured zero. A utilization keeps its fixed decimals, such as "0.0%", which show how exact it is.
6. **A search hit says which field matched, in the pages' words** (12.1, UI-017). A hit says "matched alias", "matched description", "matched name", "matched poll address" or "matched UUID". It showed the API's names, such as "matched if_alias". The API keeps its names. **A UUID matches only when it is typed whole** (amends 12.1 and E.28's substring rule): a letter or two found records by an ID that the hit does not show. A whole UUID, from a log or an API answer, still finds its record.
7. **The Overview's quick filters offer nothing that is retired** (UI-009, META-014). A retired site, region or circuit gives no choice: its link opened a list with nothing in it. The carriers and the count of WAN circuits come from the interfaces that a list shows with no filter, so the count is the WAN page's own. The Region and Site boxes of the lists still offer retired places, marked "(retired)", as E.37 #18 says: a list can include retired records, and the quick filters cannot.
8. **The dots of a graph take the page's colour** (UI-018, WEB-T12). A graph with few points marks each with a dot, and uPlot fills a dot with white unless it is told otherwise. In a dark theme a white spot stood out from the line. The dot is now filled with the colour behind the graph, and its edge keeps the colour of the line. This holds in every theme and for every uPlot graph.

**Not built:** the mark of #4 in `vakr status` and `vakr tui`, and a mark for use that is near the capacity. Each would be a new decision. The owner confirmed the amber mark of #4, on the web pages alone, on 2026-12-22.

### E.55 Reloads, poll IDs, restores, the runtime's libraries, and small faults

This round builds what was left of CONF-010, SVC-006, SVC-008 and SEC-017, defers four more requirements with the owner's word (#19), and mends the faults found on the way. It adds no migration and no option. The decisions: reloads and poll IDs (#1 to #7), restores (#8 to #11), the runtime's libraries (#12 to #15), small faults and the deferrals (#16 to #21), and two faults found while the parts were joined (#22 and #23).

**Reloads and poll IDs** (#1 to #7; CONF-010, SVC-006, LOG-T01, DISC-002, RET-009; builds what E.52 #1 and #11 left open).

| Bound | Value | Why |
|---|---|---|
| The `collector.reloaded` line | No bound of its own; the option catalog bounds it | With each of the 88 options in it, it holds 2,095 characters at most. journald takes 48 KiB in a line. A test fails at 4,096 characters (#2) |

1. **A reload names each changed option, and what became of it** (CONF-010; builds the structured diff). The line `collector.reloaded` reads "configuration reloaded; applied: icmp.probes; needs a restart: scheduler.workers". "applied" lists the changed `live` options, "needs a restart" the `restart` ones, both in catalog order. The line holds keys and never a value, because a value may name an address or a proxy. A reload that changed nothing says "no option changed". One function, `changed_options` in `vakr.config.project`, gives each changed option with its reload class. The reload and `vakr config edit` both use it. `policies.toml` holds rules and no options, so its change has its own audit record (E.52 #3). **An invalid rule refuses the whole reload** (CFG-003, CONF-003; the owner, 2026-12-22): the options and the rules change together or not at all. Before, the other options applied, and only the rules and the keywords stayed. The line `collector.reload_refused` names the file, the line and the problem, as a refused start does, and it lists five problems at most. The event `collector.reload_inventory_failed` is gone. Reloads run in turn: of two that come close together, the later one reads the files last, and its values stay.
2. **The line has no bound of its own.** The table above says why. A cut line would hide the option that a person looks for.
3. **The reload class `restart` is the refusal of a destructive change** (CONF-010). Each of the 37 `live` options was read on 2026-12-22, down to the code that uses it. None deletes or shortens stored data on a reload. The options that do decide what is kept, or whose copy is taken, are all `restart`: the `[telemetry]`, `[spool]`, `[lifecycle]` and `[node]` tables. The two that come nearest stay `live`: `inventory.file` and `inventory.source.apply` choose what the next `vakr inventory` command plans, the collector reads neither, and a plan has its own checks (CFG-010, META-022). So the explicit act that CONF-010 asks for is the restart. **Why not a refusal of the whole reload:** the other changes of the same file are sound, and the log names what waits. A test lists the reviewed `live` options by name. It fails on a new one until a person has made the same check.
4. **A `restart` option keeps its running value until the restart** (CONF-010, CONF-003, MPOS-003; a fault found by #3's check). The reload put the whole candidate in force, and only the log said that some options wait. Three things followed. A peer whose `node.primary_url` changed went to the new primary for its metadata within a minute, before any restart. After `vakr node promote --no-restart`, a reload made that pull fail with an error that nothing caught, so the collector stopped and started again. And the second reload no longer named an option that still waited. Now the configuration in force is the candidate's `live` options with the running `restart` options (`in_force` in `reload.py`). Each reload names every option that still waits. An option that is set back to its running value is no longer named.
5. **Each `live` option takes effect at the reload** (CONF-010; two faults found by the same check). A test changes each `live` option that the collector polls and discovers with, and fails when the settings stay the same.
   - `snmp.rediscovery_interval` counted only after each device's next discovery, which could be 30 days away (DISC-002). A changed interval, the device's own or the default, now puts the device on the grid of its new interval at once (rule 4 of `discovery_due`). **Why the grid and not one interval from now:** all devices would come due in the same second. This amends E.27's "one full interval later" for a device whose own interval changes. A device whose discoveries fail keeps the time of its next try.
   - `polling.default_interval` gives the rollup job the expected samples of a device with no recent poll record (RET-009). The job read it at the start only. It now reads the value in force.
6. **A line about one poll names the poll** (SVC-006, 17.9; extends E.52 #1, and builds what E.50 #27 left out). The line reads "<3>[collector.step_failed] vakr.collector: poll UUID: message". The code gives `poll_id` in the record's `extra`, and `JournalFormatter` prints it, so the place and the form are the same in each line. **Why before the message:** a traceback can be long, and journald splits a line that is too long, so an ID at its end could stand in another entry. Three lines carry it: `collector.step_failed`, `collector.sample_dropped` and `collector.bad_observation`. The stored poll and its results carry the same UUID (`poll_id`). No program in the repository reads the text of these lines. A search for an event ID finds them as before.
7. **The other lines carry no poll ID**, because none is about one poll. `collector.faults` counts the failures of a whole health period, up to thousands of polls, so it names devices. `collector.spool_refused` is about a batch of many polls. `collector.icmp_refused` is about the host. A `discovery.` line is about a discovery, which is not a poll. The `snmp.` lines come from the SNMP adapter, which discovery and `vakr snmp` use too, and which knows no poll. LOG-T01 checks the three lines and the summary: the poll ID in its place, no ID in the summary, and no credential in any line.

**Restores** (#8 to #11; SVC-008, STATE-002, BAK-T02). No new command, setting or bound.

8. **BAK-T02 reads a restored telemetry backup back by value** (SVC-008, STATE-002; builds what #6 of E.52 left). The test writes three hours of interface samples from two collectors, a device's ICMP, SNMP and poll records, and rollups, one of them empty. It backs the live file up with `vakr db backup`'s function, while rows are in day tables and in staging. The live file keeps its WAL, as on a host that was cut off. The test restores the copy by the steps of the database guide, which BAK-T01 now shares; it fails if the old WAL stays beside the restored file. Through the adapter, each native observation and each bucket then equals the one written, and 20 minutes without samples read as no value, never zero. **Current state has nothing to build:** it has no table (ADR-021), so the test proves that the restored rows give the same state as before, with the age of the evidence, and that the state follows the next rows. The ranking projection has tables: its first pass forgets them and builds them again, and each ranking equals one computed from the samples.
9. **The guide has a runbook for a clean installation** (SVC-008). A metadata backup holds the inventory, the accounts and the collector's record. It does not hold `/etc/vakr` with its secrets, telemetry, the spool, or hirdir's last bundle, so the guide lists each and says where it comes from. The runbook also says what a new host changes: the old host must not start vakr again, the configuration may name the old host's address, and the devices' access lists must permit the new one. It asks for a copy of `/etc/vakr` and a list of the devices' UUIDs beside each backup. **Why no new command** that packs all of it: `tar` does it in one line, the secrets need stronger protection than the inventory, and self-update's archive already holds both for a host that updates itself.
10. **A restored collector keeps its UUID by its name** (MPOL-006, SVC-008). With no `identity.json`, a collector takes the UUID that `scheduler.collector_name` has in the metadata; by default that name is the host's short name. A new host often has another name. The collector then starts, reports no fault, and registers a second collector. The old data stays with the first one: the traffic graphs, which show this host's collector, begin again, and the views show a position that no longer reports. A later change of the name does not help, because `identity.json` wins over the name. So the runbook compares the names and looks for that file **before** the first start, and says how to go back after a wrong one. vakr's rule does not change: it cannot tell a restored host from a second position. Only the message of a refused start does (#22).
11. **The guide says how to check a restore, with commands that exist** (SVC-008). Each check has its command and its good output, for the metadata and for telemetry. `vakr acceptance gaps` shows that the history is back, because it names each stretch without data and its cause. On a new host that cause is `host_restarted`, because the kernel's boot ID differs (E.45 #40). Both runbooks were typed once, as written, by an account with `sudo`, in systemd containers with release packages (2026-12-22): a restore in place, a move to a clean host with another name, the way back from a wrong name, and a move to a newer release that migrates the backup. The runbook for a clean host was then walked a second time in its final form, with a boot ID of its own and a pull of a sample bundle from hirdir. Not walked: two positions, and a telemetry file of production size. **The older restore steps failed that way:** `cd /var/lib/vakr` and `vakr db status --database` are refused to an account outside the `vakr` group. The steps now use `sudo` and whole paths, and no error is hidden.

**The runtime's libraries** (#12 to #15; SEC-017, QG-008). They add no bound.

12. **The SBOM lists the runtime** (SEC-017; amends E.52 #13). `vakr-sbom.cdx.json` now holds CPython and each library linked into it. The release depends on CPython, and CPython on the others.
    - **The interpreter names them.** With `--runtime`, `tools/sbom build` asks the interpreter that runs it, which in the package build is the packaged one. Python records the linker flags of each module it was built with; these name the libraries, and the modules state the versions. So neither list is kept by hand.
    - **With a version:** CPython, OpenSSL, SQLite, zlib, expat, mpdecimal, ncurses and zstd.
    - **By name, with no version** (the owner, 2026-12-22, for xz, bzip2 and libffi): these state none. The same holds for libedit, which `readline` links. `/opt/vakr/python/BUILD` names the python-build-standalone release, whose `pythonbuild/downloads.json` has the version of each.
    - **Three parts that vakr never uses are no longer in the package** (the owner, 2026-12-22): `_dbm`, which holds Berkeley DB, `_uuid`, which holds libuuid, and `ensurepip`, which holds a copy of pip. The archive of python-build-standalone brings them. The build step `install_python` now removes them, as it removes Tk and the pip of the base interpreter. vakr imports none of the three. Python's `uuid` works without `_uuid`, and the virtual environment is made without pip. The build stops when a part is not where it was, and the licence table (#14) stops it when one comes back.
    - **The build stops**, with the name, when a new Python links a library that the tool does not know. It also stops when a library no longer states its version, or when another project stands in for it, such as LibreSSL or zlib-ng. The scanner would otherwise look for the wrong one.
    - **Left out:** Tcl/Tk and the X11 libraries, which the package build removes (the tool lists Tcl and Tk where an interpreter has them); the C library, which is the host's; code copied into CPython's own source, such as mimalloc and HACL*, which goes by CPython's version; and what a wheel holds inside, such as cryptography's own OpenSSL: the entry of the wheel stands for it. The build tools stay in the release notes' versions table (VER-007).
13. **A scanner can match each part** (SEC-017). Each has a package URL, such as `pkg:generic/openssl@<version>`. Scanners match a library that no package manager installed by its CPE, so each part with a version also has the one that the National Vulnerability Database (NVD) files the project under. NVD has none for mpdecimal.
    - **A part with no version has no CPE,** because a scanner reads such a CPE as every version there ever was.
    - **CPython has the type `application`.** grype passes over a component of CycloneDX's `platform` type.
    - **Tested** on 2026-12-22 with grype 0.124.0 with no network, on a copy of a test package's SBOM with old versions in it. It recognized all seven parts that have a CPE.
    - **vakr publishes versions, and not the flaws of other projects** (the owner, 2026-12-22). The SBOM and the versions table of the release notes say what ships, and each release takes the newest of everything (ADR-036). A flaw of another project belongs in the release notes only where vakr tracks it as critical.
14. **The runtime's licences have a table of their own** (QG-008; the owner, 2026-12-22; amends E.52 #12). The `runtime` table of `packaging/licenses.json` gives each part's SPDX licence, read in the project's own files for the version that ships. It widens neither `shipped` nor `tools`: both checks still refuse a Python or npm package under Zlib, for example. The build stops, with the name, on a part with no entry, on an entry for a part the interpreter does not state, and on a part that `packaging/copyright` does not name. `make licenses` checks the last of these on every change.
    - **CPython is Python-2.0.1**, not PSF-2.0: its `LICENSE` is the whole stack of licences that this ID stands for.
    - **ncurses is X11-distribute-modifications-variant**, not X11: its text allows to "distribute with modifications".
    - **Files under another licence count** when their code is in the shipped modules. So libedit is BSD-3-Clause AND BSD-2-Clause AND ISC, and zstd is (BSD-3-Clause OR GPL-2.0-only) AND MIT, for its `divsufsort.c`.
15. **`packaging/copyright` holds the notices of the runtime's libraries** (QG-008). It names each with its licence and its copyright holders, and it holds the licence texts. It said that each was "under its own permissive license as documented by that project", and named ten of the 11. The package held no text of theirs, though most of these licences ask that a binary copy carries it.

**Small faults and the deferrals** (#16 to #21). One bound: the panel shows 10 names before the list folds (#16).

16. **A bulk panel stays when its change empties the list** (META-006, META-009, META-013, UI-011, UI-014). On **Devices** and **Interfaces** the panel stood inside the list's `PageStatus`, which shows no content for an empty list. So the panel and its message vanished with the last row: after a change of the only device shown, or after tagging the last interfaces not yet classified. A selection also went out of sight when a filter matched nothing. The panel now stands above the list. It shows while the list has rows, and from the first selection until the reader leaves the page. An empty list where nobody selected anything shows no panel, as before. The panel of a device's interfaces stood outside its lists already. Three more points follow, because a panel can now act on an empty list:
   - **The panel names each selected row that the list does not show.** A count alone let a reader retire a device that no part of the page named. Up to 10 names show at once, about one line. A longer list folds, and its count shows, so that a selection of 500 does not push the list off the screen. The panel that changes the tiers on a device's page does the same.
   - **"Yes, retire" stands for the selection it asked about.** It outlived **Clear selection**, read "Yes, retire 0 device(s)", and then stood for the next devices ticked. A changed selection is now asked about again.
   - **A page that loses its last row gives way to the page before it.** The page then said that nothing matched, though other pages had rows, and an empty list has no pager to go back with. This holds for the devices, the interfaces, a device's other and Ignored interfaces, and the identity reviews (`CursorTrail.leaveEmpty`). The step back waits for the newest answer. Otherwise a page that has rows again could not be opened: its last answer in the browser was empty, so **Next** led straight back.
17. **An answer on a kept-open connection no longer waits about 40 ms** (16.3). `open_tcp` now makes the API's TCP listener with the protocol `IPPROTO_TCP`. asyncio sets `TCP_NODELAY` on a connection that it accepts only when the listener's protocol number is that one, and the listener had 0. An answer leaves as a head and then a body, so without the option the kernel held the body back until the client acknowledged the head. **Measured** on loopback, 20 requests for `/api/v1/health/live` on one connection: over IPv4 the median went from 42.0 ms to 0.5 ms, and the highest from 43.0 ms to 3.6 ms; over IPv6, from 42.0 ms to 0.5 ms, and from 43.1 ms to 1.6 ms. **Why the protocol and not the option:** it is one argument, the same for IPv4 and IPv6, and asyncio then does what it does for its own listeners. The option on the listener would count on Linux to copy it to each connection. The Unix socket has no such wait.
18. **The device page shows the system group once** (DISC-004, 12.4; amends E.46 #44). The owner's answer of 2026-12-22: the Summary keeps it, because a reader sees it first, and the Hardware part loses its **System** list, with the second list of labels. The API does not change: `HardwareView.system` stays. `vakr device hardware` prints it, and it holds each value as stored, up to 1,024 characters, where the Summary cuts at 255 (E.52 #22). No read goes away either: the hardware view needs the `system` set for the vendor and the model that vakr recognizes (E.47), and the Summary reads it with the device.
19. **Four more requirements are deferred past the MVP** (SCALE-004, SEC-008, ARCH-003, API-003; extends E.50 #25, amends E.52 #23 and #25). The owner's answer of 2026-12-22: defer all four. Each row reads `Deferred-approved`:
   - **SCALE-004:** work assigned by estimated cost. It needs SCHED-015's cost model, which E.50 #25 defers. SCHED-T11 comes with it.
   - **SEC-008:** separate database roles. SQLite has none; they come with the PostgreSQL adapters that 27.4 defers, and DB-013 with them.
   - **ARCH-003:** the all-in-one Lite mode, with the Lite profile's 24-hour retention. The separated service mode is built.
   - **API-003:** a reader of its own for other tools, a read-only token apart from kiosk tokens (3.2, ADR-037 decision 5), with API-T08. Decision 5 put it first; it now waits. Until then, another tool reads the API with a viewer account, which reads everything and changes nothing (PROD-004; the owner, 2026-12-22; amends ADR-037 decision 5).

   ARCH-003 and API-003 are built in part, but each asks for the very part that is missing. So the row is deferred whole, as POLICY-004's is.
20. **A refused tag says which box and why** (META-013, UI-011). **Tag selected interfaces** said "Correct the marked fields." when the API refused a tag name, and it marks no field. A name with a space, or one tag in both boxes, so gave no reason. The notice now names the box and gives the API's reason, such as "Tags to add: 'wan edge': use 1-64 letters, digits, '.', '_', ':' or '-'."
21. **A change to many interfaces keeps the keyboard's place** (UI-011, WEB-T08). **Apply**, **Save order**, **Clear selection** and **Undo changes** are disabled once nothing is left to change, and the browser then moved the focus from the pressed button to the top of the page. The focus now goes to the outcome, the refusal or the count, as it does for a change to many devices. This holds for the tags on **Interfaces**, for the tiers and the order on a device's page, and for **Clear selection** on **Devices**. The screen reader now hears the reason of a refused tier too; it heard "Correct the marked fields."

**Found while the parts were joined** (#22 and #23). They add no bound.

22. **A refused identity names the way back after a restore** (MPOL-006, SVC-008). A collector refuses to start when `identity.json` holds one UUID and the metadata has its name under another. The message said "remove one of them or set another scheduler.collector_name". After a restore, another name is the wrong cure: the collector then registers as a new one, and the old data stays with the first. The message now names the cure for a restored node first: move `collector/identity.json` out of the state directory. The other cause is two nodes with one name, and there the cure is another name. The collector guide has both, and says not to move the file in the second case, because two collectors would then write with one UUID.
23. **The notice after a purge names a command that exists** (PKG-005). `apt purge vakr` said to run `vakr data purge` before removing vakr. That command is deferred (E.50 #25), and the package is gone when the notice shows. The notice now gives `sudo rm -r /var/lib/vakr`, and so does the installation guide.

### E.56 States of ports, devices that went down, and the operator's notes

This round makes a lost link readable in one word, says when a device or a port went down and came back, and lets an operator write the notes. The decisions: the state of a port (#1 to #7), down and back (#8 to #12), what a poll's record says (#13 and #14), the operator's notes (#15 to #17), and the order of interfaces (#18). It adds no option.

| Setting or bound | Value | Why |
|---|---|---|
| A watched port is down and its last traffic is at most this old: `error` (red) | 1 h | People feel it now (#2) |
| At most this old: `warning` (orange) | 24 h | The owner's number, 2026-12-24 (#2) |
| At most this old: `attention` (amber) | `lifecycle.stale_after`, 10 days | The age at which E.6 calls a port stale (#2) |
| Older, or no sample of that time shows traffic: `neutral` (gray) | No bound | Nobody uses the port (#2) |
| How far back the last traffic of a port is looked for | `lifecycle.stale_after` | Older traffic changes no color (#6) |
| Body of a change of the order | 128 KiB, or `api.max_body_bytes` where that is more | 1,000 numbers with the 1,000 seen are 98 KB at most (#18) |
| Window of the feeds "down and back" | 24 h | As for telemetry loss (E.28) and rediscoveries (E.32) (#8, #10) |
| Rows of each feed on the overview | `EVENTS_SHOWN` of E.28, with the total | One bound for every feed |
| Ports or devices that one read names | 100,000 (E.64 #1) | Every interface that one index holds (E.29) (#12) |

**The state of a port** (#1 to #7; UI-011, UI-014, 12.5).

1. **One word tells the state of a port:** Up, Down, Admin down, or Unknown. `ifAdminStatus` and `ifOperStatus` make a pair such as `up/down`, and a reader had to work out which half a person had set. "Admin down" is a port that a person shut (admin `down` or `testing`). "Down" is a port that lost its link: admin `up`, and oper anything but `up` or `unknown`. An `unknown` or missing status proves nothing (E.6), so it reads Unknown. The pair stays in its own field, as before.
2. **The level says how much a lost link matters,** by when the port last carried traffic; the table above has the ages. An Up port is `good`, an Admin down port and an Unknown port are `neutral`. The level is never shown without the word (UI-011).
3. **Only a watched port gets a level when it is down:** High priority, Primary, sticky, or a WAN circuit, by a mark or by its description. Another port that is down or admin down has the level `none`: plain text and no color, for it is no concern (the owner, 2026-12-24).
4. **The newer of two readings counts:** the newest traffic sample, which only an up/up port gets (E.27 #7), and the newest status record of Stage 1 (E.35). A sample counts while it is fresh (E.3). A status record is written only when the state changes, so it holds for as long as the device answers SNMP. **A device that gives no answer makes its ports Unknown, never Down** (invariant 2), and so does a device in the Ping state, a disabled one, an Ignored or retired port, a port that the last discovery did not find, and telemetry that cannot be read. `reason` says which. **When the collector itself is in trouble, or stopped, the reason names the collector and not the device** (OBS-003), as the device's row does.
5. **"Since" is the start of the port's unbroken time not up,** the `inactive_since` of its lifecycle (E.6), else the time of the status record that a change made. A collector's first record after a start proves no change, so it gives no time, and neither does a lifecycle that starts with that very record: the port went down while nobody looked. A port that is down and then shut keeps the time at which it stopped being up.
6. **"Last traffic" is the newest stored sample that counted more than 0 octets in or out** since the sample before it. The octets are counters, so the rate that was derived from two of them says it. Any collector may have taken it, for the port is the same one. The search goes back `lifecycle.stale_after` and no further, because the color is gray after that anyway. Where no sample of that time shows traffic, the time is not known, and `reason` says so; it is never guessed. For a port that is up, the newest sample alone is looked at.
7. **The API sends the words,** as `link` in `current` of each interface row: `{word, level, since, last_traffic_at, reason}`. `vakr status` and `vakr tui` show the same words, with the pair in brackets when a port is not up ("last read up/up" for one that is Unknown), how long it is down, and how long ago its last traffic was.

**Down and back** (#8 to #12; 12.2 widget 7, UI-008, MPOS-007).

8. **The overview says which devices went down and came back** in the last 24 hours, in the feed `device_state`. It is derived from the stored ping results, so no new record is needed and the past day is there after an update.
9. **Two collectors are never merged into a false outage** (MPOS-007). A device went down at the moment when every collector that knew something of it had lost it, and it came back when the first of them reached it again. A poll that a collector could not make, or made while it was in trouble, says nothing of the device. A collector that has given no reading for longer than the freshness threshold (E.3, at the interval that its polls used) knows nothing, so it neither confirms an outage nor hides one.
   - **One loss does not speak for all.** After a time without readings, the first to speak may be the one with the trouble: a collector without its uplink, or the pings of a device that answers SNMP alone. So losses count only when every source has spoken, or one threshold after the first of them did. One answer always proves that the device is up. The last answer going stale takes a device down only if another source loses a poll after that. The results are read from one threshold before the 24 hours, so the start of the window makes no event.
   - **What nobody saw has no time.** A device that changed while no collector had a reading is "found down after a time without readings", or "found up again". The row's time is when it was found, and no length is given.
   - **A planned maintenance gives no event:** neither the outage in it nor the return from that outage. A device that is still down at its first reading after the maintenance is told then: "still down after a maintenance". One that was down before the maintenance, and was told, is also told when it comes back in it. A disabled or retired device gives no event, and neither do the ports of a device that is in maintenance, disabled or retired now.
10. **It also says which watched ports went down and came back,** in the feed `link_state`, from the status records. A port that a person shut is named so. A collector's first record after its start says what a port is and not when it became so, so a change that it shows was "found", as in #9. A change recorded in a maintenance is left out, with the return from it. No record says when a maintenance ends, so a port that is still down then gives no event; its page shows it as Down.
11. **`status_since` of a device row says since when a device is Down:** the first loss after the newest answer, at the last of the collectors that call it Down. It reaches back as far as single results are kept (E.10). An outage that began in a maintenance keeps its true start. It is null, "not known", when nobody saw the moment: the first loss came later than one freshness threshold after the last answer, or another collector still got an answer after it and was then stopped. It is also null for a device that never answered in that time, and for every other status. A device's OK can break for one poll, such as a lost probe, so no single stored moment proves since when it is OK. **What proves an answer** follows the device's strategy, as in E.2 row 4: its pings, its SNMP results (`snmp_only`), or either (`snmp_fallback`).
12. **The reads are bounded:** two reads for a page of ports, one for its records and one for the last traffic, and for the devices one for each collector and kind of result, never one for each row. The last traffic is looked for only on ports that are not up or not known, because a port that is up and idle would be read back to the start of the search. A store of 2 days with 100 devices, 1,600 ports and two collectors gave these times on 2026-12-24: 15 ms to find the devices that lost a ping in 24 hours, 8 ms for the status records of every port, and 2 ms for a page of 500 quiet ports. On a store of 30 days the same day, the overview took 0.12 to 0.2 s and a list of 500 ports 0.16 to 0.18 s. The slowest case is a port that was up and idle until just now, because each of its samples is read: 100 such ports took 0.36 s for the 10 days, over two collectors, and 1.1 s for 30 days.

**What a poll's record says** (#13 and #14).

13. **The ping result of a poll in maintenance carries `MAINTENANCE`** (E.2 row 2). Only the poll's own record had the flag, so the 15-minute rollups of the ping results lost it, and a graph of last month could not say that an outage was planned.
14. **"Polls with loss" counts polls** (12.6, RET-008). The answer of the reachability graph gives, for each position, how many polls were measured, how many lost a probe, and how many got no answer. The page counted the steps of its graph, and one step can hold many polls. Single polls are kept for the native period. For a longer window the counts cover the part that is kept, and `counted_from` says from when.

**The operator's notes** (#15 to #17; SEC-006, SEC-018; the owner, 2026-12-24; replaces in part E.49 #11).

15. **`Permission.ANNOTATE`, held by operators and admins:** the comment and the tags of a device and of an interface. Operators learn first that a note is wrong. Viewers and kiosk tokens never hold it. Each change is audited with the operator's name. The operator's permissions are named one by one in `auth/principal.py`, so a permission that is added later goes to admins alone. **A tag can change what vakr polls:** a policy rule may match it, and such a rule can stop or start the traffic polling of an interface, set the tier that the pages show, and choose the object sets that are read (8.4, E.46). A rule's other settings are not applied in the MVP (E.25 #10). The owner asked for the tags, so the right stays, and the users' guide says what it can do.
16. **Every other field of the two routes stays with admins.** A body of an operator that names another field is refused whole with 403, and the answer names the field. `admin_state` of a device stays open to operators (ADR-040), alone or with the notes. The routes that change many records at once keep their roles.
17. **A managed record keeps its rules** (META-008, META-020). `inventory.toml` keeps the comment and the tags of what it manages, for an operator as for an admin. hirdir decides neither, so they are open on its devices.

**The order of interfaces** (#18; LIFE-007; amends E.49 #12).

18. **An order never replaces another person's without a word.** `POST /api/v1/devices/{uuid}/interfaces/order` takes `seen`, the numbers that the page showed. Where a stored number differs, nothing changes, and the answer is 409 `conflict` with each such interface. A caller that leaves `seen` out changes the order as before. This one route takes a body of 128 KiB, so that a full change with every number seen fits (SEC-019).

### E.57 Dropped packets

vakr reads and stores the packets that a port dropped: `ifInDiscards` and `ifOutDiscards` of IF-MIB. A full circuit drops packets without one error, so the error graph stays flat while people suffer (the owner, 2026-12-24). It adds the telemetry migration `0006_interface_discards.sql`, which is additive, and no option. The decisions: reading (#1 to #5), storing (#6 to #11), a partner on the older release (#12), showing (#13 to #16), and the wrap of the error counters (#17).

| Bound | Value | Why |
|---|---|---|
| Objects of one port in Stage 2 | 13, before 11 | Two more 32-bit counters beside the two of errors (#1) |
| Ports in one request | 2 at `snmp.max_varbinds` 30 | 24 or 26 of 30 objects. A port without `ifCounterDiscontinuityTime` had 10 objects and went three to a request (#5) |
| Ports in one read of a ranking's drops | 1 to 100, over at most one day | The rows that a ranking shows, and its longest window (E.28; #15) |

**Reading** (#1 to #5; SNMP-004, SNMP-006, SNMP-010, RATE-002 to RATE-007).

1. **Stage 2 reads both counters beside the errors,** in the same request, for the same ports: those that policy collects and that are up/up. IF-MIB defines them as 32-bit only, as it does the errors. Discovery does not read them.
2. **The rules of the error counters hold for the baseline:** an agent restart, a discontinuity, and the maximum gap. A rate and a delta exist only with a valid baseline. Two rules are the drops' own.
   - **A wrap must fit the line.** A 32-bit counter that went down counts as a wrap only up to the frames that the port can carry in that time, at 84 octets a frame and the 10% tolerance of E.4, and only below 2^31. At 1 Gb/s and 60 s that is about 98 million. The bound of the other counters, one octet a packet, let each step back pass as a wrap on a port above 521 Mb/s, and a reset from 50,000 to 0 then read as 4.29 billion drops. 2^31 holds where the line alone does not, above about 48 Gb/s at 60 s.
   - **A counter that went back refuses its own drops alone,** and never the traffic, the packets, the errors or the other direction. Agents are known to give drop counters that go back while `ifCounterDiscontinuityTime` stays still, and this feature must not cost a WAN port its traffic. The sample stays valid, carries the flag `DISCARDS_DECREASE` (bit 27), and that direction reads "counter went backwards". A counter of any other kind that went back still refuses the whole sample (RATE-003).
3. **"Not supported" is a state of its own.** An agent that answers `noSuchObject` or `noSuchInstance` for a counter does not have it. vakr learns each of the two by itself, as the capabilities `in_discards` and `out_discards` (SNMP-010), and asks again only after `snmp.capability_reprobe_interval`. Each sample of such a port carries the quality flag `IN_DISCARDS_UNSUPPORTED` (bit 25) or `OUT_DISCARDS_UNSUPPORTED` (bit 26), and that direction reads "not supported", never 0. It does not carry `MISSING_FIELDS` for it: nothing went missing, so a device with one counter of the two gets no lasting warning. A timeout is `MISSING_FIELDS`, as for errors.
4. **The three flags speak of drops alone.** They are not in the quality of the device's SNMP observation, or each such device would show a warning for good. The graphs of traffic, packets and errors leave them out of their points, and a series of drops keeps only those of its own counter.
5. **What one poll costs.** It depends on whether the device reports `ifCounterDiscontinuityTime`, because a request never splits a port.

   | Ports that are up/up | With it, requests before and now | Without it, before and now |
   |---|---|---|
   | 10 | 5, 5 | 4, 5 |
   | 40 | 20, 20 | 14, 20 |
   | 170 (the largest stack in the plan) | 85, 85 | 57, 85 |
   | 600 (a stack of eight 48-port switches) | 300, 300 | 200, 300 |

   - **Size:** a request of two ports grows from 452 to 520 bytes and its answer from 570 to 654, with a community of 32 characters. Both stay far below one Ethernet frame. After a `tooBig`, at 15 objects or fewer, each port has requests of its own, as before.
   - **The fleet of the load test** (100 devices, 1,600 ports; nearly all without that object) goes from 600 to 800 requests in Stage 2. `make snmp-load` polls it in 5.2 s, before 4.3 s, against an interval of 60 s (one run of each, on a busy host with 64 CPUs, 2026-12-24).
   - **The default of 30 stays.** An operator who wants three ports in a request sets `snmp.max_varbinds` to 36 or 39.
   - **The spool:** the frame of an interface sample grows by 121 bytes, so the default spool holds about 36 hours of the MVP workload, before 40 (E.24).

**Storing** (#6 to #11; STORE-009, RET-001 to RET-004, E.14).

6. **Six columns, as the errors have:** the two raw counters, the two deltas and the two rates, at the end of `obs_iface`. An older row reads `NULL` there, which every view words as "not measured". **Why columns and not a table of their own:** a second table repeats the key of each row, about 40 bytes, for values that are nearly always 0. The columns cost about 6 bytes a sample for a port that never dropped a packet, and at most about 31 for one that drops in every minute. In a rollup row, 2 bytes and 14. **A node with two positions** then holds about 1.2 GB more, or about 6.5 GB if every port dropped packets all the time. Before, its worst case was about 40.3 GB (27.3, ADR-021 amendment 7). These totals are calculated.
7. **The migration changes the staging table alone, and this release widens each day partition itself.** A new partition template is breaking (E.14 #3) and would need the `manual-update-required` marker. So the template stays. The code that finds or creates a partition of `obs_iface` adds the six columns to it in the same transaction, and marks it in the catalog (`partition_catalog.has_discards`). The partition of the day of the update is widened too, so its drops are kept from the first poll on. Older partitions stay as they are until retention drops them, and read `NULL`. **Measured:** the six columns on a day partition of 2.3 million rows take less than 0.01 s, because SQLite writes no row.
8. **An older release runs on this schema** (E.14). It names each column that it reads and writes, so it never sees the new ones. The release before read, wrote, moved and rolled up a file of this schema on 2026-12-24, and this release then read all of it. **What a rollback loses:** the older release moves the samples in staging to their day table without the new columns, so up to about 17 minutes of drops are gone. The rest of those samples stays. A partition that it creates has no mark, and this release widens it when it next writes there.
9. **Rollups take the two free slots, 7 and 8,** of the packed row (`rollup_codec`), with minimum, mean, p95 and maximum as the errors have. The retention is the errors'. A bucket from before has no such slot, and reads as a gap. The codes stand in a new table, `vocab_code_added`, because a row in an existing table is breaking (E.14 #2). **Recorded:** the payload now holds its eight metrics, and an older release fails on a longer one. **The way out for a ninth metric is a second rollup table** beside `roll_iface`, with the same key: a new table is additive (E.14 #2). The rollups of ICMP have five slots free.
10. **The gap report does not count drops** (MVP-ACC-02, MVP-ACC-10). It goes on judging the six metrics that it judged. A port whose agent has no drop counter is whole, and history from before the update has no gap.
11. **The checkpoint of the baselines keeps its form** (RATE-004). The drops stand beside the six counters under a key of their own. So the first poll after an update, and after a rollback, still has its rates. The drops alone need a second poll.

**A partner on the older release** (#12; MPOS-004, E.13).

12. **It goes on copying.** The older release refuses an envelope with a key that it does not know (E.45 #39). For health reports that stopped one kind of record. For interface samples it would stop the whole copy until the second update. So a node sends the drops only to a partner that asks: `GET /api/v1/replication/observations` takes `discards=true`, and `observations/state` says `"discards": true`, so a node asks only one that knows the parameter (API-004). Without it, the envelope has the older form, with a checksum of its own. **What is lost:** the samples that the older partner copies between the two updates have no drops in its copy, for good. The node that measured them has them. **After a rollback,** the older release cannot read the interface samples that still wait in the spool. A collector that stops cleanly writes its spool out first, so normally none waits. Any that do are set aside and reported as a loss (`undecodable`), and every other record is stored. The release before was run on such a spool on 2026-12-24.

**Showing** (#13 to #16; API-002, API-012, DASH-004, TUI-005).

| Answer | What it gives |
|---|---|
| `GET /api/v1/interfaces/{interface_uuid}/history/errors` | Four series for each position, in this order: `in_errors`, `out_errors`, `in_discards` ("Input drops"), `out_discards` ("Output drops"). A series has `unit`: `null` where the graph's unit holds, and `drop/s` for drops. The graph's unit and divisor are chosen from the errors alone; a series with a `unit` of its own is in that unit as it stands (#14) |
| `GET /api/v1/exports/interfaces/{interface_uuid}/history/errors` | The same four, as rows of their own. The column `unit` of a drop's row says `drop/s` |
| `current` of an interface row | `discards` beside `errors`, of the same form: `text` such as `"0/12"` (in/out since the sample before), `value` the sum, and `reason` when there is none: "not supported", "not measured", or why no delta exists |
| `GET /api/v1/rankings/errors`, the overview and a dashboard | Each row has `in_discards` and `out_discards`, the packets dropped in the window, or `null` without a count. `discards_reason` says why one is missing: "not supported" or "not measured" |
| `GET /api/v1/exports/rankings/errors` | The three as the last columns of the CSV |

13. **Drops are never added to errors,** in no sum, rate, rank or total. They have another cause and another cure: a queue that is full, and not a bad cable.
14. **On a page, the drops have a small graph of their own under the errors,** with the same time axis and the same width. One axis for both made real errors read as 0: beside 2,000 drops a second, 0.05 errors a second were "0.000 kerr/s" (E.54 #5). **A stretch without drops says so in its own words:** "no dropped-packet count was stored for this stretch", or "the device does not report dropped packets". It is in the list of markers, and the graph does not shade it: the stretch before the update is no outage, and the errors above it have data. When a window has no count at all, those words stand in place of the graph.
15. **The ranking of errors keeps its rank** (DASH-004). Only the rows shown get their drops, from one read of their samples, after the ranking is made. So the ranking projection (E.28) does not change. Each direction counts the samples that have its delta, because a device may have one counter of the two. The read takes about 2 ms for 10 ports over 24 hours and 20 ms for 100. When it fails, the ranking stays and a note says why its drops are missing. On a page, the drops are a second line under the errors, so the table keeps its width.
16. **Whatever lists the counters names these too:** `vakr snmp poll`, `vakr collector once`, `vakr status`, `vakr tui` and the simulator. The field kit walks the whole of `ifTable`, so its bundles hold both already. A policy selects ports and names no counter. On the devices, an SNMP view that permits `ifTable` permits both.

**The error counters** (#17; RATE-003, RATE-005; amends E.17 #8).

17. **A wrap of an error counter must fit the line too,** by the rule of #2: at most the frames that the port can carry, at 84 octets each, and below 2^31. Error counters are 32-bit on every port, and their old bound was one octet for each error. So on a port above 521 Mb/s at 60 s, an error counter that went back by any amount read as up to 4.29 billion errors, in the graph and in the ranking. Now it is what it was on a slower port: an unexplained decrease, which refuses the whole sample. **What that costs:** such a port has no traffic, packets or errors for that one poll, where it had a false peak before. **What stays:** a false peak that is already in the rollups stays there until its retention ends.

### E.58 One device and one interface: what stands first

This round puts what a person came for into the first window of a laptop. On the page of one device that is the state, the figures, the ping strips and the delay graph. On the page of one interface it is the state, the figures and the graphs. Every value, control and link that a page had is still on it, in sight or in a part that opens. The round adds no migration and no option.

| Bound | Value | Why |
|---|---|---|
| The windows of a laptop | 1351 × 640 px and 1265 × 640 px | The two laptops that the owner works on. The browser's own bars are taken off (#1) |
| The delay graph of a device, with two collectors | Starts within the first 340 px and ends within the first 600 px | It is what a person opens the page for, so it is whole in the first window (#2) |
| The traffic graph of an interface | Starts within the first 300 px; in the view of three graphs, the use, the errors and the drops under them end within the first 640 px | The same (#10, #15) |
| Steps of colour in the drawing "Colour" | 5, from the lowest to the highest median in the window | A way to draw. It is no threshold, and it says nothing of what is usual (#6) |
| Cells in a row of that drawing | At most 144, each the mean of its medians | A cell stays about 8 px wide, so a person can see it and point at it (#6) |
| How far the cursor looks for a series' own sample | 6 points of the shared time axis | Two collectors poll some seconds apart, so one has no sample at the other's times (#13) |
| The last traffic of a watched port that is down | Red up to 1 h ago, orange up to 24 h, amber up to 10 days, grey beyond or never | E.56 sets the three ages. The API gives the level, and the page draws it (#16) |

1. **A page fits a laptop, and a test proves it** (UI-011, 12.8). At 1351 and 1265 px nothing scrolls sideways, neither the page nor a box in it (rule A). What a person came for stands between named heights of the first window, which is 640 px high (rule B). `laptop.spec.ts` holds a table of pages. It opens each one with every collector well, and again under the notice of a silent collector. A device that is down is a page of its own. A box that may still scroll is named in the table with its reason. The narrow widths of WCAG 1.4.10 stay the work of `narrow.spec.ts`.

**The page of one device** (#2 to #9; UI-003, UI-016, UI-017, 12.4).

2. **The graph stands before the interfaces** (amends UI-016, UI-017 and 12.4). From the top: the name, the state in words and the actions; one line with since when a device is down, the organization, address, site, region, tags and comment; a strip of figures (loss, delay, jitter, SNMP, agent uptime, interfaces up); the range; a ping strip for each collector; the delay graph at full width; the interfaces. UI-017 put the Primary interfaces above the fold, so the delay graph stood below three screens of facts. **Why a line and not a list:** the line holds what tells one device from another. The rest is read now and then. **The heights hold on a bad day too:** the line of facts stays one line whatever its length, and the two notices of the page stand side by side. What does not fit in that line ends in "…", and **All facts** has the whole. The reason under a figure is never cut off, because nobody can read a "…" without a pointer: a long one takes a second line. **A figure says when it is old:** a value from old evidence reads "(stale)", jitter too. The count of interfaces comes from the inventory, so without a fresh SNMP answer it reads "last known".
3. **The rest is in parts that open**, below the interfaces: **About these graphs**, **All facts**, **Hardware**, **Hardware changes**, **Rediscovery** and **Identity reviews**. The line of a closed part says what is in it, such as "1 difference" or "26 facts", so nobody opens one to find nothing. **All facts** is the whole list of the Summary, and it also holds each collector's own verdict and who manages the device. The notes on the graphs stand once, with the table of numbers, the quality markers and the downloads. They stood under each graph. **"None" is an answer:** a part whose read failed says "could not be read", and one whose answer is on its way says "loading". The line of **Hardware** gives the API's reason where the device gave no model, and it says "no difference" only where both sides have a value. **Paper has every part:** the browser opens them for print and closes them again.
4. **Each collector has a ping strip** (ICMP-009, MPOS-008, UI-010). It is a bar on the time axis of the graph under it, with five states: answered, some loss, no answer, maintenance, not measured. Each state has a shape of its own as well as a colour, and a line of words names the last stretch that was not answered. "Not measured" is hatched and is never drawn as "no answer". Maintenance shows where the stored ping record carries that mark. **In a long window a point is a step of many polls,** so the words count the steps and name their length, such as "Lost probes in 3 steps of 10 min". They never say "some loss" there, because one poll of the step may have had no answer at all. The key names the states that the strips show. When two collectors share the line, it has the worst state of each, so that it stays one line.
5. **The delay is one graph with a line for each collector** (MPOS-008; it was one chart for each). Two charts under each other hid the difference between two collectors, and the second one was off the screen. The lines are never joined, and no mean of the two is drawn. A collector with no reading in the window gets one line of words and no empty graph.
6. **A person chooses how the delay is drawn:** **Line**, **Line and range**, or **Colour**. "Line" is the median and the loss. "Line and range" adds the smoke, or in a long window the band between the lowest and the highest median. "Colour" is a row of cells for each collector, with more colour where it is slower. A cell whose polls nobody answered is crossed and reads "no answer", as on the strip above it. Both rows use one scale, whose ends are named in ms. The browser keeps the choice, as it keeps the theme, and nothing is sent to vakr. The first choice is "Line and range", because 12.6 asks for the smoke.
7. **A device that is down says so in words first:** since when, and when it last answered. The page never guesses: with neither time stored it says "not known". A last answer read from a graph with buckets says "about". A window that ended in the past says nothing of the last answer, so the line then leaves it out.
8. **The actions stand beside the name:** **Set state**, **Discover now**, **Edit** and **Open in hirdir**. **Set state** opens the box with the three layers of the state (ADR-040) in its place; a viewer has the same box, named **State**, without the choice, and so has everybody for a retired device. What a discovery does and how the last one ended is in **Rediscovery**. While one waits or runs, and when one ends or is refused, a line under the name says so.
9. **The notices take one line** where they fit: the one of old evidence and the one of a silent collector stand side by side (UI-014). The second alone took three lines, and it pushed the graph out of the window.

**The page of one interface** (#10 to #12; UI-002, 12.5).

10. **The graphs stand before the facts** (amends 12.5). From the top: the device and the name, the port's state, tier and alias; the carrier, the circuit IDs, the tags and the comment; a strip of figures; the range; the graphs. Packets and the state timeline follow. One table then holds the numbers of all the graphs, with the quality markers once and the downloads. A marker names the graphs that have it, and the direction where only one has it. The facts are in parts that open: **Identity and circuit**, **Current values**, **Classification** and **Identity history**. The form opens with **Edit**, on the page, with its version check (DB-003). **Pin** opens the choice of a dashboard.
11. **Two views, with a switch on the page:** **Three graphs** has the traffic at full width, with the use and the errors side by side under it. **One graph** has a switch between traffic and use, and then the errors. The address holds the view, so a link shows what its sender saw. With none in the address, the browser's last choice counts. The browser keeps it apart from the view of the interface list (E.59 #2), which has a "one" of its own.
12. **The largest use in the window is a figure of its own**, with its direction and its time. It comes from the points of the use graph, so in a long window it is the largest mean of a bucket, and the figure says so.

**All graphs** (#13 to #17; UI-010, UI-011, 12.6).

13. **One cursor moves over all the full graphs of a page,** the ping strips and the state timeline with them. The pointer moves it while it is over any of them. The slider under the range sets it, and there it stays, until **Now** or a range that does not hold that moment. The slider's words give the time and the value of every graph at that time, so a person who hears the page gets what the others see. It replaces the slider under each graph. The bar with the range and the slider stays in sight down to the last graph of the page. **Now** gives the keyboard back to the slider. The state timeline holds 7 days at most (E.28), so for an older moment the slider says that it is not in the timeline, and not "no data". A graph card keeps its own slider, because its numbers are its own (E.31 #19).
14. **Colours by meaning** (12.8, UI-018). The delay had the colour of inbound traffic and the loss that of outbound traffic. Now the first collector has `--series-4` and a solid line, the second `--series-3` and a dashed line, and the loss has `--edge-error`. Inbound and outbound keep their colours on every graph of an interface. No series is told by its colour alone.
15. **The dropped packets have a small graph of their own under the errors** (E.57 #14), because a full circuit drops packets without one error. The two share the height of the use beside them, and the times stand once, under the lower one. That height is the one of their keys as well: when an old value has its time beside it and a key takes a second line, the drawings give it up. So the lower graph ends where it did, in the first window of a laptop (#1). The page's cursor marks the same moment in both. The figures have the drops beside the errors, and **Numbers of these graphs** has both. A window with no count of drops says why in one line, and has no empty graph.
16. **The state of a port is the API's `link`:** its word, its level, since when, and when the last traffic passed. The page adds no rule of its own. The pair of admin and oper stands beside the word and never alone. The times and the reason start the line below. **The lists and this page share one source** for the signs, the words and the times (E.59 #6), so a port reads the same everywhere. The page has room for the clock of another day ("since Dec 23 09:18, 25 h"), and it gives an Up port its sign ✔, which a list leaves out.
17. **An operator may open the form of a device or an interface for its comment and its tags alone** (E.56 #15). The rest of the form is not there, because the API refuses it from an operator.
18. **Typed text is not lost without a word** (UI-011, DB-003). A box that closes hides its form and keeps what was typed in it, so **Edit** and **Pin** can be pressed in any order. A page with unsaved text asks before it is left: "Leave this page? What you typed is not saved." This holds for the form of an interface and for the edit page of a device. A reload and a closed tab ask in the browser's own words. Another range or view keeps the page, so it asks nothing. Neither does text that was changed back or saved, the way to the sign-in page, or the page's own step after a retirement.
19. **With no moment marked, a key shows the newest measured values** (UI-010, 12.6, invariants 1 and 2; amends #13). The key showed a dash for a good part of each minute, because the newest step had no sample yet (E.19 now leaves that step out). A value at most one poll interval old stands alone, such as "255 Mbit/s". An older one stands with the time of its sample, "255 Mbit/s at 17:14", or "at 12-23 17:14" on another day. On a page whose heading has the unit, values that are all from one sample have the time once and in front: "At: 17:14, Inbound (east): 255". The time beside each value gave the key of a narrow graph a second line, and the page jumped each time that a poll was a little late. So a gap at the end of a graph never takes the last value away, and a collector that has stopped never looks current. The words of the slider do the same: they begin with "Newest values" and no longer with the time of the last step. The state timeline keeps "no data since", because a state that nobody has read since is not known. The delay in colour says "no answer, 1.36 ms at 16:46". The rule holds for every graph with a key, those of the Health page too, which had dashes until the pointer came. The API gives each series `newest_at`, the time of the sample and not of its bucket, and `interval_seconds`.

### E.59 Lists of devices, interfaces and circuits

This round gives the lists of **Devices**, **Interfaces**, **WAN** and **High priority** one shape: the table comes first, the device's name has the room, and a state reads in words. The same tables draw the dashboards and the kiosk displays. No value, control or link of a list goes away: each one is still in its row, in a row that opens, or under **More filters**. It adds no configuration key and no migration.

| Setting or bound | Value |
|---|---|
| Use that has the amber mark ▲ | from 80% of the capacity, in its own direction (the owner, 2026-12-24) |
| Use that has the red mark ■ | from 95% of the capacity, in its own direction (the owner, 2026-12-24) |
| Levels of a watched port that is down | red to 1 h after its last traffic, orange to 24 h, amber to 10 days, then grey: the table of E.56 |
| Width where no table of these pages, and no board of a wall, scrolls sideways | 1265 px and more, whatever the state of the ports |
| Device name that shows whole at that width | about 45 characters; a longer one is cut with "…" and whole in its title |
| Top of the first row at 1351 x 640 px | at most 220 px, with no notice on the page |
| Views of the interface list | Two lines (at first), One line |

1. **Two values may share a cell** (12.3, 12.5, UI-002, UI-005; the owner, 2026-12-24). The columns that 12.3 and 12.5 ask for stay, and a column may hold two of them, one above the other: in above out, a name above its address, an age above the lifecycle. The head names both. So a table fits a laptop's window and does not scroll sideways.
2. **The interface list has two views, with a switch on the page** (12.5, UI-002; the owner, 2026-12-24). **Two lines** shows every value in its row. **One line** shows a row a line high, and a button at its start opens the rest: tier and marks, keyword, description, circuit, admin and oper state, lifecycle, `ifIndex`, packets, dropped packets, capacity with its source, addresses and age. The browser keeps the choice, and the address has it (`view=two` or `view=one`). An address wins over what the browser kept, and does not change it, so a shared link shows what its sender saw.
3. **Use is a number with a mark, and no bar** (RATE-008, UI-011, WEB-T09; the owner, 2026-12-24). From 80% a use is amber with ▲, and from 95% it is red with ■. Each direction has its own mark. A use above 100% stays as it is, such as "150.7%". A screen reader hears "80% or more", "95% or more" or "over capacity" after the number. In these lists the red mark takes the place of **▲ Over capacity** (amends E.54 #4), which would be a second colour for one fact. The rankings and the interface's page keep that mark. The marks are a view and no finding: they change no state. Use that is not known has no mark. A line under each table that shows a mark says what the two mean, on the pages, the dashboards and the wall. Only the WAN circuits have a small bar beside the number.
4. **A device's name never wraps.** It is the first thing that a reader looks for, and it has the widest column.
5. **The state column of a device is narrow in lists** (UI-005, UI-011, WEB-T09; the owner, 2026-12-24). Down reads **✖ Down** in red. An amber state that has a reason shows the reason itself, such as **▲ packet loss** or **▲ SNMP failing**, and a screen reader hears "Degraded: packet loss". An Unknown state shows **? Unknown** with its reason under it. The words are the API's label (E.2), and the page makes none of its own. So that the label is a reason, row 6 of E.2 now reads "High latency" where it read "Latency", in the web UI, `vakr status` and `vakr tui`.
6. **A port reads as one word, never as a bare pair** (12.5, UI-011; the owner, 2026-12-24): **Up**, **Down**, **Admin down** or **Unknown**. The API sends the word and its level (E.56), and the page draws them. Beside a **Down** stands since when, and under it the admin and oper state, such as "up/down", with the time of the last traffic, or "last traffic not known". A time less than 24 hours ago is a time, as each clock time comes once in 24 hours; an older one is a day, "Dec 21", and one more than 300 days ago has its year. The title has it whole. So a list or a wall that is read just after midnight has the times of the evening. So a port that is down takes two lines, as the rest of its row does. Each level has a sign beside its colour: ✖ red, ◆ orange, ▲ amber, ○ grey, and ? for Unknown. A port of tier Other that is down is plain text with no colour, because nobody watches it.
7. **On the page of interfaces a watched port that is down comes first** (12.5, UI-006). The order `attention` puts the ports with a red, orange or amber level first, the newest traffic first among them, and then every other interface in the order of E.42 #4. It is the page's own default. `priority` stays the API's default, and the order on a device's page does not change. To order them it reads the current values of the watched ports, and with them what else the page can show (E.61 #25). The page can also show the ports of one word alone (`state=`, with a word of #6). That reads every interface in scope, as the orders by traffic and use do, so the bounds of E.29 hold. No request reads an interface or a device twice. **An empty list never hides lost telemetry** (UI-014, invariant 2): the answer keeps what the first read said of the telemetry, and `unknown` counts the ports in scope that nobody knows. The page says it, such as "No interface matches these filters. 12 are Unknown, and may be in this state too."
8. **WAN circuits stand fullest first, under the circuits that are down** (DASH-002, UI-008; fullest first: the owner, 2026-12-24). `GET /api/v1/wan-circuits` takes `sort`, with the values of the interface list. Its default stays `name`, so another reader of the API sees no change. The WAN page and its kiosk display ask for `attention_utilization`. A circuit that is down with a red, orange or amber level comes first, the newest traffic first among them. A circuit that is down has no use to speak of, so by use alone it would stand last, out of sight. Right after them stand the circuits whose device gives no answer. Such a circuit is Unknown and not down (E.56 #4), but it is what a person looks for when a site is lost. A circuit that is Unknown for another reason, such as a collector in trouble, says nothing of an outage and is not lifted. Then the others follow by the higher of in and out, largest first, and a circuit with no known use last. `utilization` stays the order by use alone. The page adds the errors and the graph of the last 24 hours, read as on the High-priority page (E.52). The kiosk has no graph, so that it keeps to one request for each refresh (DASH-T06).
9. **A head with two values sorts by each** (12.3, 12.8). The head holds a button for each order. For traffic and for use these are the higher direction, in, and out (`traffic`, `traffic_in`, `traffic_out`, `utilization`, `utilization_in`, `utilization_out`). On the WAN page the first button of the use puts the circuits that are down above it (#8). A value that is not known sorts last in each.
10. **The filters take one row** (12.3, 12.5, UI-009): the search, the state, the site, the tier, and **More filters**, which opens the rest and says how many of those are in use. A choice that only changes the look of the list, such as the rows for each page, is there too and is not counted.
11. **The panel that changes many rows shows from the first tick** (amends E.55 #16; META-006, META-009, META-013). Before that it took a quarter of a laptop's window and could do nothing. It then stays, as E.55 #16 says. The box that ticks every row on the page now stands in the head of its column. When the panel opens, the page keeps the ticked row where it was, as far as it can scroll. The tables on a device's page follow the same rule.
12. **WAN is in the menu** (12.1), after Interfaces.
13. **A wall has fewer columns, because nobody scrolls it** (UI-013, 12.5). Its type is larger than a page's. So the interface tables leave out the packets, the addresses and the `ifIndex`, and the devices leave out the collector and the interval: with any of them, a board is too wide at 1265 px. The WAN circuits have no graph there, for the reason of #8, and no bars beside the use. The pages have all of these. A device's name shows whole up to about 45 characters here too, and is cut a little sooner after that than on a page. E.62 #30 makes each display one screen.
14. **The page of a device sends the numbers that it showed with a new order** (LIFE-007, E.49 #12, E.56 #18). They are those of every row in its tables when the typing began, and not only of the boxes typed in: a number says where an interface stands among the others. When somebody else changed one of them since, nothing changes. The page names those interfaces, reads their numbers again, and keeps what was typed. A second **Save order** is then a choice, made with both in sight.
15. **On a device's page the order opens with a button** (LIFE-007; amends E.49 #14). The number boxes took a column in every table and a panel above them, on every visit, for a task that comes up now and then. **Order** opens both, for an operator or an admin. Closed, it keeps what was typed, and it says so: "Order (2 not saved)". A page with numbers that are not saved asks before it is left, as a form does (E.58 #18). The numbers and the ticks are of one device: the page of another device starts with none.
16. **A row says its age once, and holds the drops** (TIME-006, UI-015, E.57 #12). One sample gave all the measured values of a row, so they are of one age. "(stale)" stands under the age, and the other old values are faint; a screen reader hears "(stale)" with each. A port that is down has nothing but old values, and with the word at each of them its row took four lines. The dropped packets stand under the errors, in one column. The line under the table says that both count packets in and out since the last sample, because the head of the column has no room for it.
17. **Lost telemetry is said once** (UI-014, UI-015; amends E.52 #19). It is one trouble of vakr, and not one of each port. The reason can be a sentence long, such as that of a store from an older release, and with it in each row a row took four lines. The notice over a list has the whole reason, and so has each graph on the page of an interface. A row says "Unknown" and "telemetry unavailable", and so does the line under the name of an interface. A small graph says "Not available". The title of each has the whole reason. A reason that is the port's own, such as a device that gives no answer, stays in its row.
18. **The small graph of a row has no letters** (UI-010, 12.8; amends E.52 #17). A letter names the kind of each shaded stretch on a full graph. In a graph 32 px high the letters of stretches that stand close cover each other and the line. The shade stays, and the title of the graph says the rest: the newest three stretches with their times and their reasons, and how many came before. A screen reader hears the same words. The graph cards keep the letters.

### E.60 Latency against usual, sites at a glance, and our order of devices

This round gives the pages of many sites their data: which devices are far from their usual latency, how much traffic a circuit carried, which sites are in trouble, and an order of a site's devices that everybody shares. The decisions: usual, far and shaky (#1 to #9), history of several subjects (#10 to #12), late results (#24), volume (#13 and #14), sites (#15 to #18), the display settings (#19), and the order of devices (#20 to #23). It adds no option.

| Setting or bound | Value | Why |
|---|---|---|
| Window of the usual figures | 14 days | A line at a new level then counts as usual after a week, as the owner described on 2026-12-24 (#1) |
| Hours with a reading before a figure is known | 72 (3 days) | A figure of one day would follow that day. A device that is polled once an hour has a reading in each hour too (#2) |
| Usual delay under 3 ms: far above | 5 ms | The owner's rule, 2026-12-24 (#3) |
| Usual delay of 5 ms or more: far above | 2 times the usual | The owner's rule, 2026-12-24 (#3) |
| Usual delay from 3 to under 5 ms: far above | 2 times the usual | The rule leaves this range open. This reading of it waits for the owner's word (#3) |
| Polls on which far and shaky rest | the last 3, none more than 2.5 intervals older than the newest | One slow poll is chance, two of three are not (#3) |
| Usual delay from which a faster line is far too, at half or less | 10 ms | The path changed (#3) |
| Smaller moves that count | `large` (none; the default), `10ms`, `5ms` | An admin's setting (#4) |
| Jitter is shaky above | 2 times its usual, and at least 3 ms | A change under 3 ms is not felt (#5) |
| Shadows for each collector | 5, 12 (the default), or all | An admin's setting (#6) |
| Recent path of a shadow | 5 hours in 15-minute steps | It shows a slow drift and a jump apart (#6) |
| Devices one latency request names by ID | 100 | A page of chosen devices; the filters have no such bound (#7) |
| Age at which a usual figure is worked out again | 30 min | The pass runs each hour, after the rollups, so it takes every figure (#9) |
| Time within which one pass starts to work out figures | 30 s | It shares the hourly pass with the rollups and the retention (#9) |
| Devices at a collector that one read of a pass covers | 100 | A read of about 1 s (#9) |
| Devices one request for pings names | 24 | Two for each site of a page (#10) |
| Points of each series on a shared grid | 300 | A card of half a page is about 600 px wide (#10) |
| Finest step of a shared grid | 120 s | Twice the default interval (#12) |
| Window of one volume request | 90 days | A quarter (#13) |
| Devices in trouble that a site lists by name | 12 | The first window of a wide tile (#16) |
| Devices one change of the order names | 600 | Their old and new numbers fit in `api.max_body_bytes`, 64 KiB (E.30) (#21) |

**Usual, far and shaky** (#1 to #9; 12.6, MPOS-008).

1. **Usual is the median of the last 14 days** of 15-minute steps, for the delay and for the jitter, from the rollups (E.10). A median does not follow a bad hour. A line that moves to a new level counts as usual after a week, when more than half of the steps are at the new level.
2. **With fewer than 3 days of readings nothing is usual yet.** The count is of hours with a reading, 72 of them, because a device may be polled only once an hour. The answer then says "not known yet" with the reason, and the device is never far and never shaky. A missing figure is never taken as zero (invariant 1).
3. **Far is the owner's rule.** A line that is usually under 3 ms is far above 5 ms. A line that is usually at 5 ms or more is far above double its usual delay. The owner gave no rule from 3 to under 5 ms. The build takes double there too: a line at 3 ms is far above 6 ms, and one at 4.9 ms above 9.8 ms. The owner confirmed that on 2026-12-25. Half the usual delay or less, from a usual delay of 10 ms up, is far too: a faster line means another path. **Far and shaky rest on the median of the last three polls,** so one slow poll makes no device far, and two of three do. Of two polls, the one nearer to the usual figure counts, and one poll alone says nothing. No poll counts that is more than 2.5 intervals older than the newest, and the newest must be fresh (E.3). The delay now stays the median of the newest poll. The answer gives both, so a page can show the delay now beside the one that was judged.
4. **A smaller move counts only when an admin asks for it** (#19): from 10 ms, or from 5 ms. So 33 ms to 38 ms shows only with `5ms`. The answer says for each device whether the move is a large one.
5. **Shaky is jitter above double its usual,** and at least 3 ms, by the median of the last three polls as in #3. In a simulation of steady lines, one poll alone called 5 to 7% of the polls shaky, and the median of three about 1%.
6. **The largest moves get a shadow:** the path of the last 5 hours. The setting says how many for each collector (#19). A large move comes before a smaller one, then the larger share of the usual delay wins. A usual delay under 3 ms counts as 3 ms there, or short lines would take every place.
7. **Each collector stands apart** (MPOS-008): `GET /api/v1/latency` gives one entry for each, and nothing in it is an average of two. It takes the filters of `GET /api/v1/devices`, or devices by ID. `collectors` says which collectors give data now, and why one does not (for the devices asked, when they are named by ID), so a page can offer East, West and Both only when they mean something. A reading of a collector in trouble says nothing of the device (invariant 2). A device in maintenance, disabled or retired never stands out: a person knows. `counts` covers every device that the filters take, so a plot that draws only what stands out can say how many it leaves out.
8. **One, two, or all devices stand for a site** (`per_site`). One: the first in our order (#22) that has a delay now, so that a site is not drawn at the edge of a map while its other devices answer. A custom page asks this same rule (E.61 #11). When none has a delay, the first with a fresh ping, so that a device that is down stands for its site and not one that nobody polls; without that, the first of all. Two: the two lowest and the two highest; a device without a delay is among the highest. A site with four devices or fewer gives all of them.
9. **The usual figures are stored** in `latency_usual` (telemetry migration 0007), one row for each device and collector. One figure takes up to 1,344 rollup rows, which no page can read for 1,000 devices. The collector works out the figures after each hourly rollup pass, the oldest first, within a time budget. One figure took 8 ms on 2026-12-24, so 100 devices at two collectors take 1.6 s of each hour. With thousands of devices a pass stops at its budget, and the next one goes on with the oldest. They are derived data: a lost table fills again by itself. The answer says when a figure was worked out (`usual_computed_at`), so that an old one does not read as a new one. The lowest and highest delay of 24 hours and the path come from the native results, for the devices of one page. A step of the path in which no poll was due is left out, by the rule of #12.

**History of several subjects** (#10 to #12; API-006, DASH-001; amends E.52).

10. **`GET /api/v1/devices/history/reachability` gives the pings of up to 24 devices** over at most 7 days: delay with its lowest and highest, jitter and loss, each collector apart. Each device's entry has the shape of its own graph (12.6), without the single probes. 24 devices at two collectors took 0.6 s for 24 hours and 1.1 s for 7 days on 2026-12-24, and the answer for 24 hours has 3.7 MB. A page that draws small graphs asks for fewer points.
11. **Every series is on one time grid.** The step follows from the window and the point cap alone, never from a device. The first step starts on a multiple of the step. `GET /api/v1/interfaces/history/traffic` takes `grid=true` for the same grid. So two requests with the same start, end and `max_points` line up step by step.
12. **A step is no gap when no poll was due in it.** A device polled every 5 minutes has a poll in two steps of five when the step is 2 minutes. The empty steps give no point. A step whose poll is missing stays a point without a value. The times of the polls decide, by the rule of a graph of single polls: one is missing where two that are stored are more than 1.5 intervals apart (E.19). So one missing poll shows as well when the step is as long as the interval. In the 15-minute summaries a poll has the time of its 15 minutes. The finest step is 2 minutes, because a poll that comes a second late would leave a step of 1 minute empty.

**Results that come late** (#24; RET-004, RET-009, MPOS-004; amends E.10).

24. **A quarter-hour whose results come late is rolled up again.** The hourly job goes forward from one frontier for all collectors. The results of the other position came after it when the link had been down for more than 10 minutes, or while a new node was still copying the history of the other. They were stored, and no summary ever counted them. So the usual latency said "fewer than 3 days of readings" while the node held more, and the graphs from summaries had holes. The rule: a quarter-hour is rolled up 10 minutes after its end at the earliest (E.10), so a result that is stored more than 10 minutes after its time may be too late for it. The write that stores such a result marks its quarter-hour, in the same transaction (`rollup_late`, telemetry migration 0007). The job rolls a marked quarter-hour up again, for every subject, and that replaces its summaries (RET-009). A mark stays when more results came in the meantime, so the next pass takes the quarter-hour again. **Bounds:** the job takes marked quarter-hours only when the frontier has caught up, the oldest first, within what is left of the pass's 672 quarter-hours and 120 s (E.10). At the MVP workload a quarter-hour takes about 0.6 s, so one pass takes about two days of them. A longer break takes several passes, and the frontier never waits for it. A quarter-hour behind the native horizon is never rolled up again, because its single results are partly gone. **What stays open:** results that came late before this change have no mark. Their summaries keep the hole, and the usual latency forgets it after 14 days.

**Volume** (#13 and #14; RATE-004).

13. **`GET /api/v1/interfaces/history/volume` counts octets,** for up to 12 interfaces, each direction and each collector apart. Every stored sample has the counter itself. A sample with a rate was compared with the one before it (9.7), and its octets are the difference of the two counters. The volume is the sum of those differences, and the time between the samples is the time measured. A first sample, a reset or a restart gives no difference, so its time counts as not measured. A sample after missed polls covers the time since the last one, up to the longest gap that a rate may cross (`rates.max_gap_intervals`, E.4). A longer gap counts as not measured. A rate is never multiplied by a time that nobody measured. The answer gives the minutes measured and not measured. A sample belongs to the window in which it was taken. Twelve interfaces took 0.06 s for 24 hours, 0.7 s for 30 days and 1.1 s for 90 days on 2026-12-24.
14. **An older part of the window comes from the 15-minute summaries,** where single samples are no longer kept (E.10). A summary gives a mean rate and how many of its polls had one, so only that share of the 15 minutes counts as measured. Where the window begins or ends inside the 15 minutes, only the part inside the window counts. `exact_from` says from when on the octets are the counters' own.

**Sites at a glance** (#15 to #18; UI-008, UI-009).

15. **`GET /api/v1/site-summaries` gives every site in use in one answer:** its devices by state and by kind, and those in trouble. Every device is judged once, as for the device list. A site without devices is there with zeros. The devices without a site are the last entry.
16. **Trouble is the Attention bucket** (7.7), and a site lists at most 12 of its devices by name, in the order of the device list, with the whole count. The counts by kind say the rest, such as "171 switches down".
17. **Kind is the type of the model** that vakr recognizes from the catalog (E.47), such as `switch`. Where vakr recognizes none, it is the type that hirdir gives the device, which comes from the same catalog. Without either it is "Kind not known". vakr never guesses it from a name.
18. **The reads are bounded:** the copy of the inventory that the process holds (E.61 #22), one read of the current states for each collector, one of the hardware for each 1,000 devices that were read anew since the last answer (E.61 #23), and one of "since when" for the devices that are listed by name. **The current states of all devices are one read** (STATE-001, `all_device_states`), which every list shares: the device list, the overview, the sites, the latency, the custom pages (E.61 #13) and the Health page. The newest results are in staging, which is ordered by time. So each kind of result is read there once, newest first, until every device that has one there is found. The day tables are asked only for the devices still missing. One look for each device went back over the results of all the others, and its time grew with the square of the number of devices. A page of named devices still looks for each of them alone. Measured on 2026-12-24 with two collectors and 17 minutes of results in staging: at 2,600 devices that read took 0.4 s and was 6 s before, the site summaries take 0.9 s, the latency 0.9 s, the device list 0.8 s, and 10 named devices 0.12 s. At 100 devices the read took 16 ms and was 50 ms before.

**The display settings** (#19; SEC-006, SEC-018).

19. **Two settings, one record for the installation:** which moves count (#4) and the most shadows (#6). Everybody reads them at `GET /api/v1/settings/display`, for the latency answer follows them. Only an admin changes them, with the version that the page read (DB-003), and the change is audited (`settings.display`). They are in the inventory database (metadata migration 0024), so the peer has them too (MPOS-003).

**Our order of devices** (#20 to #23; 7.7, UI-005, TUI-002; amends E.29 decision 1).

20. **One order for everybody** (the owner, 2026-12-24). A device has a number and a key mark at its site. Operators and admins set them (`Permission.SET_ORDER`), on any device: they are vakr's own, whoever manages the record. They change nothing that is collected, so the device's record, its version and its `updated_at` stay as they are.
21. **`POST /api/v1/sites/{uuid}/devices/order` changes the order of a site, all or nothing,** for up to 600 of its devices. Only the devices that somebody placed need a number, for the others follow by name. So a larger site needs no larger change. The body has the numbers (`devices`) and the marks (`key`), and what the page showed of both (`seen`, `seen_key`). Where a stored number or mark differs, nothing changes, and the answer is 409 `conflict` with each such device (as E.56 #18). The store compares under its write lock, at the moment of the write, so of two people who save at once one gets the 409. A device that is at another site by then gives a 409 too, with its name and its ID, so that a page can say it and leave the device out. Each device that changes gets one audit event, `device.order`, as an interface does (E.49 #12).
22. **The order is: key devices, then the number, lower first, then the name.** A number and a mark hold at the site where they were given. A device that moves to another site has neither there, for the number belonged to another list.
23. **The device list puts the worst first, then our order.** Bucket and severity come first (7.7), then key devices, the number, the most recent change (E.51), and the name. While nobody arranged anything, the list is as before. `sort=ours` gives our order alone, site by site.

### E.61 Custom pages

This round lets operators make pages from every section of the standard pages (ADR-041). The decisions: the record (#1 to #6), which devices, interfaces and collector (#7 to #12), the answer of a page (#13 to #16), rights, copies, the editor's helpers and the list (#17 to #21), and large networks (#22 to #25), which every list gains from. It adds no option and no migration of its own; it ships with the metadata migration of E.60 (#21). The words "dashboard" and "widget" stay in the API and the code; the pages say "page" and "section".

| Setting or bound | Value | Why |
|---|---|---|
| Sections of one page | 24, of which at most 2 rankings | Twice E.31's 12: a copy of a standard page has 10, and a person adds to it (#5) |
| Table rows that one answer of a page carries | 1,200 | What 12 widgets of 100 rows could ask before, so every stored dashboard still fits (#5) |
| Graphs of one page | 240 | Two for each of 100 sites, and room for others (#6); a page asks only for those in sight (#16) |
| Terms of one selection | 40, of which at most 10 name patterns | #7; a pattern is matched against every device (#8) |
| A name pattern | 1 to 64 characters | A device's name is seldom longer (#8) |
| Devices that a section names | 500, with the total | One page of the device list (E.19) (#13) |
| Interfaces chosen one by one in a section | 1 to 50 | A pinned widget's (E.31) (#9) |
| Graphs of an "interface graphs" section | 12 | 1 to 24 (#9); its next page has the next ones (#13) |
| Rows of an interface table | 100 | 1 to 500, one page of a device's interfaces (E.19) (#9) |
| Rows of needs attention, WAN circuits and high priority | 25 | 1 to 100, as a selection (E.31) |
| Sites of "a graph for each site" | 24 | 1 to 100 (#11) |
| WAN circuits named for each site | 4, with the total | As many as stacked bands (#11) |
| Circuits of stacked bands | 1 to 4 | The owner, 2026-12-24: "four circuits at one site" (#12) |
| A note | 1 to 2,000 characters | Plain text; about one window (#4) |
| Choices that the editor's search gives | 20 | 1 to 50 (#20) |
| What the next page of a section may pass over | 0 to 100,000 (E.64 #1) | Every interface that one index holds (E.29) (#13) |
| The body that saves a page | `api.max_body_bytes`, 64 KiB | A larger one is 413 (SEC-019). A page with the most of everything does not fit; one with 24 sections of 10 terms each takes about 23 KiB |
| The inventory that a process holds | E.29's 5,000 devices and 100,000 interfaces, one copy | The bounds of one list (#22) |
| Devices whose recognized hardware a process holds | 5,000 (E.29) | About 1.5 KB each (#23) |
| Names whose sort key is held (`_KEPT` in `logic/natural.py`) | 16,384, the ones asked for last | More than the device names and port names of the largest inventory; 7 MB when full (#24) |
| The part of staging that a read looks at first (`RECENT_US` in `staged.py`) | the last 3 minutes, a constant | Three polls of 60 s: a port that is up has a sample there (#25) |
| Addresses whose family is held, and sets of speeds whose capacity is held | 16,384 and 4,096 | Two addresses for each device, with room; thousands of ports share a few speeds. 2 MB each when full (#24) |

**The record** (#1 to #6; UI-004, DASH-007, DASH-010; amends E.31 #17).

1. **A custom page is a dashboard.** It keeps its record, its address and its routes, the version check (DB-003) and the audit (SEC-018). Every stored dashboard opens as it was, on the page and on the wall.
2. **`about` says what a page is about:** `set` (as every dashboard before) or `device`. A page for any device is made once. `GET /dashboards/{uuid}/view?device={uuid}` opens it for one device.
3. **Widget schema 4.** Every widget has `look` (the drawing), `width` (`full`, `half`) and `height` (`low`, `middle`, `high`). The step from schema 3 gives each stored widget the drawing `standard`, the full width and the middle height, which is what schema 3 drew. From schema 4 the stored value is an object with `about` and `widgets`; up to schema 3 it was the array alone. So the kind of a page needs no migration.
4. **The kinds.** The four of E.31 stay. A page for any device alone can hold `head` (the state and since when, the place, the comment and the warnings), `key_figures`, `ping_strips`, `delay_graph` (`line`, `range`, `color`), `ping_graph`, `graph_numbers` (the numbers of the graphs, their quality markers, and the CSV and JSON files), `facts`, `hardware` and `discovery`. Every page can hold `interface_graphs` (`traffic`, `use`, `errors`, which draws the dropped packets under the errors as E.58 #15 has it), `interface_table`, `devices` (`radar`, `usual`, `delay_loss`, `map`, `bars`, `columns`, `dots`, `squares`, `strips`), `site_graphs` (`ping`, `ping_wan`), `bands` (`inbound`, `outbound`, `together`, `three`), `attention`, `counts`, `wan_circuits`, `high_priority`, `events`, `health`, `browse`, `site_facts` and `note`. "Rankings" is the `ranking` widget that vakr has: the two rankings of the overview are two sections of half the width. A choice that a kind does not take is refused, so no page holds a setting that does nothing. A note is plain text, kept as typed: it may hold tabs and emoji, but no other control character, and none that shows the text after it in another order.
5. **A page is bounded by what its answer costs,** not by the number of its sections alone: the sum of the rows that its tables may hold, and the two rankings, which scan samples.
6. **A graph is bounded by sight.** A page asks for a graph when it comes into sight, and refreshes only the graphs in sight. So the number of graphs on a page adds nothing to its first view. E.31's 12 graph cards still hold for the pinned interfaces of a page.

**Which devices, interfaces and collector** (#7 to #12; DASH-006, SEC-019, META-014, META-016, MPOS-008).

7. **A selection is a list of terms, each with or without.** A term names a device, a site, a region (with every region inside it), an organization, a tag, a group, a kind, or a name pattern. A device is chosen when a "with" term covers it and no "without" term does. A list with no "with" term starts from every device, so an empty list means every device. Retired devices are never chosen. An organization is named by its key in hirdir, because vakr keeps no record of its own for one.
8. **A pattern is matched in a bounded number of steps.** `*` is any run of characters and `?` is one. The pattern covers the whole name, without regard to case, in one Unicode form. It never becomes a regular expression (SEC-019): one whole number holds every place that the match can have reached, and each character of the name moves it once. One pattern over 5,000 device names of 34 characters took 30 ms.
9. **Which interfaces:** `wan`; `wan_sticky`; `watched` (High priority, Primary, WAN and sticky, as E.56 #3 has it); `all`; or `chosen` one by one, which takes no selection beside it. On a page for any device they are the interfaces of that device. On a page for a set they are those of the selection. An Ignored interface has no values and no graph (E.45 #18): a table with the rule `ignored` lists them by name, and nothing else shows one. A chosen interface that is Ignored, retired, gone, or on another device than the page's is left out, and a note says how many and why. So a band of four circuits that lacks one says so.
10. **A kind of device is the type of its model** by the rule of E.60 #17: the type that vakr recognizes in the catalog (E.47), such as `router`, else the one that hirdir gives. A device with neither has the kind `Kind not known`. It is never guessed from the name. The hardware is read once for a whole answer, whatever the number of terms.
11. **A graph for each site** shows one of the chosen devices there, by the rule of E.60 #8: the first in our order that has a delay now. `/latency` and a page so name the same device. A plot takes one device for each site, the best and the worst two, or all (`per_site`: `one`, `two`, `all`), by the same rule. A section that draws one collector goes by what that collector sees. **The sites come in the order of their worst chosen device,** and each says how many of its devices need attention and which is the worst. So a device that answers never hides one that is down. `ping_wan` also names the WAN circuits of the site, whatever device they are on.
12. **`collector`** is `both` or the name of a position. With one collector that gives data the choice is ignored, never an error. With two, and the chosen one silent or gone, the others are shown and a note says why. Traffic is counted by each collector, so `interface_graphs` and `bands` show one position at a time: the chosen one, else the page's. Two collectors are never merged into one line or one sum.

**The answer of a page** (#13 to #16; DASH-010, DASH-T06).

13. **`GET /dashboards/{uuid}/view` works a page out in one bounded answer.** Tables carry their rows with current values and the dropped packets (E.57 #13), in the order of their own page: WAN circuits that are down first, then the fullest (E.59 #8). A section of graphs or a plot carries what to read: its devices, its interfaces, its sites and its collectors. The page then asks the history and latency routes. **A plot of latency names the devices that stand out first,** by the median of their last three polls (E.60 #3), and `latency` counts them. So a page that draws only those asks `/latency` for the first few by ID, and says how many are within their usual. `squares` and `strips` show states, so they name the worst state first. One answer judges every device once, from the one read of the newest results (E.60 #18). It compares latency with usual once, and reads the ports and the hardware of each device once, whatever the number of sections. Before, each section read them again. **A section is read page by page:** `GET /dashboards/{uuid}/sections/{number}?offset=` works out one section alone, from any row, graph, site or device on, so nothing beyond a limit is out of reach. It takes the `version` of the page that the caller shows, and answers 409 when the page changed since, because the number could then mean another section. **An empty section says why** in `notes`: a chosen device is retired, a record is gone, nothing matches now, or the device has no such interface. The answer says that the telemetry can't be read whatever kinds the page holds (UI-014).
14. **A page for any device names the device before it and after it,** in the natural order of their names, retired ones left out. Without a device the answer has `device: null`, and `next` is the first one, so the page can ask which device to open.
15. **The answer says which collectors give data,** with the reason for one that does not, by the rule of E.60 #7: a collector gives data while it has a fresh ping result of at least one device.
16. **What the first view may ask:** one `view`; then, for the graphs in sight alone, one request for the ping of up to 24 devices (E.60 #10) and two for the traffic of up to 12 interfaces each (E.52 #18), on one time grid (E.60 #11). Stacked bands also ask for the volume (E.60 #13). No more than four requests run at one time. A graph out of sight neither asks nor refreshes. So a page with two graphs for each of 86 sites costs at first what a page of a few graphs costs.

The limits come from a measurement on 2026-12-24, on the development host while other work ran on it, with two collectors, 86 sites, and SQLite for both stores. The MVP network has 100 devices, 1,600 interfaces and one full day of data. The large one has 2,600 devices, 18,200 interfaces and 17 minutes of data, all of it in staging: that is how it stands just before each move (E.21), when a read costs most. Each answer was worked out and encoded five to nine times; these are the medians, and the budget of 12.9 is 2 s. "Before" is without #22 to #25, with the same data already in day tables, which flatters it: from staging the first page took 108 s and the third 21 s. `tests/performance/sqlite_telemetry/bench_pages.py` measures them again.

| Page | 100 devices | Its size | 2,600 devices | Before |
|---|---|---|---|---|
| 24 sections: 1,200 rows and 2 rankings, the most work found | 463 ms | 2,224 KiB | 2.0 s | 3.1 s |
| 24 sections: 22 tables of 52 rows and 2 rankings | 415 ms | 2,060 KiB | 2.9 s | 3.5 s |
| 12 widgets of before: 10 with 100 rows, and 2 rankings | 391 ms | 1,801 KiB | 1.6 s | 2.8 s |
| 24 lists of 50 devices | 239 ms | 2,972 KiB | 0.9 s | 1.6 s |
| 24 plots of latency: seven drawings, for both collectors and for each alone | 55 ms | 377 KiB | 2.2 s | 2.1 s |
| 24 plots, each with 40 kinds of device | 26 ms | 28 KiB | 0.9 s | 3.0 s |
| One plot of latency | 27 ms | 17 KiB | 0.7 s | 1.6 s |
| Copy of the overview | 235 ms | 134 KiB | 1.1 s | 2.5 s |
| Copy of a site, copy of the device page | 25 ms, 24 ms | 8 KiB, 42 KiB | 0.8 s, 0.6 s | 1.8 s, 1.4 s |
| Ping and WAN circuits of 24 sites, in one section | 67 ms | 156 KiB | 0.8 s | 1.7 s |
| The same for all 86 sites | 198 ms | 555 KiB | 0.8 s | 1.7 s |

**At MVP scale every page is within the budget.** `test_page_budget.py` holds the six heaviest to it on 16 minutes of data. Three pages were over it while each section read for itself: the 12 widgets of before took 2.2 s, the 24 lists 2.5 s, and the 24 plots with 40 kinds 9.1 s. **With 2,600 devices** the page with 22 tables of interfaces is over it, because each table chooses its rows from every interface and sorts them, and so are 24 plots of latency. The fullest page is at it. That scale is beyond the MVP (4.1); #22 to #25 say what it takes. Not measured: the browser with 240 graphs.

**Rights, copies and the editor's helpers** (#17 to #20; SEC-006, SEC-018, META-008; replaces "admin" in E.31 #17).

17. **`Permission.EDIT_PAGES`, held by operators and admins:** make, change, copy and delete a page. Viewers and kiosk tokens never hold it. Everyone signed in sees every page (the owner, 2026-12-24: "operators can change pages and all see the pages, none private"). The stored `visibility` stays `private`, which means "not public" (27.4).
18. **A copy is a new page.** To copy a page, read its definition and `POST` it under another name. To copy a standard page, read `GET /dashboards/templates/{page}`, where `page` is `overview`, `site` (with `site`) or `device`. The answer is the body to `POST`, with a name that is free.
19. **A template has every section of its page.** So `head`, `graph_numbers`, `hardware`, `discovery` and `site_facts` are kinds too, and the template of a device has a second table for the Ignored interfaces. A test holds each template to the list of its own page. A template of the overview has the devices in trouble by name and the squares of all, because that page has both views.
20. **Two helpers for the editor.** `GET /dashboards/choices?q=` finds the terms that fit a text, each with its name and the number of devices that it covers. `POST /dashboards/preview` works out a page that is not saved, with the same checks and the same answer as `view`. It stores nothing, so it is not audited.
21. **A page that this release cannot read hides no other** (DASH-007). A newer release may have saved it, or the row may be damaged. The list names it with `problem`, the reason, and without a count of sections. Reading it alone, changing it and deleting it fail as before. Releases before this one fail the whole list. They never meet a page of schema 4 all the same: this release ships with metadata migration 0024 (E.60). An older peer refuses the whole copy until it is updated (E.13), and an older release refuses the database.

**Large networks** (#22 to #25; STATE-001, UI-008, DASH-010, invariant 1; amends E.28 #10, E.59 #7 and E.60 #18). The owner's network has several sites with hundreds of devices each, many with dozens, and many small ones. So a few thousand devices must feel quick, beyond the MVP's 100. No answer changes: what follows only saves work that gave the same result.

22. **One copy of the inventory serves every answer that judges devices.** The device list, the overview, the sites, the latency and the pages read every interface of the network for each answer, only to count them for one column. A process already held those records for its search and its interface lists (E.28 #10). Now all of them use that copy (`IndexCache.inventory`), with the counts beside it. **The store says when the copy is out of date.** Each answer asks for a stamp: the change counter, and a second number that changes when a demoted primary's resync puts other records in place of its own (MPOS-003), because two edits made apart can have the same version. When the stamp moved, the devices and the places are read again, but only the interfaces whose version moved are decoded. A port that goes up or down moves the counter, so in a large network that happens all the time. The store adds up the counts itself, over all that E.29 lets it count, so they are the same as before when there are more interfaces than the copy holds. Collectors and our order of devices are read for each answer, because no stamp covers them. A version that someone changes by hand in the file is not seen; nothing in vakr writes a record without moving its version.
23. **What is recognized of a device is worked out once for each read of it.** The hardware columns, the filter by model and the kinds come from some dozens of stored values for each device. `HardwareMemory` keeps the result: the four cells, the key and the type of the model. Its stamp is the time and the outcome of the last read of each of the device's sets, asked for with every answer. A new read replaces a set whole, in one transaction, so it always has a new time. A new catalog clears the memory (E.49 #4).
24. **A ranking compares names only between equal scores.** It built the reference and the sort key of every interface, to show ten. Now it scores all of them and names those that can be among the first. A name's sort key, an address's family and the capacity of a set of speeds are kept in small bounded memories, because one answer asks for the same ones thousands of times.
25. **One read of staging has the ports of all devices** (STATE-001, 12.9). Staging is ordered by time (E.21), so nothing in it can be looked up by port: each look goes over the results of all the others. A list in the order of `attention`, by traffic or by use, or of one state, looked once for each device and once for each port. The time so grew with the square of the network: 1 s at 1,600 ports, 10 s at 4,800 and 163 s at 19,200, with staging full and half of the ports down. The orders by traffic and by use always did this. Now `interface_states_of` takes the ports asked for, by device, and goes over staging once for all of them (`port_states.py`, `many.newest_rows`). It looks at the last 3 minutes first: a port that is up has a sample there, so a page of such ports needs no more. The same pass serves the last traffic of the ports that are not up, for all collectors together. **An order looks at the states alone, and builds the rows of its page** (`PortPage`, `RowsRead.links`). The read for the order also has what the page can show, so a request makes one. When a stored sample is damaged, each device is read by itself, as before, so the values up to that device still show.

| The answer | 100 devices, before | Now | 2,600 devices, before | Now | Now, just after a change |
|---|---|---|---|---|---|
| The overview | 263 ms | 164 ms | 2.5 s | 1.2 s | 1.3 s |
| The copy of the overview, as a page | 330 ms | 236 ms | 2.2 s | 1.1 s | 1.2 s |
| The device list, 50 rows | 95 ms | 26 ms | 1.4 s | 0.5 s | 0.7 s |
| The device list, 500 rows | 104 ms | 36 ms | 1.7 s | 0.5 s | 0.8 s |
| The devices of one site | 73 ms | 17 ms | 1.3 s | 0.6 s | 0.7 s |
| The copy of a site's page | 86 ms | 26 ms | 1.5 s | 0.9 s | 0.9 s |
| The site summaries | 44 ms | 23 ms | 2.2 s | 0.7 s | 0.8 s |
| Latency against usual, 50 rows | 82 ms | 73 ms | 1.0 s | 0.9 s | 1.0 s |

"Just after a change" is the first answer after one port got a new comment; before, the overview took 3.2 s then, and the site summaries 3.4 s. For 2,600 devices "before" is with the results in day tables, and "now" with all of them in staging, where the overview took 21 s until #25. `bench_views.py` measures these. The first answer after `vakr-api` starts fills the copies: 1.3 s for the device list, 2.4 s for the overview and 2.6 s for the site summaries. What is left, about 0.45 s of each answer, reads the newest results of every device at each collector and judges them.

The lists of interfaces, with 16 ports for each device, half of them down, 100 rows, and 17 minutes of results in staging:

| The list | Last release, 19,200 ports | Before, 19,200 | Now, 1,600 | Now, 4,800 | Now, 19,200 |
|---|---|---|---|---|---|
| `attention`, the page's own order | none | 163 s | 0.05 s | 0.14 s | 0.6 s |
| `priority`, the page's order in the last release | 6.7 s | 7.0 s | 0.03 s | 0.05 s | 0.2 s |
| `traffic` | 159 s | 160 s | 0.13 s | 0.41 s | 1.9 s |
| The ports of one state | none | 179 s | 0.08 s | 0.23 s | 1.0 s |
| 172 WAN circuits, down first, then fullest | 11.7 s, by name | 11.5 s | 0.01 s | 0.03 s | 0.1 s |
| The overview | 6.4 s | 15.7 s | 0.06 s | 0.19 s | 0.9 s |

With 30 day tables behind staging `attention` takes 0.8 s, because each port that is down is looked for in all of them. The rankings and the device list did not grow this way: 0.1 s and 0.3 s at 1,200 devices, before and now.

**The memory it costs.** The copy of the inventory was there before: 30 MB for these 18,200 interfaces. New are the counts (0.4 MB), what is recognized of 2,600 devices (4 MB) and the kept keys (1 MB): about 5 MB. With every bound of the table above reached it is about 20 MB.

**More interfaces than the copy holds.** With 30 ports for each of the 2,600 devices, 78,000 in all, the overview takes 1.4 s and the rest as long as above. But vakr then held and counted the first 20,000 (*replaced by E.64: 100,000*). The device list says "too many interfaces to count" for the other devices, and the interface lists, the WAN circuits and the rankings lack their ports and say `truncated`. The bound is unchanged here. In a trial with a bound of 100,000 and the results in day tables, the copy took 114 MB, the first read 3.2 s, and the overview 2.2 s.

### E.62 The overview, one site, and values changed in place

This round gives the overview two views, gives each site a page, and lets operators arrange lists and write notes where they stand. Every value, control and link that a page had is still on it, in sight or in a part that opens. The decisions: the overview (#1 to #7), one site (#8 to #14), our order by hand (#15 to #18), places as links (#19 to #22), values in place (#23 to #25), the wall (#26, #27 and #30), and the last points of a review (#28 to #32). It adds no option and no migration. The API gets two fields (#13, #28) and one filter (#7).

| Setting or bound | Value | Why |
|---|---|---|
| Devices of one site with the same fault that make one line | 3 or more | One site, perhaps one cause (#2) |
| Lines of **Names** at first | 24, then 24 more at each press | The devices that one request for history names (E.60 #10) (#3) |
| Step of the 24-hour strip | 15 minutes, 96 steps; the page asks for 98 points | A step is 2 px wide in a list; the API keeps two points spare for the ends of a window (#3) |
| Sizes of a site | fewer than 12 devices; 12 to 60; more than 60 | "Fewer than a dozen", "several dozen" and "hundreds" in the owner's words of 2026-12-24 (#4) |
| Sites in trouble drawn as a tile at first | 12, then 12 more at each press | Each tile of up to 60 devices asks once for their names (#5) |
| Devices of one kind drawn as squares at a site with more than 60 | 8; with more, their number | A tile stays three or four lines high (#4) |
| A square, with the space around it | 24 px | The least size of a target (WCAG 2.5.8) (#6) |
| The board at 86 sites, 2,600 devices and five sites in trouble | Ends within the first 640 px at 1351 px; drawn in under 200 ms | The first window of a laptop (E.58 #1). On 2026-12-24 it ended at 597 px and took about 20 ms (#4) |
| Rows of WAN circuits and of High-priority interfaces at first | 5; one press shows the rest of the 25 | The blocks below them stay near (#7) |
| Devices of a site in one list | up to 30 | With more, the list folds (#10) |
| Devices of one kind with one fault that make one line at such a site | more than 5 | "171 switches Down" says more than 171 rows (#10) |
| Devices that an open line shows | 25, then 25 more at each press | About one window (#10) |
| Devices that the page of a site reads | 2,000, in pages of 500 | Four requests; the page says when there are more (#9) |
| Interfaces beside a chosen device | 4 | The rest is one press away (#11) |
| The step between two numbers of our order | 10 | A device moved later often fits between two (#16) |
| Places in an arranged list | 600 devices of a site; 1,000 interfaces of a device | The bounds of the two requests (E.60 #21, E.49 #12) (#16) |
| Rows shown while a list is arranged | 40, then 40 more at each press | Each row has five controls (#15) |
| Names that **Previous** and **Next** go through | 500 | One page of a list (E.19) (#21) |
| Leaving a list or a panel | counts after 0.3 s | A list that moves under a still pointer is not left by it (#12) |
| How near to the edge of the window a held row scrolls the page | 56 px, by 16 px a frame at most | About two rows; the last row of 47 is reached in a few seconds (#15) |
| Letters at the end of a long name that never give way | 8, and more where the names differ earlier | A number and a word tell the devices of one site apart (#14) |
| Names that a name is compared with | the first 300 on the page | The page stays quick with thousands of devices (#14) |
| Lost links that the page of a port names | 2 or more in the last 24 hours | One loss has its time in the state already; several mean a bad cable or a bad module (#28) |
| Rows of each ranking on a wall | 10 from 1366 x 768 up | Nobody scrolls a wall (#30) |
| How long a page waits for a save before it says that vakr has not answered | 4 s | Longer than a slow save, and short enough to act (#24) |

**The overview** (#1 to #7; UI-008, UI-009, UI-014, 12.2; the owner, 2026-12-24).

1. **Two views, with a switch on the page:** **Names** (at first) and **Squares**. The address holds the view (`view=names` or `view=squares`), so a link shows what its sender saw. With none in the address, the browser's last choice counts, as in E.59 #2. The switch changes one block; every other block stands under both.
2. **Names lists the devices in trouble by name,** the worst first: the state in few words (E.59 #5), the device, its site, the loss and the delay as each collector sees them, since when, and the last 24 hours as a strip. Three or more devices of one site with the same fault are one line, such as "8 devices, Down", which opens. Devices that are Unknown for one reason, such as a collector in trouble, are one line over all sites, and stand last: that says nothing of the devices (invariant 2). The lines come from `GET /site-summaries`, which names at most 12 devices for each site. So one site with 171 switches down never pushes another site out of the list. Where a site has more than the names, the line says how many more, and opens the site. **No line moves while a person is in the list** (#12): a line that is over stays, marked "not in the new list", and a new line stands last.
3. **The strip has one bar for each collector,** never joined (MPOS-008), with the five states, shapes and words of E.58 #4. Loss and delay come from `GET /latency` for the devices in sight. Without them a row says "—" and why, never 0. Since when is given for a device that is Down (E.56 #11); for another state nobody knows it, and the cell says so.
4. **Squares shows the network by site,** each site as large as its trouble. A site with no trouble is one square, in a row with the sites of its size. A site in trouble has a tile. With up to 60 devices, the tile has a square for each device: a large one in trouble, a small one for the others. With more, it has one bar for the whole site and then a line for each kind in trouble, with its devices as squares, or their number when there are more than 8. The site with the most devices Down comes first. Devices that nobody can judge are counted apart, such as "2 of 6 in trouble, 1 unknown", for a collector in trouble says nothing of them (invariant 2). The page of the site says the same count. **The line above counts the sites that have a device,** and the devices without a site apart: "57 devices: 56 at 4 sites, 1 without a site." The line above the small squares names what they stand for, as many as there are: sites with no trouble, sites without a device, and the devices without a site. A custom page says the same of the same devices.
5. **One read draws the board:** `GET /site-summaries`. A tile of up to 60 devices also asks `GET /devices` once for the names of its site, and again only when the trouble there changes. At most 12 tiles are drawn at first.
6. **Every square has a sign and a name** (UI-011). The sign is the API's icon, so no state is told by its color alone. The name, the state and the reason are what a screen reader hears, and they stand in one line above the board for the square under the pointer or the keyboard. A tile is one stop of the Tab key, and so is a row of sites without trouble. The arrow keys go from square to square; Home and End go to the first and the last. A square opens its device or its site. No tile and no square moves while a person is on the board (#12). A square shows its new state at once, also a site that gets trouble in the row of the quiet ones.
7. **Every block of before is there:** the counts by state, in one strip, with the counts of fresh, stale and never observed devices; the High-priority interfaces and the WAN circuits; the top use and errors with their windows; the recent events; the collectors, the spool and the databases; and the quick filters, now under **Browse**, which opens. `GET /overview` gives its WAN circuits as the WAN page has them: down first, then the fullest (E.59 #8). **Each count by state opens the list of the devices that it counts.** `GET /devices` and `GET /latency` have the filter `state` for this: `down`, `degraded`, `unknown`, `maintenance`, `ok` and `not_polled`. A device is in one of them. A device in maintenance is not counted as "not polled", for vakr still collects its data (E.2 row 2). **"Circuits over 80%" counts what is full now:** a circuit that is up, with a use from a fresh sample. The last use of a circuit that is down says nothing of now. With more circuits than the page has read, the count ends in "+". The recent events and vakr's health stand side by side below the rankings, and the table of vakr's health no longer scrolls sideways at the widths of E.58 #1.

**One site** (#8 to #14; UI-009, 12.1; the owner, 2026-12-24).

8. **Each site has a page,** `/sites/{uuid}`, for everybody who is signed in: the name with the worst state in words, the region, the code, the organizations that hirdir gives its devices, and the local time in the site's time zone; the links to its record in hirdir, and to its devices and interfaces as lists. **Its WAN circuits stand first.** A site that has none, or whose devices nobody polls, says so in words. vakr has no address of sunstone, so it has no link there.
9. **The devices stand in two views, with a switch:** **Split** (at first) has the list at the left and the chosen device at the right. **Rows** is a table in which a press opens a device in its place. The address holds the view, the order and the chosen device; the browser keeps the view. The page reads the site's devices from `GET /devices`, in pages of 500, and says when there are more than 2,000.
10. **A site with more than 30 devices is folded.** First come the devices in trouble. More than five of one kind with the same fault are one line, which opens. The key devices with no trouble follow, and then one closed line for each kind. **Devices that nobody polls stand last, in lines of their own,** such as "○ 40 devices, not polled: Disabled". They are in no trouble, and nobody knows that they are OK. An open line shows 25 devices at a time. **Find** looks through all of the site's devices and opens every line with a hit. A line that is closed says how many it holds and that none of them is in trouble, or not polled, so nothing is hidden without a word.
11. **Beside a chosen device** stand its state and since when, its address, kind, tags and comment, a ping strip for each collector, the delay graph of 24 hours, and its first interfaces in the order of E.42 #4. **Open device** goes to its page. **The device stays while the pointer or the keyboard is in its panel, and while a box is open there** (#23). So no refresh puts another device under the hands of a person, even when another one gets worse or this one leaves the site.
12. **Three orders:** **Worst first** (at first), **Our order** and **Name**. Worst first is the API's order (E.60 #23), so our order decides among equals. **The list keeps its order while a person is in it:** while the pointer is over the list or the keyboard is in it, a refresh changes the values and moves no row. A line says that the order is held, and the new order comes when the person leaves.
13. **`GET /devices` gives each device its `kind`,** by the rule of E.60 #17, for the page of a site groups by it. It is `null` where nobody knows it, and the page then says "Kind not known". The list reads the hardware for its columns already (E.49 #1), so it costs no read.
14. **The state is narrow in these lists** (E.59 #5): "✖ Down" in red; for a degraded device the triangle with its reason. The device's name has the room. In **Split** the loss and the delay go under a name that needs the whole width. **A name in a narrow place never loses the letters that tell it from the others** on the page, here and in every list and block, also on a wall. The domain that all the names on the page share is left out, unless two names would then read the same. Where the rest is still too long, the part that is like other names gives way to "…". The title has the whole name, and a screen reader hears it whole. This amends E.59 #4 and #13: "about 45 characters" is without that domain.

**Our order by hand** (#15 to #18; UI-005, LIFE-007, SEC-018; the owner, 2026-12-24).

15. **One control arranges every list.** **Arrange** gives each row a handle to drag, **Up**, **Down** and **Move to place**. On the handle, Space or Enter lifts the row, the arrow keys move it, Space or Enter puts it down, and Escape puts it back. Each step is said aloud. **A dragged row stands where the pointer is, also where it is let go:** past the last row is the last place, and above the first is the first. While a row is held near the edge of the window the page scrolls, by a mouse and by a finger. A row moves only inside its group: the key devices or the others at a site; at a device, the interfaces of one tier, with the sticky ones and the WAN circuits as groups of their own (E.42 #4), because a number orders nothing else. At a site a star marks a key device.
16. **A move is saved at once, in one request, all or nothing, with Undo.** The page sends the numbers that must change and no others: a number between its two neighbors where there is one, else new numbers from the first place on in steps of 10. A row behind the last number needs none, for the rest follow by name. **Undo** puts the numbers of before back, under the same check. The number stays what is stored and stands beside the row, as `inventory.toml` and the command line have it; nobody types it on the page any more (replaces E.49 #14, E.59 #15 and the page's half of E.59 #14). **Clear our order** takes every number of the list away, in one request, so that the standard order comes back. **Undo** brings ours back. The stars stay, because a mark is no number.
17. **The request names what the page showed** (`seen`; E.56 #18, E.60 #21). From the moment that a row is lifted the list keeps the rows as they stood then. The place and `seen` both rest on them, so a change that came meanwhile is refused and never written over. When somebody else changed one of those numbers, nothing changes. The page names the rows, also a device that left the site, reads the order again and shows theirs. The move is then made again, with both in sight. Any other refusal, such as that of `inventory.toml` or of a peer, is shown with its reason, and the row goes back.
18. **In a list that is sorted another way the control is off and says why,** and offers to show our order. A list by name or by trouble has no place that a person could mean.

**Places are links** (#19 to #22; UI-009, UI-017, 12.1; the owner, 2026-12-24).

19. **The page of a site, a device and an interface starts with its place:** region, site, device, interface, each a link. A region leads to the page **Sites**, at that region. The links to the lists of a site or a region stand on their pages.
20. **The time range goes along:** a link from one of these pages to another keeps `range`, or `start` and `end`.
21. **Previous and Next go through the list that a person came from,** in its order, and name it: "Worst first at Dallas DC1, 3 of 47". The list is noted in the browser's tab when a row of it is opened, and nothing is sent to vakr. The page notes its own entry in the browser's history, so Back and a reload keep the buttons. A page that was opened by a search or by its address has none, also when the list holds it. A browser without the Navigation API can't tell the two apart, and shows them.
22. **A search with one hit opens it,** in the place of the page of results, so **Back** leads to where the search began. A site opens its own page. Several hits, or a kind with more hits than shown, are listed as before.

**Values in place** (#23 to #25; META-007, META-013, SEC-006, DB-003, UI-011; the owner, 2026-12-24).

23. **The comment and the tags of a device and of an interface are changed where they stand,** by operators and admins (E.56 #15). A press on the value opens a box. Enter saves, and so does leaving the box; Escape leaves the value as it was. A value that was not changed sends nothing. After a save the page says so, with **Undo**. **The box belongs to the record that it was opened on, for good:** the text, and its Undo, go to that record, whatever the page shows by then. A box that the page takes away never saves.
24. **A refusal stays at the value, with the text that was typed.** The reason stands under the box, and the box stays open. **A way that would take the box away waits for the save:** a link, a search, **Sign out**, another device of the list, another view or order, and a line that closes. When vakr takes the text, the way goes on. When it does not, the page stays, says why, and offers **Leave without saving**. After 4 seconds without an answer it says so, and offers **Leave now**. The browser's **Back** leaves no box, so it saves nothing: the page stays and asks. A reload and a closed tab ask in the browser's own words. The way to the sign-in page is not held, for the session has ended.
25. **An old record says so** (DB-003). When somebody else changed the record in the meantime, nothing is saved. The page reads it again and shows their value beside what was typed; Enter then saves over it, as a choice made with both in sight. An **Undo** that is refused for the same reason shows their value too. The forms stay for everything else.

**The wall** (#26 and #27; UI-013, DASH-T06; amends E.31).

26. **The overview on a wall is one screen,** from 1366 x 768 up, and never scrolls: the counts; the names of the devices in trouble, or the squares with `view=squares` in the address; the WAN circuits, the High-priority interfaces, the top use and errors, the events, and the health of vakr. Each block shows as many rows as fit, the worst first, and says how many more there are: devices or sites, and not lines, for one line can stand for hundreds of devices. **The names give way before the state and the use,** as #14 has it, and in a narrow block the port goes under the device. **An event says what happened first,** then the device, and then the port and the reason: "20:36 went down hou-dc1-core-sw-01". An old value says "(stale)" once in its row. The other displays have more rows of each list (#30).
27. **It reads two answers for each refresh,** the overview and the sites at a glance, where it read one. The strips and the delays are left out there, for they would add two more.

**After the review** (#28 to #32; UI-011, UI-013, UI-014, UI-015, RATE-008, API-005; the owner, 2026-12-24).

28. **A port that lost its link several times says so on its own page,** in words: "lost its link 4 times in the last 24 h". The rule is that of the events (E.56 #8 to #12): two collectors that saw one loss count it once, and a port that a person shut lost nothing. `GET /interfaces/{uuid}` has the number as `links_lost`. It is `null` when vakr cannot read its telemetry, and the page then says nothing of it.
29. **The bar of use stands beside its number, or it is left out.** It never goes above the number, for then the use of one direction stands on the line of the other. The number has the value, so nothing is lost with the bar.
30. **Every display of the wall is one screen** (amends E.31 and E.59 #13). WAN and High priority show as many rows as fit, those that are down first, and say how many more there are: "and 9 more circuits". Rankings shows all ten rows of both rankings. There the port stands under its device, "partial" stands beside the port where samples are missing, and the number of samples and the source of a capacity are left out. No word and no name of a port breaks. The pages have everything.
31. **One outage has one start time on a page.** The state of a device has the time of the poll that found it down, and the ping strip has steps. So the words of a strip whose last steps have no answer take the time of the state, when the two are one outage. A window that has ended keeps its own times.
32. **A warning names what it is about,** by the label of its box: "Warning: SNMP credential: not set; SNMP polling will fail". It read "Warning: not set".
### E.63 Custom pages: the drawing, the editor and the plots

This round gives custom pages (ADR-041, E.61) their pages in the web UI: every kind of section is drawn, an editor stands on the page itself, and the plots of devices, the ping graph, the graphs of the sites and the stacked bands are there. The decisions: the page (#1 to #8), the editor (#9 to #13), the plots (#14 to #20 and #28), graphs of ping, traffic and states (#21 to #24 and #29), the settings and the wall (#25 to #27), and what custom and standard pages share (#30 to #32). It adds no option, no table and no migration.

| Setting or bound | Value | Why |
|---|---|---|
| Requests for graphs and plots that run at one time | 4 | E.61 #16 (#3) |
| Sites, or interfaces, whose graphs one request reads | 6 | Three rows of half the width: about what a window and its edge show (#3) |
| Points of a graph of the full width, of half the width | 300, 150 | The first is the grid's own most (E.60); a graph of half the width is about 600 px wide (#3) |
| How near the window a graph is read and drawn | 200 px | As a card's (E.52) (#2) |
| How far from the window a drawn graph is taken away again | 1,000 px | A page of 172 graphs keeps few of them in memory, and a short way back is still drawn (#2) |
| Steps of the slider | at most 288 | Five minutes of a day (#6) |
| Graphs whose values the slider says | 6 | A person who hears the page can follow no more (#6) |
| Height of a graph: low, middle, high | 110, 170, 260 px | The owner's mock-up (#5) |
| Height of a plot: low, middle, high | 360, 480, 640 px | The same (#5) |
| Pause after the last key before a preview is asked for | 400 ms | One request for a word, not for each letter (#10) |
| Devices of a scatter plot | 40 | The owner: "a few dozen devices versus hundreds" (#16) |
| Bars, columns and lines of dots that are drawn first | 20, 24 and 18 | What a window shows; the rest comes with a button (#18) |
| Distance of a plot by latency | logarithmic, 1 to 300 ms; to 1,000 or 3,000 ms while a delay needs it | A line of 2 ms and one of 200 ms both have room (#15) |
| Names in a radar | 7, of which at most 3 are of devices that give no answer while others stand out | More of them cover the marks; a cross at the edge is seen without a name (#15) |
| A wide spread | 3 or more of the last 20 steps of 15 minutes far from usual, or jitter that is shaky now | Decided with the review of 2026-12-24 (#28) |
| Circuits of one site that the editor looks at | 50 | More than a stack ever holds (#9) |
| A page with the ping and one WAN circuit of 86 sites (172 graphs): the first graph | under 10 s | Measured 0.95 s on 2026-12-24, in headless Chromium against the seeded server (#2) |
| The same page: requests before a person scrolls, for the whole page, and at one time | at most 6, 30 and 4 | Measured 4, 30 and 4 (#3) |
| The same page: graphs in memory at one time, and the memory of the script | at most 48 canvases, under 150 MiB | Measured 28 canvases, and 20 MiB after the last site (#2) |

**The page** (#1 to #8; UI-004, UI-010, UI-011, UI-014, DASH-010, DASH-T06, MPOS-008).

1. **A section is drawn by the component of the standard page,** never by a second copy. Where a page had the drawing inside itself, it moved into a component that both use. A kind that this release does not know is one line of words, with its name.
2. **A graph lives while it is near the window.** It is read and drawn when it comes near, and taken away when it is far, so the memory of a page does not grow with its length. Its room stays, so nothing jumps. **Every section waits in the same way.** A plot or a graph goes away again when it is far. A table, a list of graphs or the facts of a device stay once they were near, for they read little, and paper has them wherever they stand. What has the keyboard is never taken away. The reader's choices are kept for the page, under the page, the kind, the title and the drawing of the section. So they come back with it, and go with it when another person moves it. What was read stays for a short time, so a way back asks nothing anew.
3. **At most four requests at a time,** in the order in which the graphs came into sight. A graph that goes away before its turn asks nothing. Sites and interfaces are read in groups. A window of more than 7 days is read one by one, because the routes for several subjects end there (E.60 #10).
4. **`squares` and `strips` get the state of each device in the answer** (`selection.devices[].status`), merged over the positions by the server (MPOS-007). The browser never merges two collectors by a rule of its own. This amends E.61 #13; every other section leaves the field empty. **These two always have every device of a site.** The one that stands for a site is one that answers, so it would hide those that are down, and the page would say that no site has trouble. A stored "one" or "two" counts as "all" there. A device of `strips` also has since when, its kind and its place, and the answer has the sites of the chosen devices for `squares` (#31).
5. **Three heights and two widths.** A graph and a plot have heights of their own. On a screen that is less than 60 rem wide, a half is a whole. A table in half the width leaves out the columns that a person needs least, such as the capacity, so nothing scrolls sideways on a laptop (UI-011). In the full width it has them all.
6. **One slider moves the mark on every graph** of the page. Each graph says its values at that moment beside its name, and the slider says those of the first graphs in sight and how many more there are. The small cards of pinned interfaces follow it too, and have no slider of their own there. This amends E.58 #13 for custom pages. The slider goes in even steps over the window, whatever the graphs hold.
7. **Every graph of a page has the same window, to the second.** It ends at the time of the page's own answer, on a whole minute. So graphs that load at different moments still stand exactly under each other, and a refresh moves them together. The room at the left and at the right of the plot is one for the whole page: where one graph has the loss axis at its right, all leave that room.
8. **A page refreshes at its own interval:** the page, and the graphs that are near the window. When a refresh fails, the window stays where it was and the page says so. A section that reads the route of a standard page itself, such as the hardware of a device, refreshes as that page does. **An old answer stays on the screen only for the same subject:** the same device, interface, circuit or site, seen by the same collector. This holds for every read of the web UI, not only here. A list whose filter changed keeps its rows, because each row names its device. While another device's page is read, the name of the page and the way to the devices stay, and no value does. What is about one device is made anew for the next one, so an open box or typed text never goes along.

**The editor** (#9 to #13; SEC-006, SEC-018, DB-003, UI-011).

9. **The editor is the page itself,** at `/dashboards/{uuid}/edit`, for operators and admins. Each section has its controls above what it shows. The answer names each term of a selection (`selection.terms`), so a chip shows the name of today. **Nothing that was chosen goes without a word.** Back from a new page asks first. Enter in a box takes only a choice that answers the typed text, and waits for it. The circuits of a site are added to those that are there; when they do not all fit in four, none is added and the page says why. A rule for the interfaces that takes no devices puts the devices aside, and a way back brings them again. A change of the drawing sets the choice that fits it. Squares and strips offer no choice of devices for each site (#4). Enter takes the first choice: a pattern that was typed with `*` or `?`; else what has the whole text as its name, a site or a region without the path beside it; then the others that fit. The text as the start of a name stands last, for nobody typed a pattern and it may match nothing.
10. **A preview follows the typing.** The sections that are complete go to `POST /dashboards/preview`; one that is not says what it lacks. A refused preview keeps the last good one, and says why.
11. **A section moves in three ways:** by its handle with a pointer, with the arrow keys on that handle, and with two buttons. Each move says the new place. **Remove** takes a section off at once, and **Undo** stands in its place until the page is saved.
12. **A version clash keeps what was typed.** The editor stays open with the draft. A person can save it as a new page, or reload, which shows the version of the other person and drops the draft. When someone deleted the page, the draft can still be saved as a new one.
13. **A copy starts from a template** (E.61 #18) or from another custom page. It opens in the editor and is stored with the first **Save**. The overview and the page of a site have the button **Copy to a custom page** in their head. The device page has it at its foot, beside the links to the pages for any device, because its head has no room at 1265 px. Only operators and admins see it, and nobody on a wall display. The copy of a site has the site's facts, its WAN circuits, and its devices as the table with strips, the worst first, as that page has them, then as dots and as squares. It has no second list of the devices in trouble (amends E.61 #18). The list of pages offers the same for each standard page.

**The plots** (#14 to #20; E.60, MPOS-008, WEB-T09).

14. **East, West and Both** stand on a section when two collectors give data. With one there is no choice, and one line says whose data these are, and why the other is silent. A person who only looks changes the drawing for themselves; the page keeps the choice of its maker. The words under a plot count what the drawn collectors see (`selection.latency_each`). Both never makes an average: the radar and the dots draw two marks with a line between them, the bars stand one under the other, and the map is two maps in which a site has the same angle.
15. **Distance is latency** in the radar and the map, and no coordinate is asked for. The angle is only the place in the list: by region, site and name. A mark stands at the median of the last three polls, the figure that E.60 judges, so one slow poll moves nothing. A device that gives no answer stands at the edge with a cross, never at a delay. A map draws one device for each site, the best and the worst two, or all; and any reader can turn to one site alone, with every device of it. The numbers beside a site count all its devices, also those that are not drawn. The names go to the devices that moved, before those that are down; at an edge a name moves inside the drawing. A name is measured in the font of the page, for a guess from its letters cut a name at the edge. It is written by the rule of E.62 #14, in every plot and in every section: without the domain that all names on the page share, and never cut at the letters that tell it from the others. The words of its mark and the title of its link have the whole name. The names of the regions stand outside the circle, where no mark is.
16. **The two scatter plots draw only what stands out,** the worst first, at most 40. "Against usual" draws what is far from its usual delay or gives no answer. "Delay and loss" also draws a loss and jitter; its bottom quarter is for devices that lose nothing, and there the height is how many times the usual the delay or the jitter is. One line says how many devices are within their usual and are not drawn, and how many have no reading. **Within its usual is only a device that was compared** (`counts.as_usual`): each collector with a fresh ping result has a usual figure for it and three polls to judge. "No device stands out" is said only when that is known of every device. Else the plot says what gives no answer, what has no reading, what has no usual figure yet, and what is in maintenance. When telemetry cannot be read it says that, and nothing of the devices. A button draws the normal ones too, in the same 40. A device without a reading, or without a usual figure, has no mark then: at the foot of the plot it would read as usual. Marks that lie on each other have one name, with "and N more".
17. **A shadow or a trail leads from the usual delay to the judged one** for the devices that the admin's settings choose (E.60 #6): the ring stands at the usual delay. Shadow, trail or neither is the reader's own choice, kept in the browser.
18. **Ranked bars and columns put the highest delay first.** Each has a thick mark at the usual delay and a thin line from the lowest to the highest of 24 hours. One that is far from its usual is amber and has the sign ▲ at its number. A section with one device for each site ranks the sites. Devices without a delay have no bar: a line names them. Half the width has 12 columns.
19. **Every plot has its facts as a table,** closed under it, with each device that the plot was given and each collector apart. Shapes tell the collectors and the states apart without a colour: a circle, a diamond, a triangle, a cross and a dashed ring.
20. **One Tab stop for a plot.** The arrow keys go from mark to mark, Enter opens the device, and the mark says its name and its values.

**Graphs of ping and traffic** (#21 to #24; ICMP-009, RATE-004, RATE-008, UI-010).

21. **The ping graph has three colours in one graph:** the delay with its spread, the jitter on the same scale, and the loss on a foot of its own, from 0 to 100%. So a loss never hides the delay. Each collector has a graph of its own. In a graph narrower than 700 px the numbers beside its name leave out the spread, so they keep to one line; the band shows it, and the slider says it.
22. **A graph for each site** names the device that it shows and, apart from it, how many devices of the site need attention and which is the worst. With the WAN circuits, the use of each circuit stands under the ping on the same width and time. The use is the measured rate over the capacity that the answer gives, as in the use graph of an interface (12.6).
23. **Stacked bands** put one to four circuits on each other, the first at the bottom. A moment at which one of them was not measured is a gap for all, because a sum without it would read as less traffic. A circuit without any reading in the window is left out of the sum, and a line says so. **The grey names the circuit that it comes from,** and so does the line above the graphs, with its times: "Grey: no sum, because a circuit was not measured. ACME-7001 12-23 20:20 to 19:20." It names the fewest circuits that explain the whole stretch, so one that missed half an hour of that day is not blamed for it. Three graphs share one scale.
24. **The volume comes from the counters** (E.60 #13): for each circuit and for all, in, out and together, with the share of each and the time that was not measured. The volume of a window longer than 90 days is not counted, and the section says so.

**Settings and the wall** (#25 to #27; SEC-006, UI-013).

25. **The Admin page has the two settings of E.60 #19,** with the version check. Each plot that they change says which moves count.
26. **The wall shows any custom page.** It has no slider, no choices, no link and no button inside a section. A page for any device takes the device in its address (`?device=`), and in a rotation as `dashboard:<uuid>@<device uuid>`. The page shows its own wall address with the device in it.
27. **"Pin to a dashboard" on an interface's page is for operators too,** because they may change every page (E.61 #17).

**Added after the review of 2026-12-24** (#28 and #29; E.60 #3 to #6, UI-002, UI-010).

28. **The rankings highlight a wide spread of the last 5 hours, apart from "far".** The owner asked for sites "that have a recent spread or significant delta from usual". Far is the delta now. A line that swung for an hour and came back is not far any more, and a thin line from the lowest to the highest of 24 hours did not catch the eye. The server judges it (`positions[].spread` of `GET /api/v1/latency`). It counts the steps of 15 minutes in the last 5 hours that are far from the usual delay, by the rule and the admin's setting of E.60 #3 and #4. The spread is wide with three such steps or more, or while the jitter is shaky (E.60 #5). A bar then has a bracket from the lowest to the highest step and the sign ↕, beside or without ▲. The words of the mark and the table have the range, the steps and the jitter, and a line names the devices with a wide spread that the first bars leave out. It does not make a device stand out in the counts, and a device in maintenance has none. The path was read before only for devices with a shadow, and now for each row of the answer: on 600 devices with 5 full hours, 100 rows take 179 ms instead of 146, and 500 rows 403 ms instead of 218.
29. **A graph for each interface can show its packets or its state over time** (`look`: `packets`, `state`). So a custom page has every graph of an interface's own page. The state is the timeline of that page, on the time axis of the other graphs and with their mark. The API keeps 7 days of it, and a longer window says so. This adds two words to widget schema 4, which no release has yet, so stored pages need no change.

**One look and one way out** (#30 to #32; UI-004, UI-008, UI-009, UI-011, DB-003, STATE-005).

30. **One place asks before a page is left** (amends E.58 #18 and E.62 #24). A form asks: "Leave this page? What you typed is not saved." The page editor, the forms of a device and of an interface, and a state that is chosen and not saved are such forms. A box that is changed in place saves first, as E.62 #24 has it. The app holds a navigation at one place for both, so a page with both asks once. A yes is for the whole page: nothing asks again. Another range or another view of the same page keeps a form and asks nothing. Another device on a page for any device takes the form away, so it asks.
31. **Squares, names and strips are the components of the standard pages,** so they look and act the same everywhere. **Squares** are the board of E.62 #4 to #6. The answer has the sites of the chosen devices, each at a glance as `GET /site-summaries` has them (`selection.board`), and the names, so no tile asks for more. A device beyond the first 500 is counted as "and N more". Where the chosen devices are at 12 sites or fewer, each site has a tile, also one with no trouble. So a reader sees every device of a short choice. **Needs attention** has two drawings. `names`, for a new page and for a copy, is the list by name of E.62 #2 and #3, by site, with the lines that many devices share; it names at most 12 devices of a site. `list` has one line for each device, with its next pages, so every device is in reach. A stored section from before this choice opens as `list`: a page keeps what its readers had. The pages of the releases up to schema 3 have no such section, and their **Devices by filters** stay one line for each device. This adds two words to widget schema 4, which no release has yet. **The table with strips** has the rows of that list, over the page's window and for the chosen collectors, with a step of 15 minutes for a day, as E.62 #3 has it. In the full width the strips take the room and each has the name of its collector. In half the width the site stands under the device's name, since when is left out, and the key stands above the table. On a wall display nothing opens and nothing is held.
32. **The name of a site leads to its page, and the name of a device to its own,** in every table and every plot. In a plot the arrow keys go through the marks first, and then through the names of the sites. A name beside a mark is a link for the pointer alone, because the mark is the same link. Where an answer has no ID of the site, the page finds it by its name and its region (META-015); until then the name is plain text. Two links of one cell, one above the other, are each 24 px high and take the room of the row's edges, so a row grows by a few pixels at most. On a wall display no name is a link (#26).

### E.64 More interfaces

The owner, 2026-12-25: "raise the 20,000 interface limit". A network of 2,600 devices with 30 ports each has 78,000 interfaces, and vakr held and counted the first 20,000. The lists, the WAN circuits and the rankings lacked the rest and said `truncated`. Collection never had this bound. It adds no option, no table and no migration.

| Setting or bound | Value | Why |
|---|---|---|
| Interfaces that one process holds, counts and ranks, that one read names, and that a section can be paged over (`MAX_INTERFACES` in `domain/paging.py`) | 100,000, a constant | 78,000 is the largest network in view, with a quarter more (#1) |
| Interface annotations in one inventory file, one import and one export; circuits in a bundle | 20,000, unchanged (E.26, E.43) | An export lists what a person set, and the file has 4 MiB (#3) |

1. **One constant holds the bound.** The copy of the inventory (E.29), a ranking (E.28), a read by subject (E.56) and the paging of a section (E.61) had 20,000 each, in four places. They now take one value, so no page can lack ports that another page has. Above it vakr says `truncated`, as before.
2. **An order by traffic or by use compares samples, and builds only the rows of its page** (UI-006, 12.5). It built a row for every port in scope and looked up the state of each, to show 50. It now compares the same numbers, taken from the samples, and reads the states of the page alone. A port without a value is still last, never 0. `attention_utilization` still needs every state in its scope, for its first groups. The nearest rank of a percentile depends only on how many samples there are, so it is worked out once for each count.
3. **The bound of an import and an export stays** (confirmed by the owner, 2026-12-25). An export lists the interfaces with something set, so a large network can stay under it. An export that also lists the interfaces with nothing set is refused above 20,000 rows, and says so.

**Times** (2026-12-25; 2,600 devices at 86 sites, two collectors, 17 minutes of results in staging, on a host that other work shared; median of 1 to 2 runs after a warm one):

| Answer | 18,200 interfaces, before | 18,200, now | 78,000, now |
|---|---|---|---|
| Interface list by priority, by attention | 0.1 s, 0.7 s | 0.1 s, 0.4 s | 0.3 s, 0.9 s |
| By traffic, by use | 1.8 s, 1.8 s | 0.6 s, 0.6 s | 2.7 s, 3.1 s (6.9 s and 7.0 s with the bound alone) |
| WAN circuits | 0.1 s | 0.1 s | 0.1 s |
| A ranking, no scan kept | 0.9 s | 0.7 s | 3.0 s |
| Overview, scans kept | 1.1 s | 0.9 s | 2.1 s; 5.2 s when it scans first |
| Custom page: 1,200 rows; 22 tables | 1.4 s; 2.1 s | 1.4 s; 2.0 s | 2.9 s; 6.4 s |

The first read after a start takes 2.7 s at 78,000, and the copy 117 MB. With the eight scans that a process keeps, it holds 534 MB, under the 1 GB of `vakr-api.service`. Every answer at 18,200 interfaces is the same, byte for byte, as before: each order, WAN circuits, both rankings, the standard pages and 11 custom pages.

**Gaps.** At 78,000 interfaces the orders by traffic and by use, the fullest custom pages and the overview take more than the 2 s of 12.9. A ranking is scanned again for each new minute, so the first overview of a minute waits for it (*made faster by E.65*). Not measured: 30 days of day tables, the web UI in a browser, and more than 78,000 interfaces.

### E.65 Faster rankings

The owner, 2026-12-25: "make the rankings faster next". At 78,000 interfaces (E.64) the first overview of each minute took 5 s, because both rankings scan the last 15 minutes again. No answer changes. It adds no option, no table and no migration.

| Setting or bound | Value | Why |
|---|---|---|
| Longest window that SQLite summarises itself (`QUICK_SPAN_US`) | 15 min, a constant | The default window (DASH-003), and the only one short enough at a poll each minute (#1) |
| Finished rankings, and reads of their drops, kept per service (`RANKING_ROWS_KEPT`) | 32 of each, a constant | Both rankings, two collectors and a few scopes; at most 100 rows and 100 excluded names each (#2) |

1. **SQLite works out a window of 15 minutes, exactly** (E.17 #13, DASH-T01, DASH-T02; `ranking_quick.py`). The scan handed every sample to Python as text. Below 20 samples the nearest-rank p95 is the largest sample, so `max()` has it. The packet total is rounded to whole packets, so SQLite's sum decides it too, unless it lies within one part in 10^14 of a half. An interface with 20 samples or more in a direction, or with such a total, is taken from the full scan, by name when there are 500 or fewer. A window with a projected unit (E.28) takes the full scan as before.
2. **A finished ranking is kept** until its window or the inventory changes. Its key holds the scan, the collector, the stamp of the inventory, the scope and the limit. The drops beside the errors (E.57 #15) are kept for the same window and interfaces. A read of them that failed is not kept, so its note goes away with the next answer.
3. **Those who ask at one time share one scan** (`query/kept.py`). Each request of a new minute started a scan of its own. Now the others wait for the first one. A scan that fails is not kept, and each one that waited tries by itself.

**Times** (2026-12-25; the networks of E.64; median of 3 runs):

| Answer | 18,200 interfaces, before | now | 78,000, before | now |
|---|---|---|---|---|
| A ranking of use, new minute | 0.7 s | 0.4 s | 3.2 s | 1.6 s |
| The same, scan kept | 0.05 s | under 0.01 s | 0.6 s | 0.01 s |
| Overview, new minute | 1.5 s | 1.2 s | 5.0 s | 3.3 s |
| Overview, scan kept | 0.9 s | 0.7 s | 2.1 s | 1.2 s |

Both rankings are the same, byte for byte, as before at both sizes: four windows, two collectors, and 10 and 100 rows. The results were all in staging, so the windows of 1, 6 and 24 hours held 17 minutes.

**Gaps.** The first overview of a minute still takes more than the 2 s of 12.9 at 78,000 interfaces. About 1.6 s of it is the scan. A device polled more often than every 45 seconds has 20 samples or more in 15 minutes, so its ports take the full scan. A network with more than 500 such ports gains nothing from #1, and pays for both reads.
