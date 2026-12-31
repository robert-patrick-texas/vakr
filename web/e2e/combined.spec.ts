/**
 * Several interfaces as one: the figures, the ticks, the drawings of the traffic, the states of the ports,
 * and a request that fails (UI-004, UI-010, RATE-004, RATE-008, MPOS-008; Appendix E.80).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { combinedPage, holding, knownTraffic } from './combined-support.ts';
import { makePage, section, sectionOf, watchGraphs } from './pages-support.ts';
import { expect, rewrite, settled, test } from './support.ts';

/**
 * A figure of the strip.
 *
 * @param page - The page.
 * @param name - Such as `In`.
 * @returns The figure.
 */
const figure = (page: Page, name: string) =>
	page.getByTestId('sum-figures').locator(`[data-figure="${name}"]`);

test('RATE-004, RATE-008, E.80 #1 to #4: a circuit that is down leaves a sum of the others, and a tick asks for nothing', async ({
	page,
	campus
}) => {
	const known = { down: null as number | null };
	await knownTraffic(page, campus, known);
	const made = await combinedPage(page, campus);
	const at = `${campus.url}/dashboards/${made.id}?range=1h`;
	await page.goto(at);
	await expect(figure(page, 'In')).toContainText('1.00 Gbit/s');
	await expect(figure(page, 'Out')).toContainText('100 Mbit/s');
	await expect(figure(page, 'Use in / out')).toContainText('25.0 / 2.50 %');
	await expect(figure(page, 'Errors in / out')).toContainText('1.00 / 0 err/s');
	await expect(figure(page, 'Drops in / out')).toContainText('0 / 20.0 drop/s');
	await expect(figure(page, 'Packets in / out')).toContainText('10.0 / 5.00 kpkt/s');
	await expect(figure(page, 'Fullest')).toContainText('40.0%');
	await expect(figure(page, 'Fullest')).toContainText('Globex GLX-2002, inbound');

	known.down = 2;
	await page.goto(at);
	await expect(figure(page, 'In')).toContainText('at least 700 Mbit/s (3 of 4)');
	// The use of what is left: 700 of 3000, not 700 of 4000.
	await expect(figure(page, 'Use in / out')).toContainText('23.3 / 2.33 % (3 of 4)');
	await settled(page);
	const seen = watchGraphs(page);
	const total = page.getByTestId('volume').locator('tfoot th');
	await expect(total).toContainText('All 4');
	const tick = page.getByRole('checkbox', { name: 'ACME ACME-1001 in the sum' });
	await tick.uncheck();
	await expect(tick).toBeFocused();
	await expect(figure(page, 'In')).toContainText('700 Mbit/s');
	await expect(figure(page, 'In')).not.toContainText('at least');
	await expect(total).toContainText('3 of 4');
	await page.getByRole('checkbox', { name: 'Globex GLX-2002 in the sum' }).uncheck();
	await expect(figure(page, 'In')).toContainText('300 Mbit/s');
	await expect(figure(page, 'Fullest')).toContainText('Globex GLX-7002, inbound');
	for (const box of await page.getByRole('checkbox', { name: /in the sum$/ }).all())
		if (await box.isChecked()) await box.uncheck();
	await expect(page.getByText('Tick an interface to add it up.')).toBeVisible();
	await tick.check();
	await expect(page.locator('[data-graph="traffic"] canvas')).toHaveCount(1);
	// The strips of the ports ask for their states once they come into sight, and a tick for nothing.
	expect(seen.asked.filter((path) => !path.includes('/history/status'))).toEqual([]);
});

test('UI-010, E.80 #1: the traffic as one total, stacked, or each alone, without another request', async ({
	page,
	campus
}) => {
	await knownTraffic(page, campus, { down: null });
	const made = await combinedPage(page, campus, { look: 'traffic' });
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	const internet = sectionOf(page, 'Internet');
	await expect(internet.locator('[data-graph="traffic"] canvas')).toHaveCount(1);
	await settled(page);
	const seen = watchGraphs(page);
	await internet.getByRole('button', { name: 'Stacked' }).click();
	await expect(internet.locator('[data-graph="bands"] canvas')).toHaveCount(2);
	await expect(internet.locator('[data-graph="traffic"]')).toHaveCount(0);
	await internet.getByRole('button', { name: 'Each alone' }).click();
	const alone = internet.locator('[data-graph="traffic"]');
	await expect(alone).toHaveCount(4);
	await expect(alone.first().getByRole('heading')).toHaveText('ACME ACME-7001, Mbit/s');
	await page.getByRole('checkbox', { name: 'ACME ACME-7001 in the sum' }).uncheck();
	await expect(alone).toHaveCount(3);
	await internet.getByRole('button', { name: 'Total' }).click();
	await expect(internet.locator('[data-graph="traffic"] canvas')).toHaveCount(1);
	await expect(figure(page, 'In')).toContainText('900 Mbit/s');
	expect(seen.asked.filter((path) => !path.includes('/history/status'))).toEqual([]);
	// The section draws the traffic alone, so it has no figure of what it never read.
	await expect(page.getByTestId('sum-figures').locator('[data-figure]')).toHaveCount(4);
	// A window whose volume is not counted keeps its ticks.
	await page.goto(`${campus.url}/dashboards/${made.id}?range=400d`);
	await expect(page.getByText('The volume is counted for at most 90 days.')).toBeVisible();
	await expect(page.getByRole('checkbox', { name: /in the sum$/ })).toHaveCount(4);
	// vakr keeps 7 days of states, so the words of a strip claim no more.
	const port = page.locator('[data-port-state]').first();
	await port.scrollIntoViewIfNeeded();
	await expect(port).toContainText('last 7 days: ');
	await expect(port.getByRole('img')).toHaveAttribute('aria-label', /: last 7 days: /);
});

