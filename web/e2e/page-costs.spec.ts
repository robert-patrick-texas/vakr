/**
 * What a page asks the API for (12.9, UI-004, DASH-010; Appendix E.82).
 *
 * The overview, the lists and the pages of a device and an interface are open all day. A feature that other
 * pages have must not make them ask for more, so their requests are written down here. A new line in one of
 * these lists is a decision, and not a side effect. The size of their script has a limit in the build
 * (`scripts/page-budget.js`).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { circuitsOf, example } from './examples-support.ts';
import { makePage, section, sectionOf, watchGraphs } from './pages-support.ts';
import { expect, fixtures, settled, signIn, test } from './support.ts';

const UUID = /[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}/g;

/** What every page asks: who reads it, the release, and the sites of the search box. */
const FRAME = ['/auth/session', '/sites', '/version'];

/** What each page asked before there were combined graphs, each path once. */
const LISTS = [...FRAME, '/collectors', '/groups', '/regions', '/tags'];
const OVERVIEW = [
	...FRAME,
	'/devices/history/reachability',
	'/latency',
	'/overview',
	'/site-summaries'
];
const DEVICE = [
	...FRAME,
	'/dashboards',
	'/devices/:id',
	'/devices/:id/hardware',
	'/devices/:id/hardware/history',
	'/devices/:id/history/reachability',
	'/devices/:id/interfaces',
	'/devices/:id/record',
	'/identity-reviews',
	'/operations'
];
const INTERFACE = [
	...FRAME,
	'/interfaces/:id',
	'/interfaces/:id/annotation',
	'/interfaces/:id/history/errors',
	'/interfaces/:id/history/packets',
	'/interfaces/:id/history/status',
	'/interfaces/:id/history/traffic',
	'/interfaces/:id/history/utilization',
	'/interfaces/:id/identity-history'
];

/**
 * Go down to the end of a page, and wait for what that asks for.
 *
 * @param page - The page.
 */
async function toTheEnd(page: Page): Promise<void> {
	for (let n = 0; n < 12; n += 1) {
		await page.mouse.wheel(0, 500);
		await page.waitForTimeout(60);
	}
	await page.waitForTimeout(600);
	await settled(page);
}

/**
 * Open a page, go down to its end, and count its requests.
 *
 * @param page - The browser's page.
 * @param path - The address.
 * @returns Each path that it asked the API for, with `:id` for a UUID, as often as it asked.
 */
async function requestsOf(page: Page, path: string): Promise<string[]> {
	const asked: string[] = [];
	const count = (request: { url: () => string }) => {
		const at = new URL(request.url()).pathname;
		if (at.startsWith('/api/v1/')) asked.push(at.replace('/api/v1', '').replace(UUID, ':id'));
	};
	page.on('request', count);
	await page.goto(path);
	await settled(page);
	await page.waitForLoadState('networkidle');
	await toTheEnd(page);
	page.off('request', count);
	return asked.sort();
}

test('E.82: the pages that people open all day ask for no more than before', async ({ page }) => {
	await signIn(page);
	await page.setViewportSize({ width: 1400, height: 1000 });
	const { devices, interfaces } = fixtures();
	const pages: [string, string[]][] = [
		['/', OVERVIEW],
		['/devices', [...LISTS, '/devices']],
		['/interfaces', [...LISTS, '/interfaces']],
		[`/devices/${devices['core1']}?range=6h`, DEVICE],
		[`/interfaces/${interfaces['core1/Gi0/0/1']}?range=6h`, INTERFACE]
	];
	for (const [path, before] of pages)
		expect.soft(await requestsOf(page, path), path).toEqual([...before].sort());
});

test('E.82, UI-004: the graphs of a group ask nothing out of sight, then once each, four at a time', async ({
	page,
	groups
}) => {
	const { url } = groups;
	const circuits = circuitsOf(groups);
	const made = await makePage(page, url, [
		section('interface_table', 'All ports', { which: 'all', limit: 60 }),
		...example(circuits)
	]);
	const seen = watchGraphs(page);
	await page.setViewportSize({ width: 1400, height: 700 });
	await page.goto(`${url}/dashboards/${made.id}?range=6h`);
	await settled(page);
	await page.waitForLoadState('networkidle');
	expect(seen.asked, 'the graphs are far below').toEqual([]);

	for (const title of ['East', 'West', 'Internet']) {
		await sectionOf(page, title).scrollIntoViewIfNeeded();
		await expect(sectionOf(page, title).locator('canvas').first(), title).toBeVisible();
	}
	await toTheEnd(page);
	const of = (path: string) => seen.asked.filter((a) => a.startsWith(`/api/v1${path}?`));
	expect(of('/devices/history/reachability'), 'one for each group').toHaveLength(2);
	for (const kind of ['traffic', 'packets', 'errors']) {
		const [one = '', ...more] = of(`/interfaces/history/${kind}`);
		expect(more, `${kind}: one request for all four circuits`).toEqual([]);
		for (const id of circuits) expect(one).toContain(id);
	}
	const again = seen.asked.filter((path, n) => seen.asked.indexOf(path) !== n);
	expect(again, 'nothing is asked twice').toEqual([]);
	expect(seen.most, 'at one time').toBeLessThanOrEqual(4);

	// Reading the graphs costs nothing: the pointer and the slider ask for no more.
	const before = seen.asked.length;
	const box = await sectionOf(page, 'Internet').locator('canvas').first().boundingBox();
	if (!box) throw new Error('the graph has no place on the page');
	for (let n = 1; n < 20; n += 1)
		await page.mouse.move(box.x + (box.width * n) / 20, box.y + box.height / 2);
	await page.waitForTimeout(300);
	expect(seen.asked.length, 'requests of the pointer').toBe(before);
});
