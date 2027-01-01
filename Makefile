# Quality gates (blueprint section 17.8). CI runs `make check`; run it locally
# before pushing. Every target runs through uv so the locked toolchain is used.
SITE ?= _site
TY_PATHS := --extra-search-path tools/md2html --extra-search-path tools/snmpsim \
	--extra-search-path tools/fieldkit --extra-search-path tools/sbom

.PHONY: check fmt lint types test loc version docs docs-check shellcheck

# Every gate of `make check`. `audit` and `web-audit` (QG-008) are the gates that need the
# network, to read the vulnerability databases. `web-check` and `web-audit` share the
# `npm ci` stamp, which one make run builds once for both.
GATES := lint types test loc version docstrings docs-check web-check web-audit audit licenses \
	shellcheck

# The gates run side by side, so `make check` takes as long as its slowest gate. -k runs
# every gate even when another fails, so no result hides another, such as a newly
# published vulnerability; any failed gate fails `make check`. --output-sync prints each
# gate's output in one piece when it ends. The tests' worker count is measured first:
# once the other gates run, their load would make the host look busy (Appendix E.40).
check:
	@workers='$(TEST_WORKERS)'; \
	[ -n "$$workers" ] || workers=$$($(TESTRUN) --print-workers) || exit; \
	$(MAKE) -j -k --output-sync=target --no-print-directory TEST_WORKERS=$$workers $(GATES)

fmt:
	uv run ruff format .
	uv run ruff check --fix .

lint:
	uv run ruff format --check .
	uv run ruff check .

types:
	uv run ty check $(TY_PATHS)

# Every tracked shell script (QG-015, Appendix E.49): each *.sh file and each file whose
# first line runs sh, bash or dash, such as packaging/scripts/deb/postinst. Every note
# fails, style notes too; a note that must stay is disabled on the line above, with its
# reason. Without shellcheck the gate fails: it never passes unchecked.
shellcheck:
	@command -v shellcheck >/dev/null || { \
		echo "make shellcheck: shellcheck is not installed (apt install shellcheck)" >&2; exit 1; }
	@scripts=$$(git ls-files -z | xargs -0 awk 'FNR == 1 { if (FILENAME ~ /\.sh$$/ || \
		/^#!.*[\/ ](ba|da)?sh([ \t]|$$)/) print FILENAME; nextfile }') || exit; \
	[ -n "$$scripts" ] || { echo "make shellcheck: no tracked shell script found" >&2; exit 1; }; \
	printf '%s\n' "$$scripts" | xargs -d '\n' shellcheck --severity=style

# The tests run on parallel pytest-xdist workers, one per idle CPU within the free
# memory and a cap (QG-013, Appendix E.40). On a busy host with 8 CPUs or fewer,
# tools/testrun waits at most 10 minutes, then starts anyway; a larger busy host starts
# at once. Coverage is combined over every worker. Two gates then read the same data
# file (QG-006). `coverage report` prints the coverage and holds the 90% gate:
# pytest-cov's own report reads every source file twice. tools/check-coverage holds each
# critical module of [tool.check-coverage] to 95% branch coverage (Appendix E.52).
# The two run side by side, as the gates of `make check` do, so the second adds no time
# (it takes 0.4 s, the first 3 s), and -k runs both even when one fails. Either one runs
# alone on the data of the last run: `make coverage-critical`.
# TEST_WORKERS=N skips the load check; TEST_WORKERS=1 runs one process, in file order.
TEST_WORKERS ?=
TESTRUN = uv run python tools/testrun/testrun.py $(if $(TEST_WORKERS),--workers $(TEST_WORKERS))
TY_PATHS += --extra-search-path tools/testrun --extra-search-path tools/check-coverage
.PHONY: coverage-total coverage-critical

test:
	$(TESTRUN) -- -p no:cacheprovider --cov --cov-report=
	@$(MAKE) -j -k --output-sync=target --no-print-directory coverage-total coverage-critical

coverage-total:
	uv run coverage report --fail-under=90

coverage-critical:
	uv run python tools/check-coverage/check_coverage.py

# Between releases: fewer tests when only a tool, a document or a test file changed since
# the merge base with BASE (default origin/main); any other change runs every test
# (QG-014). Not a gate and no coverage: make check runs the full suite.
# docs/development/testing.md gives the rule.
BASE ?=
.PHONY: test-changed
test-changed:
	$(TESTRUN) --changed $(if $(BASE),--base $(BASE)) -- -p no:cacheprovider

loc:
	uv run python tools/check-loc/check_loc.py src tools --exceptions docs/architecture/loc-exceptions.md

