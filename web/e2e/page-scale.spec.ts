/**
 * A custom page with the ping and the WAN circuits of 86 sites: its first drawing, its requests and
 * its memory (DASH-010, DASH-T06; Appendix E.61 #6, #16, E.63 #2, #3).
 *
 * The seed has a few sites, so the page's answer is changed to have 86, and the history routes answer for
 * each of them with the readings of one device. The numbers that E.63 names come from this test; the
 * limits leave room for a host with other work.
 *
 * @packageDocumentation
 */
import type { Page, Route } from '@playwright/test';
import { makePage, section, watchGraphs } from './pages-support.ts';
import { expect, rewrite, test } from './support.ts';

const SITES = 86;

/**
 * Give a section 86 sites, each with a device and a circuit of its own.
 *
 * @param page - The page, before it opens.
 */
async function manySites(page: Page): Promise<void> {
	type Site = { site: string; site_id: string; device: { device_id: string; name: string }; circuits: { ref: { interface_id: string } }[]; circuits_total: number }; // prettier-ignore
	await rewrite(page, /\/view$/, (json: { widgets: { sites: Site[]; total: number }[] }) => {
		const [w] = json.widgets;
		const one = w?.sites.find((s) => s.circuits.length > 0);
		if (!w || !one) throw new Error('the seed has no site with a circuit');
		const id = (n: number, kind: number) =>
			`0190a3c4-0000-7000-800${kind}-${String(n).padStart(12, '0')}`;
		w.total = SITES;
		w.sites = Array.from({ length: SITES }, (_, n) => {
			const site = structuredClone(one);
			Object.assign(site, { site: `Site ${n + 1}`, site_id: id(n, 1), circuits_total: 1 });
			Object.assign(site.device, { device_id: id(n, 2), name: `rtr-${n + 1}` });
			site.circuits = site.circuits.slice(0, 1);
			for (const c of site.circuits) c.ref.interface_id = id(n, 3);
			return site;
		});
	});
}

/**
 * Answer a history route for made-up subjects with the readings of a real one.
 *
 * @param page - The page, before it opens.
 * @param path - The route.
 * @param key - The parameter that names the subjects.
 * @param real - The subject with readings.
 * @param clone - Gives the answer of the real one to all.
 */
async function answerAll(
	page: Page,
	path: string,
	key: string,
	real: string,
	clone: (json: never, ids: string[]) => object
): Promise<void> {
	await page.route(`**${path}**`, async (route: Route) => {
		const url = new URL(route.request().url());
		const ids = url.searchParams.getAll(key);
		url.searchParams.delete(key);
		url.searchParams.append(key, real);
		const response = await route.fetch({ url: url.href });
		return route.fulfill({ response, json: clone((await response.json()) as never, ids) });
	});
}

/**
 * Give every made-up device and circuit the readings of a real one.
 *
 * @param page - The page, before it opens.
 * @param device - The device with readings.
 * @param circuit - The interface with readings.
 */
async function sameReadings(page: Page, device: string, circuit: string): Promise<void> {
	const pings = '/devices/history/reachability';
	await answerAll(page, pings, 'device', device, (json: { devices: object[] }, ids) => ({
		...json,
		devices: ids.map((device_id) => ({ ...json.devices[0], device_id }))
	}));
	const traffic = '/interfaces/history/traffic';
	await answerAll(page, traffic, 'interface', circuit, (json: { graphs: object[] }, ids) => ({
		...json,
		graphs: ids.map((subject_id) => ({ ...json.graphs[0], subject_id }))
	}));
}

/**
 * Measure the memory that the page's script holds.
 *
 * @param page - The page.
 * @returns A function that collects the garbage and returns what is left, in MiB.
 */
async function heapOf(page: Page): Promise<() => Promise<number>> {
	const tools = await page.context().newCDPSession(page);
	return async () => {
		await tools.send('HeapProfiler.collectGarbage');
		const { usedSize } = await tools.send('Runtime.getHeapUsage');
		return usedSize / 2 ** 20;
	};
}

/**
 * Go down the whole page with the wheel.
 *
 * @param page - The page.
 * @returns The most graphs that were drawn at one time.
 */
async function walk(page: Page): Promise<number> {
	let most = 0;
	for (let n = 0; n < 60; n += 1) {
		await page.mouse.wheel(0, 500);
		await page.waitForTimeout(60);
		most = Math.max(most, await page.locator('canvas').count());
	}
	return most;
}

test('DASH-010, E.63 #2, #3: 86 sites cost at first what a few do, and memory does not grow with the page', async ({
	page,
	campus
}) => {
	test.slow();
	const { devices, interfaces } = campus.fixtures;
	const made = await makePage(page, campus.url, [
		section('site_graphs', 'Sites', {
			look: 'ping_wan',
			height: 'low',
			limit: 100,
			collector: 'east'
		})
	]);
	await manySites(page);
	await sameReadings(page, devices['core1'] ?? '', interfaces['core1/Gi0/0/1'] ?? '');
	const seen = watchGraphs(page);
	const heap = await heapOf(page);
	await page.setViewportSize({ width: 1351, height: 640 });
	const began = Date.now();
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	await expect(page.locator('[data-site="Site 1"] canvas')).toHaveCount(2);
	const first = Date.now() - began;
	await page.waitForLoadState('networkidle');
	const asked = seen.asked.length;
	const before = await heap();

	const canvases = await walk(page);
	await expect(page.locator(`[data-site="Site ${SITES}"] canvas`)).toHaveCount(2);
	const after = await heap();
	const all = seen.asked.length;
	test.info().annotations.push({
		type: 'measured',
		description: `first graph ${first} ms, ${asked} requests before scrolling, ${all} for the whole page, at most ${seen.most} at a time, ${canvases} canvases, heap ${before.toFixed(0)} MiB, then ${after.toFixed(0)} MiB`
	});
	console.log(test.info().annotations.at(-1)?.description);
	expect(first).toBeLessThan(10_000);
	expect(asked, 'requests for the first window').toBeLessThanOrEqual(6);
	expect(all, 'one for six sites, for the pings and for the circuits').toBeLessThanOrEqual(
		2 * Math.ceil(SITES / 6)
	);
	expect(seen.most).toBeLessThanOrEqual(4);
	expect(canvases, 'graphs in memory').toBeLessThanOrEqual(48);
	expect(after, 'MiB of script memory after the whole page').toBeLessThan(150);
});