test('UI-014, UI-015, E.80 #2: after a refresh that failed the old sum has the time of its answer', async ({
	page,
	campus
}) => {
	await knownTraffic(page, campus, { down: null, made: '2026-06-01T18:05:09Z' });
	let views = 0;
	await rewrite(page, /\/dashboards\/[^/]+\/view$/, (json: { generated_at: string }) => {
		json.generated_at = new Date(Date.parse(json.generated_at) + views * 120_000).toISOString();
		views += 1;
	});
	let failing = false;
	await page.route(/\/interfaces\/history\/traffic/, (route) =>
		failing
			? route.fulfill({ status: 500, json: { error: { code: 'internal', message: 'broken' } } })
			: route.fallback()
	);
	const made = await combinedPage(page, campus);
	await page.clock.install();
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	await expect(figure(page, 'In')).toContainText('1.00 Gbit/s');
	await settled(page);
	failing = true;
	await page.clock.runFor('01:02');
	const stale = page.locator('[data-state="stale"]').first();
	await expect(stale).toContainText('showing the answer from 13:05:09 CDT');
	await expect(page.locator('[data-graph="traffic"] canvas')).toHaveCount(1);
	await expect(figure(page, 'In')).toContainText('at 13:05');
	await expect(figure(page, 'Fullest')).toContainText('Globex GLX-2002, inbound at 13:05');
	await expect(figure(page, 'Packets in / out')).not.toContainText('at 13:05');
});

test('UI-015, RATE-004, E.80 #4, #5: another range takes the old numbers and words away at once', async ({
	page,
	campus
}) => {
	const made = await combinedPage(page, campus, { look: 'traffic' });
	const hold = await holding(page, /\/history\/(volume|status|traffic)/);
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	const volume = page.getByTestId('volume');
	const port = page.locator('[data-port-state]').first();
	await expect(volume.locator('tfoot td.num').first()).toHaveText(/[KMG]B$/);
	await port.scrollIntoViewIfNeeded();
	await expect(port).not.toContainText('loading');
	await settled(page);
	hold.on = true;
	await page.getByRole('button', { name: '24h', exact: true }).click();
	await expect(volume.locator('caption')).toHaveText('Volume in 24h, loading…');
	await expect(volume.locator('tfoot td.num').first()).toHaveText('—');
	await expect(volume.getByRole('checkbox')).toHaveCount(4);
	await expect(port).toContainText('loading');
	await expect(figure(page, 'In')).toContainText('loading');
	hold.on = false;
	await expect(volume.locator('tfoot td.num').first()).toHaveText(/[KMGT]B$/);
	await expect(port).not.toContainText('loading');
});

test('UI-004, E.80 #1: the graphs keep their room while another range loads, in each drawing', async ({
	page,
	campus
}) => {
	await knownTraffic(page, campus, { down: null, oneWay: 1 });
	const hold = await holding(page, /\/history\/(traffic|errors|volume)/);
	const volume = page.getByTestId('volume');
	const top = async () => (await volume.boundingBox())?.y ?? NaN;
	const graphs = page.locator('[data-graph] canvas');
	const keepsRoom = async (many: number, range: string) => {
		await expect(graphs).toHaveCount(many);
		await settled(page);
		const before = await top();
		hold.on = true;
		await page.getByRole('button', { name: range, exact: true }).click();
		await expect(page.getByText(/^Loading (traffic|errors)…$/)).toBeVisible();
		await expect(volume.locator('caption')).toContainText('loading…');
		// The room is in whole pixels.
		expect(Math.abs((await top()) - before)).toBeLessThan(1);
		hold.on = false;
		await expect(graphs).toHaveCount(many);
	};
	const traffic = await combinedPage(page, campus, { look: 'traffic' });
	await page.goto(`${campus.url}/dashboards/${traffic.id}?range=1h`);
	await keepsRoom(1, '6h');
	await page.getByRole('button', { name: 'Stacked' }).click();
	await keepsRoom(2, '24h');
	await page.getByRole('button', { name: 'Each alone' }).click();
	await keepsRoom(4, '7d');
	// A line above the graphs goes with the old range, and leaves its room.
	const errors = await combinedPage(page, campus, { look: 'errors' });
	await page.goto(`${campus.url}/dashboards/${errors.id}?range=1h`);
	await expect(page.getByText(/^No count of drops in one direction/)).toBeVisible();
	await keepsRoom(2, '6h');
});