# web/package-lock.json is allowed for the same reason as uv.lock: a dependency's own
# version may equal vakr's. web/package.json carries the fixed placeholder 0.0.0.
# contract/netops and web/static/themes are copies that nobody may edit, and they name
# releases of their own.
version:
	uv run python tools/check-version/check_version.py --project vakr --allow CHANGELOG.md --allow uv.lock \
		--allow web/package-lock.json --allow src/vakr/defaults/options.toml \
		--allow 'contract/netops/*' --allow 'web/static/themes/*'

# Docstring sections and Args entries (QG-003); rules in [tool.check-docstrings].
.PHONY: docstrings
docstrings:
	uv run python tools/check-docstrings/check_docstrings.py src tests tools

# OpenAPI document of API v1 (API-008), checked in; tests/unit/api/test_api_openapi.py
# fails when it is stale. Run after changing any route, parameter, or view.
.PHONY: openapi
openapi:
	uv run vakr api openapi --output docs/api/openapi.json

# Opt-in SNMP load check: the 100-device MVP fleet from snmpsim within one 60 s
# interval (blueprint 4.2, 27.2). Takes about 30 s; not part of `make check`.
# `make snmp-load VAKR_SNMP_LOAD_V3=1` polls every device with SNMPv3 authPriv (E.51).
.PHONY: snmp-load
snmp-load:
	VAKR_SNMP_LOAD=1 VAKR_SNMP_LOAD_V3=$(VAKR_SNMP_LOAD_V3) uv run pytest -p no:cacheprovider -s tests/simulators/snmp/test_snmp_load.py

# Generated web output (builds and test reports) is never published, nor is the copy of
# another project in contract/netops. Each page's footer names the release in VERSION
# (VER-001). .github/workflows/pages.yml runs `make docs-check`, so it builds the same site.
DOCS_EXCLUDE := --exclude .claude --exclude web/build --exclude web/build-e2e --exclude web/.svelte-kit \
	--exclude web/test-results --exclude web/playwright-report --exclude contract/netops
DOCS_ARGS = . $(SITE) --title vakr --repo-url https://github.com/robert-patrick-texas/vakr \
	--branch main --release "$$(cat VERSION)" $(DOCS_EXCLUDE)

docs:
	uv run tools/md2html/md2html.py $(DOCS_ARGS)

docs-check:
	uv run tools/md2html/md2html.py $(DOCS_ARGS) --check

# Web UI (ADR-035): a static SvelteKit app in web/. Node and npm are build-time
# tools only (web/.node-version); `make check` runs the web gates as well:
# ESLint (line and function limits, TSDoc, no raw HTML, no inline styles),
# svelte-check, Prettier, Vitest, the OpenAPI type drift check, the production
# build (CSP manifest and the E.31 size budget), and the licence allowlist.
WEB_STAMP := web/node_modules/.package-lock.json
.PHONY: web-install web-check web-build web-e2e web-audit

$(WEB_STAMP): web/package.json web/package-lock.json
	cd web && npm ci --ignore-scripts

web-install: $(WEB_STAMP)

web-check: $(WEB_STAMP)
	cd web && npm run lint && npm run check:svelte && npm run format:check && npm test \
		&& npm run check:api && npm run build && npm run licenses

web-build: $(WEB_STAMP)
	cd web && npm run build

# End-to-end tests (WEB-T01..T12) in Chromium against a real `vakr api serve` on
# seeded SQLite databases (tests/e2e), on several Playwright workers, with fresh
# servers for each spec file (blueprint E.40 decision 5). They run in a container
# with no network (tests/e2e/container/run.sh), so containers that start and stop
# on this host cannot break them. VAKR_E2E_CONTAINER=0 runs them on the host,
# as CI does: install the browser once with `cd web && npx playwright install
# chromium`. E2E_ARGS goes to `playwright test`, for example a spec file.
#
# The servers serve web/build-e2e, a copy of web/build: `make check` builds web/build
# again, and a page then answered 404 while the tests read it (Appendix E.94). So only
# web-e2e-build must not run beside `make check`; web-e2e-run may.
VAKR_E2E_CONTAINER ?= 1
E2E_ARGS ?=
.PHONY: web-e2e-build web-e2e-run
web-e2e: web-e2e-build
	@$(MAKE) --no-print-directory web-e2e-run

web-e2e-build: web-build
	rm -rf web/build-e2e
	cp -R web/build web/build-e2e

# This builds nothing, and an old copy would test old pages and pass: so it refuses one.
web-e2e-run:
	@[ -d web/build-e2e ] && [ -z "$$(find web/src web/static web/scripts web/vite.config.ts \
		web/package-lock.json -newer web/build-e2e -print -quit)" ] || { \
		echo "web-e2e-run: web/build-e2e is missing or older than its source; run make web-e2e" >&2; \
		exit 1; }
