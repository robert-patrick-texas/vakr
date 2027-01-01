/**
 * Shared helpers of the end-to-end tests: the `test` every spec file uses, seeded UUIDs,
 * sign-in, and watchers for CSP violations and requests that leave the origin (WEB-T01 to
 * WEB-T12).
 *
 * `test` gives each spec file fresh servers (`servers.ts`): `baseURL` is the file's
 * `normal` server, the `degraded` fixture is its `no-telemetry` server, and `joined` its
 * `hirdir` server, `campus` the server with a large site and two collectors, `groups` the one
 * with the routers and circuits of combined graphs, and `choice` the one with routers that one collector
 * polls or only pings, each started only for a test that asks for it. Sign-in goes through the API with the
 * page's own cookie jar, so every test starts signed in without typing (the sign-in page itself is covered
 * by `auth.spec.ts`).
 *
 * @packageDocumentation
 */
import { test as playwrightTest, expect, type Locator, type Page } from '@playwright/test';
import { FileServers, type Fixtures, type Server } from './servers.ts';

export { expect };

export const ADMIN = 'e2e-admin';
export const OPERATOR = 'e2e-operator';

/** The fixtures of the `normal` server of the test that runs now, in this worker. */
let current: Fixtures | undefined;

export const test = playwrightTest.extend<
	Record<'normal' | 'degraded' | 'joined' | 'campus' | 'groups' | 'choice', Server>,
	{ files: FileServers }
>({
	files: [
		// Playwright reads the first argument's fixture names, so it must be a pattern.
		// eslint-disable-next-line no-empty-pattern
		async ({}, use) => {
			const files = new FileServers();
			await use(files);
			await files.close();
		},
		{ scope: 'worker' }
	],
	normal: async ({ files }, use, info) => {
		const server = await files.get('normal', info.file);
		current = server.fixtures;
		await use(server);
		current = undefined;
	},
	degraded: async ({ files }, use, info) => use(await files.get('no-telemetry', info.file)),
	joined: async ({ files }, use, info) => use(await files.get('hirdir', info.file)),
	campus: async ({ files }, use, info) => use(await files.get('campus', info.file)),
	groups: async ({ files }, use, info) => use(await files.get('groups', info.file)),
	choice: async ({ files }, use, info) => use(await files.get('choice', info.file)),
	baseURL: async ({ normal }, use) => use(normal.url),
	// The API refuses a query parameter it does not declare (API-004): no page may send one.
	page: async ({ page }, use) => {
		const refused: string[] = [];
		page.on('response', (answer) => {
			if (answer.status() === 422 && answer.request().method() === 'GET')
				refused.push(answer.url());
		});
		await use(page);
		// The page still reads when a test has ended. An answer that a test changes on its way would then fail
		// under its hands: from here on nothing of the kind is a failure.
		await page.unrouteAll({ behavior: 'ignoreErrors' });
		expect(refused).toEqual([]);
	}
});

/**
 * The seeded names and UUIDs of the test's `normal` server.
 *
 * @returns The names and UUIDs.
 */
export function fixtures(): Fixtures {
	if (!current) throw new Error('fixtures() needs a test that uses the page or baseURL');
	return current;
}

/**
 * The pages that axe checks in every theme (WEB-T08, WEB-T12).
 *
 * @returns Paths.
 */
export function mainPages(): string[] {
	const fx = fixtures();
	return [
		'/',
		'/?view=squares',
		`/sites/${fx.sites['Austin']}?view=split`,
		`/sites/${fx.sites['Austin']}?view=rows`,
		'/devices',
		`/devices/${fx.devices['core1']}?range=6h`,
		'/interfaces',
		`/interfaces/${fx.interfaces['core1/Gi0/0/1']}?range=6h`,
		`/devices/together?id=${fx.devices['core1']}&id=${fx.devices['branch3']}`,
		`/interfaces/together?id=${fx.interfaces['core1/Gi0/0/1']}&id=${fx.interfaces['core1/Gi0/0/2']}`,
		'/rankings',
		'/wan',
		'/health',
		'/identity-reviews',
		'/search?q=core'
	];
}

/**
 * The password the config generated for an account.
 *
 * @param user - `e2e-admin` or `e2e-operator`.
 * @returns The password (never printed).
 */
export function passwordOf(user: string): string {
	const value =
		process.env[user === ADMIN ? 'VAKR_E2E_ADMIN_PASSWORD' : 'VAKR_E2E_OPERATOR_PASSWORD'];
	if (!value) throw new Error('the Playwright config sets the e2e passwords');
	return value;
}

/**
 * Sign in through the API with the page's cookies.
 *
 * @param page - The page.
 * @param user - Which account.
 * @param base - The server, when not the default one.
 */
export async function signIn(page: Page, user = ADMIN, base = ''): Promise<void> {
	const answer = await page.request.post(`${base}/api/v1/auth/login`, {
		data: { username: user, password: passwordOf(user) }
	});
	expect(answer.status()).toBe(200);
}

/**
 * Collect CSP violations the page reports (WEB-T10).
 *
 * @param page - The page, before its first navigation.
 * @returns A function that returns the violations so far.
 */
