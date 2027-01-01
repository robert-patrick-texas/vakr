# Developing the web UI

The web UI is a static SvelteKit app in `web/`, built to plain files that `vakr-api` serves (ADR-035, [Appendix E.31](../../tool-blueprint.md#e31-web-ui-m4)). It is a client of API v1 only: every request goes through the generated, typed client, and anything a page needs that the API lacks is added to the API first. This page covers the toolchain, the build, the checks, the tests, and how to run it against a local API.

- [Toolchain](#toolchain)
- [Layout](#layout)
- [Build](#build)
- [Running it during development](#running-it-during-development)
- [API types](#api-types)
- [Themes](#themes)
- [Checks in make check](#checks-in-make-check)
- [End-to-end tests](#end-to-end-tests)
- [How the API serves the build](#how-the-api-serves-the-build)
- [Rules for new code](#rules-for-new-code)
- [Updating dependencies](#updating-dependencies)

## Toolchain

| Tool | Version | Where it is pinned |
|---|---|---|
| Node.js | 26.15.1 (26 LTS), exact | `web/.node-version` (read by CI's `setup-node` and the release preflight), `engines` in `web/package.json` (`engine-strict` in `web/.npmrc`), and the builder image in `packaging/Dockerfile`, which a test keeps equal to `web/.node-version` |
| npm | 11.19 or newer | `engines` |
| Packages | exact versions | `web/package.json` (no ranges) and `web/package-lock.json` |

Node and npm are build-time tools only. Production hosts never need them: the package carries the built files. Install dependencies from the lockfile, never running packages' install scripts:

```console
$ make web-install          # cd web && npm ci --ignore-scripts
```

TypeScript stays on the 6.x line: TypeScript 7 is out, but SvelteKit 3.1, svelte-check, and typescript-eslint accept only up to 6.x (E.31). `openapi-typescript` declares TypeScript 5 as its peer; `overrides` in `package.json` lets it use the project's TypeScript 6, which it runs only to print the generated file.

## Layout

| Path | What |
|---|---|
| `web/src/routes/` | One folder per page (`+page.svelte`); `+layout.svelte` holds the query client, the session gate, the navigation, and the live region. |
| `web/src/lib/api/` | The generated types (`schema.d.ts`), short aliases (`types.ts`), the `openapi-fetch` client with the CSRF header and the 401 hook (`client.ts`), failures (`errors.ts`), and the session (`session.svelte.ts`). |
| `web/src/lib/query/` | TanStack Query options per endpoint (`reads*.ts`) and the refresh and retry policy (`policy.ts`). |
| `web/src/lib/state/` | Pure logic: UI-014 page states, URL filters, graph ranges, cursor paging, kiosk options and the rotation schedule (`kiosk.ts`). |
| `web/src/lib/kiosk/` | The kiosk dashboards (UI-013): what each reads (`boards.ts`), their components, and the full-screen notices. Shared components render links through `Link.svelte`, which is plain text under the kiosk layout. |
| `web/src/lib/sites/` | Pure logic of the overview and of a site's page: the lines of the devices in trouble (`trouble.ts`), the squares (`board.ts`), the list that folds (`groups.ts`) and keeps its order (`held.svelte.ts`). |
| `web/src/lib/arrange/` | Lists arranged by hand (Appendix E.62): which numbers a move changes (`moves.ts`), where a dragged row stands (`dragging.ts`), and the one control for a site's devices and a device's interfaces. |
| `web/src/lib/dashboards/` | Custom pages (E.63): the grid of sections, a component for each family of kinds, the one window of a page (`window.ts`), what is near the window (`Near.svelte`), and the editor |
| `web/src/lib/plots/` | The plots of devices, in SVG: the scale (`scale.ts`), who is drawn (`ranks.ts`), the marks, and the table under each |
| `web/src/lib/charts/` | The only code that imports uPlot or ECharts (ADR-035 #10): data shaping (`series.ts`, `latency.ts`), options, and the chart components. |
| `web/src/lib/components/` | Tables (TanStack Table), status badges, readings, filters, panels. |
| `web/static/themes/` | The shared themes, a copy that nobody edits ([Themes](#themes)). |
| `web/scripts/` | Build helpers: the CSP manifest and size budget, the API type drift check, the licence check, and two Vite plugins. |
| `web/e2e/` | Playwright tests. |
| `tests/e2e/` (repository root) | The Python harness that seeds a fresh install and runs `vakr api serve` for those tests. |

Modules import each other through the `#lib/...` subpath (package.json `imports`; SvelteKit 3 removed `$lib`), with explicit `.ts` and `.svelte` extensions.

## Build

```console
$ make web-build            # cd web && npm run build
```

`npm run build` runs `vite build` (adapter-static: `index.html` as the single-page fallback, content-hashed files under `_app/immutable/`, precompressed `.br` and `.gz` copies) and then `scripts/csp-manifest.js`, which writes `build/vakr-web.json`:

- `script_hashes`: the SHA-256 of SvelteKit's inline bootstrap script. `vakr-api` adds them to `script-src`; there is no `unsafe-inline` or `unsafe-eval`.
- `initial`: the gzip size of the JavaScript and CSS the fallback page loads before the app runs, the theme files included. The build fails above the E.31 budget (120 KiB JavaScript, 16 KiB CSS).
- `lazy`: chunks loaded on demand, found by the `vakr-lazy-chunk:<name>` mark their module exports; the build fails if one is in the initial bundle (the ECharts chunk must never be).
- `initial` is not all: the build also fails when the overview, a list, the page of a device or an interface, or a custom page loads more script than its budget in `scripts/page-budget.js` ([Appendix E.82](../../tool-blueprint.md#e82-the-speed-of-combined-graphs-and-their-examples)). The message names the page and both sizes. Load a part that few pages need with `import()`, as `SectionBody.svelte` does, or raise the budget there and in E.82 when the growth is wanted.
- `bundled`: the npm packages in the client build, recorded by `scripts/vite-bundled-packages.ts`.

The build also fails if any HTML carries an inline style or event handler. SvelteKit's route announcer has an inline `style` attribute, which the CSP would refuse; `scripts/vite-csp-announcer.ts` removes it at build time (the stylesheet hides the announcer instead) and fails the build if SvelteKit changes that markup.

`version.name` in `vite.config.ts` comes from `SOURCE_DATE_EPOCH`, so two package builds of one commit produce identical files (PKG-004). The release number is never written into the build: the header reads it from `GET /api/v1/version` (VER-001), and `web/package.json` carries the fixed placeholder version `0.0.0` with `"private": true`.

## Running it during development

Run the API with the seeded e2e fleet (or your own install), then the Vite dev server, which proxies `/api/` to it, so cookies and CSRF stay same-origin:

```console
$ export VAKR_E2E_ADMIN_PASSWORD=$(openssl rand -base64 18)    # never commit or print it
$ uv run python -m tests.e2e.serve --port 8080 --web-dir web/build --fixtures-out /tmp/fx.json &
$ cd web && npm run dev                                         # http://127.0.0.1:5173/
```

Sign in as `e2e-admin` with that password. `VAKR_API_URL` points the dev proxy at another API (default `http://127.0.0.1:8080`). The dev server does not apply the production CSP; check CSP-sensitive changes against a build served by `vakr api serve`.

To have `vakr api serve` serve your build, set `VAKR_WEB_DIR=web/build` (the development and test override, E.31); without it the API serves `/opt/vakr/share/web` under `VAKR_ROOT`. The build is read once at start: restart the API after rebuilding.

## API types

`web/src/lib/api/schema.d.ts` is generated from [`docs/api/openapi.json`](../api/openapi.json) with `openapi-typescript` and checked in. After changing a route or schema:

```console
$ make openapi                     # regenerate docs/api/openapi.json (API-T01 checks it)
$ cd web && npm run gen:api        # regenerate the TypeScript types
```

`npm run check:api` (part of `make check`) regenerates into a temporary file and fails when the checked-in types differ, so the client can never drift from the contract. The generated file is excluded from ESLint and Prettier; the drift check is its gate.

## Themes

The nine themes, the style of buttons, boxes, tables, messages and badges, and the theme menu come from `texas2step-themes`, a repository that other tools share ([Appendix E.53](../../tool-blueprint.md#e53-themes-of-the-web-ui)). `web/static/themes/` holds a copy, whole and unchanged. `SOURCE` names its version and commit. **Never edit the copy:** `scripts/themes.test.js` compares it with `SHA256SUMS` and fails.

To change a colour or add a theme, change it in `texas2step-themes` and build it there. Then, in that repository, renew the copy and look at vakr's pages:

```console
$ python3 copy.py ../vakr/web/static/themes            # write the files
$ python3 copy.py --check ../vakr/web/static/themes    # say which version is there, and what differs
```

The head of `web/src/app.html` loads the files. `theme.js` puts the saved theme on `<html>` before the body is read, defines `<theme-menu>`, and gives the page `window.theme` (its types are in `theme.d.ts`). The choice is in local storage under `vakr.theme`.

Rules for vakr's own styles:

- Take each colour, corner and font from a theme variable, such as `var(--ink-muted)` or `var(--radius-small)`. Write no colour out, and give none a second value for dark: each theme has its own.
- Use the shared style first, and add a rule only for what vakr needs of its own, such as a size or a place.
- A line of a graph takes the colour of what it measures and of its direction ([Appendix E.70](../../tool-blueprint.md#e70-colours-of-the-graphs-and-two-themes-for-colorblind-readers)): use `seriesColor()`. Give errors and dropped packets a graph each, because amber and orange are close.
- Words take an `ink` colour, on a canvas too. An `edge`, a `status` or a `series` colour is for lines and marks: words in it can't be read in every theme.
- A new pair of colours goes in the tables of `scripts/themes.test.js`, which measures it in every theme that the copy holds.
- What is drawn on a canvas keeps its old colours, so it must draw again when the theme changes. Take the colours from `readPalette()` or `themeColor()` in `palette.ts`: an effect or a `$derived` that reads them runs again on `themechange`.
- Give no element a `transition` that `prefers-reduced-motion` only shortens: a colour read just after a change of theme is then the old one.
- A page with no navigation bar gets the menu from `ThemeCorner.svelte`. A kiosk page gets none.

## Checks in make check

`make check` runs `make web-check` beside the Python gates:

| Check | Command | Enforces |
|---|---|---|
| ESLint | `npm run lint` | `max-lines` 300 and `max-lines-per-function` 50 (blueprint 17.2); a TSDoc block with `@packageDocumentation` opening every `.ts`/`.js` module and an `<!-- @component -->` comment opening every component (17.3); TSDoc on every exported function (17.4); Svelte's raw-HTML tag forbidden (15.4); no `style` attributes (CSP); no chart library imported outside `src/lib/charts/` (ADR-035 #10) |
| svelte-check | `npm run check:svelte` | TypeScript strict across components and modules, warnings fail |
| Prettier | `npm run format:check` | Formatting (`npm run format` fixes it) |
| Vitest | `npm test` | Unit logic: gaps and alignment, latency smoke, page states, filters, ranges and zones, units, retry policy, the build scripts, the copy of the themes and their contrast |
| API types | `npm run check:api` | No drift from `docs/api/openapi.json` |
| Build | `npm run build` | The CSP manifest, the size budgets of the first load and of the standard pages, the lazy ECharts chunk |
| Licences | `npm run licenses` | Every locked package under the allow list in `packaging/licenses.json`, which `make licenses` reads for the Python packages too; bundled packages under its `shipped` list and named in `packaging/copyright` |

`make web-audit` runs `npm audit` once, for every package, runtime and development; high or critical findings fail it. `make check` runs it beside `make web-check`, and CI's `audit` job runs it on its own too ([Appendix E.49](../../tool-blueprint.md#e49-the-recognized-model-the-display-order-by-number-and-smaller-fixes) decision 37).

## End-to-end tests

The automated accessibility checks run with the suite below. The manual part, a screen-reader walk-through of every core workflow, is [a separate script](screen-reader-review.md). It has not been run yet, and is an open follow-up action.

```console
$ make web-e2e                                  # builds, then runs Playwright in a container
$ make web-e2e E2E_ARGS=states.spec.ts          # one spec file
$ make web-e2e E2E_ARGS=--shard=4/5             # one of CI's five shards
$ make web-e2e VAKR_E2E_CONTAINER=0             # on this host, as CI does
```

The tests run on one Playwright worker for each CPU, at most 16 (blueprint Appendix E.40 decision 5). A spec file's tests run in order, on one worker, except in the two files that set `mode: 'parallel'` ([testing](testing.md#browser-tests)). Each spec file gets fresh servers, so no file sees what another file changed, in any order. The worker that runs the file starts them from the repository root, `python -m tests.e2e.serve`, when a test first asks: `normal` (the fleet) for every file, `no-telemetry` (no telemetry database) for the tests that use the `degraded` fixture, `hirdir` (hirdir is the inventory source and manages a few records) for those that use `joined`, and `campus` for those that use `campus`: the fleet with one more site of 47 devices, a second collector that gives data, and three days of ping rollups, so the usual delay is known (Appendix E.60). `groups` serves those that use `groups`: the fleet with four east and four west routers, and four internet circuits, one of which was down for 50 minutes (Appendix E.82; `web/e2e/examples-support.ts` has them as sections of a page). `choice` serves those that use `choice`: the same routers, where the collector West alone reads one, and took over another one half an hour ago (Appendix E.87). Each is a real `vakr api serve` on a freshly seeded SQLite install, on a loopback port the operating system picks, so runs from two checkouts can go side by side. `web/e2e/servers.ts` starts and stops them, and every spec file takes `test` and `expect` from `web/e2e/support.ts`. The config generates both accounts' passwords for the run and passes them through the environment; they are never written to disk or printed.

**The container.** `make web-e2e` runs the suite in a container with no network (`docker run --network=none`), with `tests/e2e/container/run.sh`. On a shared host, each container that starts or stops on a Docker bridge network changes the host's network, and the host's Chromium then fails the requests it has in flight (`net::ERR_NETWORK_CHANGED`). Tests then fail at random whenever other work, such as `make package-test`, starts containers. A container with no network adds no interface to the host, so other containers cannot upset it, and it upsets no other run.

- The image, `tests/e2e/container/Containerfile`, holds tools and no source: uv's CPython with the locked Python packages, Node.js, and the headless Chromium of the Playwright version in `web/package-lock.json` with its system libraries. It also has DejaVu Sans, the wide font that CI's runner draws the pages in, so a layout that only a wide font breaks fails here too. The script builds it from only the files it copies, so a change to one of those files (`.python-version`, `pyproject.toml`, `uv.lock`, `VERSION`, `README.md`, `LICENSE`, `NOTICE`, `src/vakr/__init__.py`) or to the Playwright version makes the next run build again. The first build took about 75 s on 2026-12-11.
- The checkout is mounted at `/work`, and the image's environment has vakr as an editable install of `/work/src`, so the run tests the source as it is. `make web-e2e` builds the web UI on the host and copies `web/build` to `web/build-e2e`, which the servers serve. So `make check`, which builds `web/build` again, can run beside the tests (`make push-check` does that). `make web-e2e-run` builds nothing, and stops when the copy is older than its source. `npx playwright test` by hand doesn't look: run `make web-e2e-build` first, or the tests read an old build.
- The tests run as your user, so `web/test-results` (traces of failures) and `web/playwright-report` belong to you, as after a run on the host.
- Each run builds and runs a tag of its own, `vakr-e2e:run-<pid>`, and removes it at the end; `vakr-e2e:latest` stays as the next build's cache. A run killed with SIGKILL leaves its tag: `docker images vakr-e2e` lists it, and `docker image rm vakr-e2e:run-<pid>` removes it.

CI runs the suite on the runners themselves (`VAKR_E2E_CONTAINER=0`), in five jobs with a shard each: nothing else starts containers there, and the image would be built from nothing on each run. To run on your host too, install the browser once with `cd web && npx playwright install chromium`, and read a failed test's trace for `net::ERR_NETWORK_CHANGED` before you believe the failure.

| File | Covers |
|---|---|
| `devices.spec.ts` | WEB-T01 order, filters, browsing (UI-009), sort announcements |
| `device-detail.spec.ts` | WEB-T02, WEB-T03, WEB-T05 (smoke and loss against the API's data), WEB-T11 (card order, 12 per page, graphs only when visible, 120 points) |
| `interface-detail.spec.ts` | WEB-T04 (gaps and markers, never zero), WEB-T06 (native versus rollup, the zone), WEB-T03 (filters kept on the way back), the lazy ECharts chunk |
| `states.spec.ts` | WEB-T07: partial, no telemetry, no answer, database unavailable, stale after a failed refresh, empty, denied; focus kept across a refresh |
| `a11y.spec.ts` | WEB-T08 (axe, WCAG 2.0 to 2.2 A/AA, light and dark, reduced motion; keyboard path), WEB-T09 (icon and words, no icon for two colours) |
| `themes.spec.ts`, `themes-paper.spec.ts`, `themes-a11y.spec.ts` | WEB-T12 (UI-018): a chosen theme on every page and after a reload, before the first paint, from the keyboard, with storage blocked, on a graph and on a kiosk display; a name in a heading keeps its letters; no cookie and no request; axe on the main pages in the other themes and with the menu open |
| `security.spec.ts` | WEB-T10: no request leaves the origin, no CSP violation on any page, CSP and 15.4 headers, cache headers, envelopes |
| `laptop.spec.ts` | At 1351 and 1265 px wide neither a page nor a box in it scrolls sideways, and what a person came for stands in the first 640 px (E.58 #1). Each page opens twice: with every collector well, and under a silent collector's notice. Each list, the overview, a dashboard and a device's interfaces are pages for each state of a port, with device names of 45 characters and old values (`wide-rows.ts` puts them in the answers). Its table names the pages: add yours there |
| `page-graphs.spec.ts` | The graphs of a page (E.58): one cursor over all of them by pointer and by slider, the two views of an interface and where they are kept, the state of a port that is down or shut (the seed has both), the drops under the errors, the slider in forced colours, and every graph whole on paper (E.71 #10, #11). Where the seed has no such case, the test changes the API's answer (`rewrite` in `support.ts`) |
| `pick-range.spec.ts`, `pick-range-bar.spec.ts`, `pick-range-custom.spec.ts` | A range picked on a graph (E.77): two clicks and a drag on each kind of graph, Back, Escape, a refresh in the middle; no graph moves at 1400 to 900 px; Back with unsaved text asks; another device closes the box; nothing on a wall |
| `collector-graphs.spec.ts` | A device that one collector reads (E.87): the mark of its rows, both lines of a graph over a change, a sum of circuits from both collectors, the switch to one of them and back, and a device without a line |
| `group-delay.spec.ts` | The section "Delay of a group" (E.79): a line and a strip for each device on one time axis, one collector at a time without a new request, parts of eight, **Same scale**, the number on each line and in the key, a name in the key that shows its line for the pointer and the keyboard, and a window over 7 days |
| `group-delay-missing.spec.ts` | What that section says of what is missing (E.79): lost telemetry that is never "no answer", one device of several that cannot be read, a request that fails, another range that leaves a reader at their place far down the page, the outage of a device that is polled less often, a part without a device, and the whole time of an outage in the key |
| `page-costs.spec.ts` | What pages ask the API for (E.82): the requests of the overview, the lists, and the pages of a device and an interface, each path as often as before combined graphs; the graphs of a group ask nothing out of sight, then once each, four at a time, and nothing when the pointer moves |
| `newest-values.spec.ts` | The key and the slider 5, 35 and 59 s after a sample, after one that is late, and beside a gap; a refresh; a device that is down; the Health page; the small graphs of a table, which have a title and no letters (E.58 #19, E.59 #18) |
| `device-graphs.spec.ts` | The ping strips and the delay graph (E.58 #4 to #7): the three drawings, the words of a strip in a short and a long window, two collectors that are never joined, a silent one in words, a device that is down since a known time, and a maintenance (the seed has both) |
| `delay-smoke.spec.ts` | The drawing "Smoke" (E.71): the colour and the mark of each step of a loss, read from the canvas in two themes; two collectors with one scale and one cursor; a custom page that was saved with `range` |
| `smoke-key.spec.ts` | The key of "Smoke" and the values beside it (E.71 #8, #10): on a laptop, on a phone and on paper, with a reading of now and with an old one. The test sets the age of the answer, so its result never depends on how long the server has run. `paper-support.ts` lays a page out as the browser does for paper |
| `page-reads.spec.ts` | A part of these pages that cannot be read or is still loading never says "none", old values say that they are old, the Hardware line gives the API's reason, and paper has every part (E.58 #2, #3) |
| `unsaved.spec.ts` | Typed text stays while the boxes of an interface open and close, and a page with unsaved text asks before it is left (E.58 #18) |
| `leaving.spec.ts`, `box-record.spec.ts` | A value changed in place: its box belongs to one record, and a link, Back, a reload or another choice waits for the save or asks (E.62 #11, #23, #24) |
| `leaving-once.spec.ts` | A form and a box on one page ask once; the next device of a custom page waits for the save; a chosen state asks (E.63 #30) |
| `arrange.spec.ts`, `arrange-drag.spec.ts` | Our order by hand: buttons, a place, the keys, a drag past an end and at the edge of the window, somebody else's change, and Clear our order (E.62 #15 to #18) |
| `overview.spec.ts`, `overview-held.spec.ts`, `site.spec.ts`, `site-names.spec.ts` | The two views of the overview and the page of a site: the counts and their lists agree, nothing moves under the pointer, and long names are told apart (E.62 #1 to #14) |
| `real-names.spec.ts` | Names of 30 to 45 characters, circuit IDs of 22 and ports with a sub-interface: a use stands on the line of its direction, the wall is one screen and breaks no word, and no two devices read the same (E.62 #7, #14, #26, #29, #30). `real-names.ts` rewrites the API's answers |
| `own-words.spec.ts` | One start time for an outage, how often a port lost its link, a warning that names its box, and Sign out that asks (E.62 #24, #28, #31, #32) |
| `telemetry-lost.spec.ts` | Lost telemetry is said once, whole, and in few words in each row, in a small graph, and in the line under the name of an interface (E.59 #17) |
| `operator-notes.spec.ts` | An operator writes the comment and the tags of a device and an interface, and finds no other field (E.56 #15) |
| `narrow.spec.ts` | No list page and no form scrolls sideways at 320 and 375 px (UI-011, WCAG 1.4.10), nor the device and interface pages at 375 px, where a wide table scrolls in its own box; a name of 255 characters fits |
| `laptop-lists.spec.ts` | What the lists need beside `laptop.spec.ts`: no sideways scrolling in any theme or with the hardware of devices; the first row stands at most 220 px from the top at 1351 x 640; a port that is down takes two lines; the filters take one row (E.59) |
| `wall-lists.spec.ts` | No board of the wall scrolls sideways, with the same rows, and the key of the marks of use stands wherever one shows (E.59) |
| `first-tick.spec.ts` | The panel that changes many rows shows from the first tick, and the ticked row stays in its place, also where a clicked box gets no focus (E.59) |
| `list-values.spec.ts` | Every value that the API gives for a device, an interface or a circuit stands in its row, or in the row that opens (E.59) |
| `interface-list.spec.ts` | The interface list (E.59): its two views, the state of a port in words, the order with the ports that are down first, a list of one state without telemetry, and a head that sorts by each of its values |
| `edit-races.spec.ts` | A background read that began before a save never brings the old values back (DB-003), and a form that is behind its page says so |
| `edit-refresh.spec.ts` | What an open edit page reads again: the facts and counts follow the stored record while the form stays on the version it opened; a Reload that fails says so |
| `edit-safely.spec.ts` | Editing while someone else does (DB-003): the region, site, device and dashboard forms keep typed text, and a stale save or retirement offers Reload; Restore keeps typed text unless someone else saved meanwhile; the keyboard's place after each step; a renamed region's path on lists already read |
| `dashboards.spec.ts`, `custom-pages.spec.ts` | Custom pages (UI-004, E.61, E.63): the list, pins, roles, the wall and its rotation; each kind of section, one slider and one time axis for every graph to the pixel, two collectors, a page for any device |
| `page-editor.spec.ts` | The editor on the page (E.63 #9 to #13): adding, moving by pointer, key and button, copying, removing and Undo, the preview, a version clash, copies of the standard pages |
| `page-shared.spec.ts` | A custom page has the squares and the names of the overview, one by one; the names of sites and devices lead to their pages; the copies of the overview and of a site (E.63 #13, #31, #32) |
| `page-claims.spec.ts` | A custom page claims nothing that is not so: squares with every device, what Enter takes, steps of 15 minutes, whole names at an edge, the same number of sites on both pages, which circuit a stack lacks (E.62 #3, #4, E.63 #4, #9, #16, #23, #31, E.78) |
| `page-names.spec.ts` | A custom page and its plots with names of real length, on the page and the wall: no shared domain, no two that read alike, the whole name in the title and for a screen reader (E.62 #14, E.63 #16) |
| `page-plots.spec.ts` | Each plot of devices (E.63 #14 to #20): what it draws and leaves out, the marks from the keyboard, its table |
| `page-plots-words.spec.ts` | What a plot says is known (E.63 #14 to #18, #28): no reading and no usual figure are never "usual", lost telemetry, the counts of one collector, the names, the wide spread, and the axis at half the width |
| `page-editor-safely.spec.ts` | The editor loses nothing without a word (E.63 #9, #12): Back, an early Enter, more than four circuits, a changed rule or drawing, a page that someone deleted |
| `page-devices.spec.ts` | A page for any device never shows one device's data, box or text under another's name (E.63 #8); every section waits for the window (#2) |
| `page-graphs-custom.spec.ts` | Packets and states on the time axis of the traffic (E.63 #29), the sum of a stack and its volume, the counts of a choice, and a refresh that blanks nothing |
| `examples.spec.ts` | The owner's two examples from end to end, on the server's own answers (E.78 to E.82): four internet circuits from the list to a saved page, one of them down for a while; four east routers beside four west routers |
| `combined-room.spec.ts` | The page of combined interfaces does not move while another range loads (E.80 #1), in each drawing, and with a circuit that is down |
| `sums.spec.ts` | A sum that lacks a circuit which is down (E.78): the line with the reason, "at least" in the key and on the slider, one request for the states, and the reason that stays in a refresh |
| `combined.spec.ts` | Several interfaces as one (E.80): the figures with a circuit that is down, a tick and another drawing without a request, the states read in sight, another collector, an answer that fails, the age of an old sum, another range, the room of the graphs while it loads, and a circuit whose packets nobody counts. `combined-support.ts` gives four circuits values that a test knows |
| `page-wall.spec.ts` | A wall display with every kind of section has no link and no control (E.63 #26), and pinned cards follow the slider of a page |
| `page-scale.spec.ts` | A page with the graphs of 86 sites: the first graph, the requests at one time and in all, the canvases and the memory. The limits are in E.63 |
| `pages-a11y.spec.ts` | Axe on the pages, the editor and the plots, in every theme |
| `device-focus.spec.ts` | The keyboard's place after each step on the device pages and on many devices (UI-011, WEB-T08) |
| `auth.spec.ts`, `navigation.spec.ts`, `reviews.spec.ts` | Sign-in and an ended session, navigation and search (UI-017), the dashboards, collector health, the admin's review decision with CSRF |
| `circuits.spec.ts` | A circuit's rates (E.41): the capacity line for each direction, the direction of each rate on the interface page, two capacities in WAN circuits and rankings at a narrow and a wide width, the mark of use over the capacity, and search by either circuit ID. The seeded `core1` `Gi0/0/1` has unequal rates, `core1` `Gi0/0/2` equal ones, and `edge-a` `Gi0/0/0` a port speed of 1000 Mb/s, no download rate and an upload rate of 40 |
| `regions.spec.ts`, `regions-tree.spec.ts`, `regions-filter.spec.ts`, `regions-a11y.spec.ts` | Regions (META-014, META-015, E.41): the tree on the Sites page; adding, moving, retiring and restoring one; a file-managed one read-only, and operators without edit controls; the region filter on every list, the links to it, and a dashboard widget that uses it; two sites of one name told apart; axe on the region pages. The seed has regions three deep, a site with no code, and a region that the file manages |
| `bulk-panel.spec.ts` | The panel that changes many rows (E.55 #16): selected rows that the list does not show, the question before a retirement, an emptied last page, and bulk tagging of the interfaces not yet classified (META-013) |
| `inventory.spec.ts`, `inventory-a11y.spec.ts` | Manual entry (27.4, E.37): add, change, conflict and reload, and retire a device; problems beside their fields; a file-managed device and interface read-only (META-008); a peer's refusal (MPOS-003); an annotation; operators see no edit controls; axe on every form and a keyboard-only add. The seeded `edge-b` and `edge-b` `Gi0/0/1` are managed by `inventory.toml`; tests that change shared interfaces put them back for the later tests in the file |

`VAKR_E2E_SERVER_LOG=1` shows the servers' logs. A server that fails to start puts its last log lines in the test's error.

## How the API serves the build

`vakr.api.web` attaches the build to the FastAPI app through `create_app(context, web=...)` (E.30 #14). At start, `vakr.api.web_files` reads the build directory into memory (at most 2,000 files and 64 MiB), so no request path is ever joined to a file path. One GET/HEAD route answers everything outside `/api/`:

| Request | Answer |
|---|---|
| A file under `/_app/immutable/` | The file, `Cache-Control: public, max-age=31536000, immutable` |
| Another file of the build | The file, `Cache-Control: no-cache` with an `ETag` (304 on revalidation) |
| A missing `/_app/...` file | 404 with the JSON envelope |
| Any other path | `index.html`, 200, `no-cache`, so the client router handles deep links |
| Anything under `/api/` | Never this route: unknown API paths keep the API's 404 and 405 envelopes |

HTML carries the page CSP: the API's same-origin policy plus the bootstrap's hashes in `script-src`. A client that accepts `br` or `gzip` gets the precompressed file with `Vary: Accept-Encoding`. Without a usable build, the API logs `api.web_unavailable` once and serves the API alone.

## Rules for new code

- Fetch only through `#lib/api/client.ts` and a query in `#lib/query/`; add the endpoint to the API (route, schema, tests, `make openapi`, `npm run gen:api`) before the page uses it.
- Keep an old answer on the screen only for the same subject: `placeholderData: keepSame(queryKey, n)` in `query/keep.ts`, where the first `n` parts of the key name the device, the interface or the site. `keepPreviousData` is for lists whose rows name their device (E.63 #8).
- Show every block of data through `PageStatus` with a `pageState(...)`, so loading, empty, stale, partial, denied, and unavailable are handled the same way everywhere (UI-014). Never render `null` as 0; show the API's `Reading.text` and its reason.
- Status needs colour, icon, and words: use `StatusBadge` for a device (`narrow` in a list) and `PortCell` for a port. A cell shows a `Reading` with `ValueText`, and a use with `UsePercent`.
- Colours come from the theme's variables ([Themes](#themes)).
- No inline `style` attributes; use classes, or `style:` directives, which the CSP allows.
- Charts only in `src/lib/charts/`; ECharts only where uPlot cannot draw the visualization, imported with `import()` and listed in E.31.
- Tables of server pages use `DataTable` (TanStack Table) with `aria-sort` and an announcement for every sortable header. A column may hold two values: name the second in `under`, and list an order for each in `sorts`. A new list goes into the table of `laptop.spec.ts`.
- A file stays at or below 300 lines and a function at or below 50, as in Python.

## Updating dependencies

`uv run tools/check-updates/check_updates.py` lists newer npm packages and Node releases beside the Python ones ([updates](updates.md)). Update with `npm install --save-exact --ignore-scripts <package>@<version>` in `web/`, run `make check` and `make web-e2e`, and update `packaging/copyright` if the set of bundled packages changes (the licence check names any that are missing). When Node changes, change `web/.node-version` and the `node` stage of `packaging/Dockerfile` and `tests/e2e/container/Containerfile` together (and `engines` for a new floor or major line).