ifeq ($(VAKR_E2E_CONTAINER),0)
	cd web && npx playwright test $(E2E_ARGS)
else
	tests/e2e/container/run.sh $(E2E_ARGS)
endif

# Known vulnerabilities in every npm package, the bundled runtime ones among them
# (QG-008, SEC-017): high or critical fails. One scan: a second of the runtime ones
# alone could never fail after this one passed (E.49 #37).
web-audit: $(WEB_STAMP)
	cd web && npm audit --audit-level=high

# Toolchain and dependency currency (TOOLS-001, TOOLS-002); run before every
# release. Informational by default; UPDATES_FLAGS=--fail-on-outdated gates.
UPDATES_FLAGS ?=
TY_PATHS += --extra-search-path tools/check-updates

# Known-vulnerability scan of every locked runtime and development dependency
# (QG-008). Justified exceptions go in AUDIT_IGNORE: one ID per line followed
# by a "# reason" comment. check-updates reports when PIP_AUDIT falls behind.
PIP_AUDIT := pip-audit==2.10.1
AUDIT_IGNORE := tools/check-updates/audit-ignore.txt

.PHONY: updates audit licenses

updates:
	uv run tools/check-updates/check_updates.py $(UPDATES_FLAGS)

audit:
	@awk '!/^[[:space:]]*(#|$$)/ && !/#[[:space:]]*[^[:space:]]/ \
		{ print FILENAME ":" FNR ": add a # justification"; bad = 1 } END { exit bad }' \
		$(AUDIT_IGNORE)
	@set -e; reqs=$$(mktemp); trap 'rm -f "$$reqs"' EXIT; \
	uv export --frozen --format requirements-txt --all-groups --no-emit-project \
		--quiet -o "$$reqs"; \
	uvx $(PIP_AUDIT) --strict --disable-pip --require-hashes --progress-spinner off \
		-r "$$reqs" $$(sed -e 's/#.*//' $(AUDIT_IGNORE) | awk 'NF { print "--ignore-vuln", $$1 }')

# The licence of every Python package the .deb ships (QG-008, Appendix E.52): each passes the
# one allow list, packaging/licenses.json, which web-check's npm licence check reads too, and
# packaging/copyright names it. The packages are uv.lock's, without the development and tools
# groups: the export reads its flags from packaging/container/build.sh's SHIPPED, the one
# place that says what the .deb installs. Their licences come from the development
# environment's metadata. A failed export leaves the check no input, so it fails.
SHIPPED = $(shell sed -n 's/^SHIPPED=(\(.*\))$$/\1/p' packaging/container/build.sh)

licenses:
	@test -n "$(SHIPPED)" || { echo "licenses: no SHIPPED=(...) in build.sh" >&2; exit 1; }
	uv export $(SHIPPED) --format cyclonedx1.5 \
		| uv run python tools/sbom/sbom.py check --python-bom - --policy packaging/licenses.json \
		--copyright packaging/copyright

# Secret scan of every tracked file: the current-tree half of QG-007 (CI's
# gitleaks-action scans pushed commits, but only first-parent ones, so commits
# that arrive on a merged branch were never scanned). The tracked files are
# copied out first, so ignored build and test output is not scanned. Needs
# docker; CI runs it too. Rules and the reasoned allowlist: .gitleaks.toml.
GITLEAKS_IMAGE := ghcr.io/gitleaks/gitleaks:v8.30.1@sha256:c00b6bd0aeb3071cbcb79009cb16a60dd9e0a7c60e2be9ab65d25e6bc8abbb7f

.PHONY: secrets secrets-history
secrets:
	@set -e; tree=$$(mktemp -d); trap 'rm -rf "$$tree"' EXIT; \
	git ls-files -z | tar --null --ignore-failed-read -T - -cf - | tar -xf - -C "$$tree"; \
	docker run --rm -v "$$tree:/scan:ro" $(GITLEAKS_IMAGE) dir /scan \
		--config /scan/.gitleaks.toml --redact --no-banner --exit-code 1

# Every commit reachable from any ref, merged branches' commits included (the
# history half of QG-007; run it by hand, for example before an acceptance
# review). Known findings that are not secrets are fingerprinted in .gitleaksignore.
secrets-history:
	docker run --rm -v "$(CURDIR):/repo:ro" $(GITLEAKS_IMAGE) git /repo --log-opts="--all" \
		--config /repo/.gitleaks.toml --gitleaks-ignore-path /repo/.gitleaksignore \
		--redact --no-banner --exit-code 1

# Packaging and release (blueprint 28.6, 28.7). These need docker and git.
.PHONY: deb package-test release-dry-run github-update-test

