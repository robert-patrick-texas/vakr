/**
 * Playwright end-to-end tests of the web UI against a real `vakr api serve` (WEB-T01 to WEB-T12).
 *
 * The tests run on one worker for each CPU, at most 16. Each spec file gets fresh servers,
 * started by the worker that runs it (`e2e/servers.ts`): `python -m tests.e2e.serve` from
 * the repository root on a freshly seeded SQLite install, on a port the operating system
 * picks. Each server serves the production build, same origin, exactly as the package does,
 * from `web/build-e2e`, the copy that `make web-e2e` makes of `web/build`.
 *
 * A spec file's tests run in order, on one worker. Two long files whose tests need nothing
 * of each other spread over the workers (`mode: 'parallel'` in the file): `laptop.spec.ts`
 * and `pages-a11y.spec.ts`. CI runs the suite in five shards (`--shard`), and a shard is
 * never shorter than its longest file (blueprint Appendix E.94).
 *
 * The two accounts' passwords are generated here, once per run, and passed to the workers
 * and the servers through the environment; they are never written to a file or printed.
 * `make web-e2e` runs this in a container with no network
 * (`tests/e2e/container/run.sh`); CI runs Chromium directly.
 *
 * @packageDocumentation
 */
import { randomBytes } from 'node:crypto';
import { availableParallelism } from 'node:os';
import { defineConfig, devices } from '@playwright/test';

process.env['VAKR_E2E_ADMIN_PASSWORD'] ??= randomBytes(24).toString('base64url');
process.env['VAKR_E2E_OPERATOR_PASSWORD'] ??= randomBytes(24).toString('base64url');

export default defineConfig({
	testDir: 'e2e',
	outputDir: 'test-results/artifacts',
	fullyParallel: false,
	// One worker for each CPU, at most 16 (blueprint E.40 decision 5, measured on 2026-12-11).
	workers: Math.min(16, availableParallelism()),
	retries: process.env['CI'] ? 1 : 0,
	timeout: 60_000,
	expect: { timeout: 10_000 },
	reporter: [['list'], ['html', { open: 'never', outputFolder: 'playwright-report' }]],
	use: {
		trace: 'retain-on-failure',
		screenshot: 'only-on-failure'
	},
	projects: [
		{
			name: 'chromium',
			use: { ...devices['Desktop Chrome'], viewport: { width: 1400, height: 1000 } }
		}
	]
});