test('RATE-004, E.80 #8: a circuit with traffic and no count of packets is missing from the packets alone', async ({
	page,
	campus
}) => {
	await knownTraffic(page, campus, { down: null, uncounted: 2, oneWay: 1 });
	const made = await combinedPage(page, campus);
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	await expect(
		page.getByText('No count of packets, so not in their sum: ACME ACME-1001.')
	).toBeVisible();
	// Drops have two counters, and a device may have one of them (E.57 #3).
	await expect(
		page.getByText('No count of drops in one direction, so not in that sum: Globex GLX-7002.')
	).toBeVisible();
	await expect(page.getByText(/^No count of drops, /)).toHaveCount(0);
	await expect(page.getByText(/^Not measured in this window/)).toHaveCount(0);
	await expect(figure(page, 'In')).toContainText('1.00 Gbit/s');
	await expect(figure(page, 'Drops in / out')).toContainText('/ 20.0 drop/s');
	await expect(figure(page, 'Packets in / out')).toContainText('(3 of 4)');
});

test('UI-011, E.80 #2: every figure stands inside a section of half the width', async ({
	page,
	campus
}) => {
	const made = await combinedPage(page, campus, { width: 'half' });
	await page.setViewportSize({ width: 1265, height: 1000 });
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	await expect(figure(page, 'Packets in / out')).toContainText('pkt/s');
	const edges = await page.getByTestId('sum-figures').evaluate((strip) => ({
		strip: strip.getBoundingClientRect().right,
		figures: [...strip.children].map((one) => one.getBoundingClientRect().right)
	}));
	expect(edges.figures).toHaveLength(7);
	expect(Math.max(...edges.figures)).toBeLessThanOrEqual(edges.strip);
});

test('UI-002, MPOS-008, E.80 #5: the states are read when they come into sight, from the chosen collector', async ({
	page,
	campus
}) => {
	// Nothing is missing here: the reason for a missing stretch is asked for at once, from the same timeline.
	await knownTraffic(page, campus, { down: null });
	const made = await combinedPage(page, campus, { look: 'traffic', height: 'high' });
	const seen = watchGraphs(page);
	await page.setViewportSize({ width: 1400, height: 360 });
	await page.goto(`${campus.url}/dashboards/${made.id}?range=6h`);
	await expect(page.locator('[data-graph="traffic"] canvas')).toHaveCount(1);
	const states = () => seen.asked.filter((path) => path.includes('/history/status'));
	expect(states()).toEqual([]);
	const port = page.locator(`[data-port-state="${campus.fixtures.interfaces['core1/Gi0/0/1']}"]`);
	await page.getByTestId('volume').scrollIntoViewIfNeeded();
	await page.mouse.wheel(0, 2000);
	// The seed has this port down for ten minutes, and without samples for half an hour.
	await expect(port).toContainText(/down .* to /);
	await expect(port.getByRole('img')).toHaveAttribute('aria-label', /^State of ACME ACME-1001: /);
	expect(states()).toHaveLength(4);
	expect(seen.most).toBeLessThanOrEqual(4);
	// west pings the same devices and reads no traffic: its sum is not that of east.
	await page.getByRole('button', { name: 'West', exact: true }).click();
	await expect(
		page.getByText(/^Not measured in this window, so not in the sum: ACME/)
	).toBeVisible();
	await expect(figure(page, 'In')).toContainText('—');
});

test('UI-014, E.80 #1: an answer that fails gives no sum that is too small, and a port-channel is named', async ({
	page,
	campus
}) => {
	const { interfaces } = campus.fixtures;
	const ports = Array.from({ length: 8 }, (_, n) => interfaces[`core1/Gi1/0/${n + 1}`]);
	await rewrite(page, /\/dashboards\/[^/]+\/view$/, (json: { widgets: { interfaces: { ref: { name: string } }[] }[] }) => {
		const [first] = json.widgets[0]?.interfaces ?? [];
		if (first) first.ref.name = 'Port-channel1';
	}); // prettier-ignore
	await page.route(/\/interfaces\/history\/packets/, (route) =>
		route
			.request()
			.url()
			.includes(ports[7] ?? '')
			? route.fulfill({ status: 503, json: { error: { code: 'unavailable', message: 'busy' } } })
			: route.continue()
	);
	const made = await makePage(page, campus.url, [
		section('combined', 'Ports', { look: 'all', height: 'low', interfaces: ports })
	]);
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	await expect(page.locator('[data-graph="traffic"] canvas')).toHaveCount(1);
	await expect(page.locator('[data-graph="packets"]')).toHaveCount(0);
	await expect(figure(page, 'Packets in / out')).toContainText('could not be read', {
		timeout: 30_000
	});
	await expect(figure(page, 'In')).toContainText('bit/s');
	await expect(page.getByTestId('volume').locator('tbody tr')).toHaveCount(8);
	// The first port is a port-channel now, and one of the others may be a member of it.
	const twice = page.getByTestId('counted-twice');
	await expect(twice).toContainText('Port-channel1 and Gi1/0/2');
	await page.getByRole('checkbox', { name: 'core1 Port-channel1 in the sum' }).uncheck();
	await expect(twice).toHaveCount(0);
});