# dist/vakr_<deb version>_amd64.deb, built in a clean ubuntu:26.04 container.
deb:
	packaging/build-deb.sh dist

# Static packaging checks, then install/remove/upgrade/purge tests in containers.
package-test:
	packaging/package-test.sh

# The checks before a push (Appendix E.94): every gate, the browser tests, and the package
# with its tests, side by side; one line for each, with its time. package-test builds the
# package itself, with lintian, under dist/package-test, so the release copies in dist/ stay.
# The web UI is built first, once for the browser tests: a build beside `make check`'s own
# would break both. `exec`: a stop of make then reaches the script, and not only the shell
# before it. See docs/development/testing.md.
.PHONY: push-check
push-check: web-e2e-build
	@export MAKE='$(MAKE)'; exec tests/push-check.sh check web-e2e-run package-test

# Every release step except tag, push, and publish; signs with a throwaway key
# when the release key is absent.
release-dry-run:
	uv run tools/release/release.py --dry-run

# After publishing: install the previous release from GitHub in a systemd
# container, self-update to this one, roll back, and update again by timer.
# FROM and TO select other releases, e.g. make github-update-test FROM=0.1.1.
github-update-test:
	FROM=$(FROM) TO=$(TO) packaging/github-update-test.sh

# Opt-in two-position system tests, MPOS-T01..T08, T11, T12 (blueprint 27.5, Appendix E.91):
# pairs of systemd nodes and simulated fleets in privileged containers, with partitions and
# netem, in groups side by side. About 11 minutes with DEB given; MPOS_QUICK=1 takes 9.
# See docs/development/two-position-tests.md. Not part of `make check`.
.PHONY: mpos-test
mpos-test:
	DEB=$(DEB) MPOS_SIZE=$(MPOS_SIZE) MPOS_QUICK=$(MPOS_QUICK) MPOS_GROUPS=$(MPOS_GROUPS) \
	MPOS_FEATURES=$(MPOS_FEATURES) MPOS_DEVICES=$(MPOS_DEVICES) \
	MPOS_PARTITION_SECONDS=$(MPOS_PARTITION_SECONDS) \
	MPOS_OLD_DEB=$(MPOS_OLD_DEB) MPOS_UPDATE_FIRST=$(MPOS_UPDATE_FIRST) \
	MPOS_KEEP=$(MPOS_KEEP) exec tests/system/mpos/groups.sh

# Opt-in resilience system tests, MVP-ACC-06 and MVP-ACC-07 (blueprint 27.6, Appendix
# E.36 and E.92): two systemd nodes side by side, each with a simulated fleet. One survives
# a self-update from the previous release while collecting, a service restart, and a host
# reboot; the other the telemetry store unavailable, and an abrupt power loss. Every
# expected poll is stored or explained. About 10 minutes with DEB given.
# See docs/development/resilience-tests.md. Not part of `make check`.
.PHONY: resilience-test
resilience-test:
	DEB=$(DEB) RESIL_DEVICES=$(RESIL_DEVICES) RESIL_OUTAGE=$(RESIL_OUTAGE) RESIL_FROM=$(RESIL_FROM) \
	RESIL_SCENARIOS="$(RESIL_SCENARIOS)" RESIL_KEEP=$(RESIL_KEEP) exec tests/system/resilience/run.sh

# Opt-in system test with the real hirdir, CFG-025 (Appendix E.43): a pair of nodes takes
# its inventory from hirdir's own package and reports to it. About 14 minutes with DEB given.
# HIRDIR_DEB names hirdir's package. See docs/development/hirdir-tests.md. Not part of `make check`.
.PHONY: hirdir-test
hirdir-test:
	DEB=$(DEB) HIRDIR_DEB=$(HIRDIR_DEB) HIRDIR_KEEP=$(HIRDIR_KEEP) exec tests/system/hirdir/run.sh

# The long tests by their record (QG-016, Appendix E.93). long-due says which of them must run
# again for HEAD and why, and fails when one must; the release asks the same. long-run
# builds the package from HEAD, runs those side by side and writes the record: the tree must
# be clean and stay so. LONG_ALL=1 runs every one, LONG_SIZE=night takes the night's sizes,
# and HIRDIR_DEB names hirdir's package. See docs/development/long-tests.md.
LONG_SIZE ?=
LONG_ALL ?=
LONGTESTS := uv run tools/longtests/longtests.py
TY_PATHS += --extra-search-path tools/longtests
.PHONY: long-due long-run
long-due:
	@$(LONGTESTS) due $(if $(LONG_SIZE),--size $(LONG_SIZE))

long-run:
	@$(LONGTESTS) run $(if $(LONG_SIZE),--size $(LONG_SIZE)) $(if $(LONG_ALL),--all)