export async function watchCsp(page: Page): Promise<() => Promise<string[]>> {
	await page.addInitScript(() => {
		const seen: string[] = [];
		(window as unknown as { __csp: string[] }).__csp = seen;
		document.addEventListener('securitypolicyviolation', (e) => {
			seen.push(`${e.violatedDirective} ${e.blockedURI}`);
		});
	});
	return () => page.evaluate(() => (window as unknown as { __csp: string[] }).__csp ?? []);
}

/**
 * Record every request whose origin differs from the page's (WEB-T10, UI-012).
 *
 * @param page - The page.
 * @param origin - The allowed origin.
 * @returns The list that fills as requests are made.
 */
export function watchOrigins(page: Page, origin: string): string[] {
	const foreign: string[] = [];
	page.on('request', (request) => {
		const url = request.url();
		if (!url.startsWith('data:') && new URL(url).origin !== origin) foreign.push(url);
	});
	return foreign;
}

/**
 * Wait until a page's data has loaded: no loading notice is left.
 *
 * @param page - The page.
 */
export async function settled(page: Page): Promise<void> {
	// The shell is empty until the app starts, so first wait for the page to render something.
	await expect(page.locator('main h1, main [data-state]').first()).toBeVisible();
	await expect(page.locator('[data-state="loading"]')).toHaveCount(0);
}

/**
 * Open the filters of a list that its one row does not show (E.59 #10).
 *
 * @param page - The page.
 * @returns The part that opened.
 */
export async function moreFilters(page: Page): Promise<Locator> {
	const button = page.getByTestId('more-filters');
	if ((await button.getAttribute('aria-expanded')) === 'false') await button.click();
	await expect(button).toHaveAttribute('aria-expanded', 'true');
	return page.getByTestId('more-filters-panel');
}

/**
 * Open a page and return the answer that the page itself got from one endpoint.
 *
 * A test that asks the API again reads another moment: when a poll leaves the time window
 * in between, the page and the test differ, and both are right.
 *
 * @param page - The page.
 * @param address - The page's address.
 * @param endpoint - Path and query of the API request, such as `/api/v1/devices?limit=1`.
 * @returns The JSON body.
 */
export async function openAndRead(page: Page, address: string, endpoint: string) {
	const answer = page.waitForResponse((r) => {
		const url = new URL(r.url());
		return url.pathname + url.search === endpoint;
	});
	await page.goto(address);
	return (await answer).json();
}

/**
 * What a graph's canvas shows, once it has drawn.
 *
 * @param graph - The graph's section, with one canvas in it.
 * @returns The picture as a data URL, to compare with another one.
 */
export async function picture(graph: Locator): Promise<string> {
	return graph.locator('canvas').evaluate(async (c) => {
		// Not requestAnimationFrame: a test with a fake clock holds it back.
		await Promise.resolve();
		return (c as HTMLCanvasElement).toDataURL();
	});
}

/**
 * Open a part of a page that opens, by its heading (Appendix E.58 #3).
 *
 * @param page - The page.
 * @param title - Such as `All facts`.
 * @returns The open part.
 */
export async function openPart(page: Page, title: string): Promise<Locator> {
	const part = page.locator(`details[data-part="${title}"]`);
	await part.locator('> summary').click();
	await expect(part).toHaveAttribute('open', '');
	return part;
}

/**
 * Open the form of the interface page that is open, with its **Edit** button.
 *
 * @param page - The page.
 */
export async function openForm(page: Page): Promise<void> {
	await page.getByRole('button', { name: 'Edit', exact: true }).click();
	await expect(page.locator('form[aria-label="Annotation"]')).toBeVisible();
}

/**
 * Open every part of the page that opens, so that a check of the page sees what is in them.
 *
 * @param page - The page.
 */
export async function openEveryPart(page: Page): Promise<void> {
	await page.evaluate(() => {
		for (const part of document.querySelectorAll('details')) part.open = true;
	});
}

/** A change of the answers of some addresses. */
interface Rewrite {
	path: RegExp;
	change: (json: never) => void;
}

const rewrites = new WeakMap<Page, Rewrite[]>();

/**
 * Change JSON answers of the API on their way to the page, for a case that the seed does not have.
 *
 * Several changes of one answer apply in the order in which they were asked for.
 *
 * @param page - The page, before it asks.
 * @param path - The paths whose answers change.
 * @param change - Changes the body in place.
 */
export async function rewrite(
	page: Page,
	path: RegExp,
	change: (json: never) => void
): Promise<void> {
	const all = rewrites.get(page) ?? [];
	all.push({ path, change });
	if (all.length > 1) return; // its route is there already
	rewrites.set(page, all);
	await page.route('**/api/v1/**', async (route) => {
		const at = new URL(route.request().url()).pathname;
		const mine = all.filter((r) => r.path.test(at));
		if (route.request().method() !== 'GET' || mine.length === 0) return route.fallback();
		const response = await route.fetch();
		if (!(response.headers()['content-type'] ?? '').includes('json'))
			return route.fulfill({ response });
		const json = (await response.json()) as never;
		for (const { change: apply } of mine) apply(json);
		return route.fulfill({ response, json });
	});
}
