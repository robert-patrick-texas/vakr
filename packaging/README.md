# packaging

Sources for the vakr `.deb` (blueprint 28.6, ADR-025). The package installs everything under `/opt/vakr`, with a bundled Python 3.15 and a locked virtual environment. Only OS integration points live elsewhere. Build with `make deb` and test with `make package-test`; the [release guide](../docs/development/release.md) explains both, and the [installation guide](../docs/operations/install.md) is the operator's view.

| Path | Purpose |
|---|---|
| `nfpm.yaml` | Package spec. Format-neutral at the top, Debian specifics under `overrides.deb`, so the later RPM adds `overrides.rpm` (PKG-006). |
| `Dockerfile` | Builder image: `ubuntu:26.04` plus uv and nfpm pinned by digest and version, lintian, and systemd |
| `build-deb.sh` | Host entry point (`make deb`): stages the source, derives the versions, and runs the container build |
| `container/build.sh` | Inside the builder: interpreter, venv, defaults, share files, the web UI, the SBOM `vakr-sbom.cdx.json` (SEC-017), bytecode, checks, nfpm, and lintian |
| `build-constraints.txt` | Hashed pins for the wheel build backend |
| `systemd/` | `vakr.target`, `vakr-collector.service` (6.2, [collector guide](../docs/operations/collector.md)), `vakr-api.service` (6.2, [API guide](../docs/operations/api.md)), `vakr-inventory.service`, `vakr-inventory.timer` (META-022, [inventory guide](../docs/operations/inventory.md)), `vakr-update.service`, `vakr-update.timer` (UPD-003) |
| `sysusers.d/vakr.conf`, `tmpfiles.d/vakr.conf` | The `vakr` user and groups, and the directories with their modes |
| `scripts/deb/` | `postinst`, `prerm`, `postrm` (PKG-003, PKG-005, CFGM-005) |
| `templates/config.toml` | Fallback `/etc/vakr/config.toml` when `vakr config template` is unavailable |
| `examples/` | Optional files operators install by hand, never packaged: the collector-only `CAP_NET_RAW` drop-in for hosts that cannot enable unprivileged ICMP ([ICMP operations](../docs/operations/icmp.md), ADR-023) |
| `release-signers` | Trusted release keys in `allowed_signers` format; a placeholder until the owner adds the key |
| `lintian/vakr` | Lintian overrides, each with its justification (PKG-004) |
| `copyright` | Debian copyright file covering vakr and the bundled runtime. It names every Python package and bundled npm package the `.deb` ships; `make licenses` and the web licence check fail when one is missing |
| `licenses.json` | The one licence allow list of the Python and npm packages (QG-008): `shipped` for what the `.deb` ships, `tools` for build and test tools, `declared` for a Python package whose metadata names no licence the check can read, and `runtime` for the bundled CPython and the libraries linked into it. `tools/sbom` and `web/scripts/check-licenses.js` read it ([release guide](../docs/development/release.md#licences-and-the-sbom)) |
| `package-test.sh`, `container/*-test.sh`, `container/Dockerfile.systemd` | Container install, upgrade, removal, and systemd tests. `container/systemd-test.sh` (units, API, web UI, timers, self-update, removal) and `container/systemd-upgrade-test.sh` (upgrades with apt, refused files) run side by side, each on a booted node of its own |
| `container/testlib.sh`, `container/jobs.sh` | What these tests share: the checks inside a container, and the jobs that run side by side on the host. The system tests in `tests/system/` use them too |
| `tests/` | Fast static checks of these files, run first by `make package-test` (`uv run pytest packaging/tests`) |

Rules for changes here:

- A new service unit joins the target with `WantedBy=vakr.target` and `PartOf=vakr.target`, so the upgrade restart and removal stop reach it. Add it to `UNITS` in `src/vakr/service/units.py` and to `SERVICES` in `postinst`, so updates clear its start limit and check that it runs. A unit outside the target must be added to `prerm`. `vakr-update.service` must never join the target, because the update restarts it.
- A unit keeps its name. Self-update checks that each unit that ran before the update runs after it, so a renamed unit would make every update roll back (Appendix E.14 decision 7).
- New lintian overrides need owner approval and a written justification, and must be confined to `/opt/vakr`. `tests/test_packaging.py` enforces this.
- Nothing in `/etc` is ever a dpkg conffile (CFGM-005).
- A script that boots a systemd test node passes `"${ICMP_RANGE_OPT[@]}"` and `"${NO_KEYS_OPT[@]}"` from `container/testlib.sh` to its `docker run`, as `package-test.sh` and `github-update-test.sh` do. The second keeps the node from taking kernel keys, which are few for a user of the host: with none left, no container starts (Appendix E.91 #7). The first sets `net.ipv4.ping_group_range` in the node, which the collector's startup check needs (ICMP-012). Docker leaves the range at the kernel default when Docker itself runs in a user namespace, such as nested in an unprivileged LXC container, and the collector then stops with exit 78. A packaging test keeps both options on every such node.
