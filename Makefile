# Quality gates (blueprint section 17.8). CI runs `make check`; run it locally
# before pushing. Every target runs through uv so the locked toolchain is used.
SITE ?= _site
TY_PATHS := --extra-search-path tools/md2html --extra-search-path tools/snmpsim \
	--extra-search-path tools/fieldkit

.PHONY: check fmt lint types test loc version docs docs-check shellcheck

# Every gate of `make check`. `audit` and `web-audit` (QG-008) are the gates that need the
# network, to read the vulnerability databases. `web-check` and `web-audit` share the
# `npm ci` stamp, which one make run builds once for both.
GATES := lint types test loc version docstrings docs-check web-check web-audit audit shellcheck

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
# at once. Coverage is combined over every worker. `coverage report` then prints it and
# holds the 90% gate (QG-006): pytest-cov's own report reads every source file twice.
# TEST_WORKERS=N skips the load check; TEST_WORKERS=1 runs one process, in file order.
TEST_WORKERS ?=
TESTRUN = uv run python tools/testrun/testrun.py $(if $(TEST_WORKERS),--workers $(TEST_WORKERS))
TY_PATHS += --extra-search-path tools/testrun

test:
	$(TESTRUN) -- -p no:cacheprovider --cov --cov-report=
	uv run coverage report --fail-under=90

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
# contract/netops is a copy that nobody may edit, and its examples name releases.
version:
	uv run python tools/check-version/check_version.py --project vakr --allow CHANGELOG.md --allow uv.lock \
		--allow web/package-lock.json --allow src/vakr/defaults/options.toml \
		--allow 'contract/netops/*'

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
.PHONY: snmp-load
snmp-load:
	VAKR_SNMP_LOAD=1 uv run pytest -p no:cacheprovider -s tests/simulators/snmp/test_snmp_load.py

# Generated web output (builds and test reports) is never published, nor is the copy of
# another project in contract/netops. .github/workflows/pages.yml leaves the copy out too.
DOCS_EXCLUDE := --exclude .claude --exclude web/build --exclude web/.svelte-kit \
	--exclude web/test-results --exclude web/playwright-report --exclude contract/netops

docs:
	uv run tools/md2html/md2html.py . $(SITE) --title vakr \
		--repo-url https://github.com/robert-patrick-texas/vakr --branch main $(DOCS_EXCLUDE)

docs-check:
	uv run tools/md2html/md2html.py . $(SITE) --check --title vakr \
		--repo-url https://github.com/robert-patrick-texas/vakr --branch main $(DOCS_EXCLUDE)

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

# End-to-end tests (WEB-T01..T11) in Chromium against a real `vakr api serve` on
# seeded SQLite databases (tests/e2e), on several Playwright workers, with fresh
# servers for each spec file (blueprint E.40 decision 5). They run in a container
# with no network (tests/e2e/container/run.sh), so containers that start and stop
# on this host cannot break them. VAKR_E2E_CONTAINER=0 runs them on the host,
# as CI does: install the browser once with `cd web && npx playwright install
# chromium`. E2E_ARGS goes to `playwright test`, for example a spec file.
VAKR_E2E_CONTAINER ?= 1
E2E_ARGS ?=
web-e2e: web-build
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

.PHONY: updates audit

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

# Every release step except tag, push, and publish; signs with a throwaway key
# when the release key is absent.
release-dry-run:
	uv run tools/release/release.py --dry-run

# After publishing: install the previous release from GitHub in a systemd
# container, self-update to this one, roll back, and update again by timer.
# FROM and TO select other releases, e.g. make github-update-test FROM=0.1.1.
github-update-test:
	FROM=$(FROM) TO=$(TO) packaging/github-update-test.sh

# Opt-in two-position system tests, MPOS-T01..T04 (blueprint 27.5): two systemd
# nodes and a simulated fleet in privileged containers, with partitions and netem.
# MPOS_QUICK=1 takes about 7 minutes with DEB given; the full run holds a 30-minute partition.
# See docs/development/two-position-tests.md. Not part of `make check`.
.PHONY: mpos-test
mpos-test:
	DEB=$(DEB) MPOS_QUICK=$(MPOS_QUICK) MPOS_FEATURES=$(MPOS_FEATURES) MPOS_DEVICES=$(MPOS_DEVICES) \
	MPOS_PARTITION_SECONDS=$(MPOS_PARTITION_SECONDS) MPOS_HOLD_SECONDS=$(MPOS_HOLD_SECONDS) \
	MPOS_OLD_DEB=$(MPOS_OLD_DEB) MPOS_UPDATE_FIRST=$(MPOS_UPDATE_FIRST) \
	MPOS_KEEP=$(MPOS_KEEP) tests/system/mpos/run.sh

# Opt-in resilience system tests, MVP-ACC-06 and MVP-ACC-07 (blueprint 27.6, Appendix
# E.36): one systemd node and a simulated fleet survive a self-update from the previous
# release while collecting, a service restart, a host reboot, the telemetry store
# unavailable, and an abrupt power loss, with every expected poll stored or explained.
# About 14 minutes with DEB given.
# See docs/development/resilience-tests.md. Not part of `make check`.
.PHONY: resilience-test
resilience-test:
	DEB=$(DEB) RESIL_DEVICES=$(RESIL_DEVICES) RESIL_OUTAGE=$(RESIL_OUTAGE) RESIL_FROM=$(RESIL_FROM) \
	RESIL_SCENARIOS=$(RESIL_SCENARIOS) RESIL_KEEP=$(RESIL_KEEP) tests/system/resilience/run.sh

# Opt-in system test with the real hirdir, CFG-025 (Appendix E.43): a pair of nodes takes
# its inventory from hirdir's own package and reports to it. About 14 minutes with DEB given.
# HIRDIR_DEB names hirdir's package. See docs/development/hirdir-tests.md. Not part of `make check`.
.PHONY: hirdir-test
hirdir-test:
	DEB=$(DEB) HIRDIR_DEB=$(HIRDIR_DEB) HIRDIR_KEEP=$(HIRDIR_KEEP) tests/system/hirdir/run.sh

# Parallel-run evidence (MVP-ACC-03, MVP-ACC-04): compare the field bundles in inbox/
# with MRTG and SmokePing and write the Markdown and JSON reports (tools/acceptance).
TY_PATHS += --extra-search-path tools/acceptance
# The reports go into inbox/ unless ACCEPTANCE_OUT names a directory; only a report from
# pseudonymized bundles may go elsewhere (E.34 decision 11).
ACCEPTANCE_OUT ?=
.PHONY: acceptance-report
acceptance-report:
	uv run tools/acceptance/acceptance_report.py $(if $(ACCEPTANCE_OUT),--output $(ACCEPTANCE_OUT))
