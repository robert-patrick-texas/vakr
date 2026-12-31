/**
 * Custom pages draw every kind of section, for a set of devices and for any device (UI-004,
 * UI-014, DASH-T06, ADR-041; Appendix E.61 #4, E.63 #1 to #8).
 *
 * @packageDocumentation
 */
import type { Locator, Page } from '@playwright/test';
import { makePage, section, sectionOf, watchGraphs, type Body } from './pages-support.ts';
import { expect, rewrite, settled, test } from './support.ts';

/** What each kind shows once it is drawn: a part that only it has. */
const OF_DEVICE: [Body, string][] = [
	[section('head', 'Head'), '.device-header h3'],
	[section('key_figures', 'Figures'), '[data-testid="figures"]'],
	[section('ping_strips', 'Strips'), '[data-track="ping"]'],
	[section('delay_graph', 'Delay', { look: 'color' }), '[data-graph="delay"]'],
	[section('ping_graph', 'Ping graph'), '[data-graph="ping"] canvas'],
	[section('graph_numbers', 'Numbers'), 'table.summary'],
	[section('facts', 'Facts'), 'dl.facts'],
	[section('hardware', 'Hardware'), 'details[data-part="Hardware"][open]'],
	[section('discovery', 'Discovery'), 'details[data-part="Identity reviews"][open]'],
	[section('interface_graphs', 'Graphs', { which: 'wan', look: 'errors' }), '[data-graph="errors"] canvas'],
	[section('interface_table', 'Table', { which: 'all' }), 'tbody tr']
]; // prettier-ignore

test('UI-004, E.63 #1: a page for any device draws each kind with the device page’s own parts', async ({
	page,
	campus
}) => {
	test.slow(); // each section is scrolled to and drawn
	const bodies = OF_DEVICE.map(([body]) => body);
	const made = await makePage(page, campus.url, bodies, { about: 'device' });
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	await expect(page.getByText('This page opens for one device. Choose it here.')).toBeVisible();
	const { core1, dist1 } = campus.fixtures.devices;
	await page.getByRole('combobox', { name: 'Open for another device' }).fill('core1');
	await page.getByRole('option', { name: /core1/ }).first().click();
	await expect(page).toHaveURL(new RegExp(`device=${core1}`));
	for (const [body, part] of OF_DEVICE) {
		const one = sectionOf(page, String(body['title']));
		await one.scrollIntoViewIfNeeded();
		await expect(one.locator(part).first(), String(body['kind'])).toBeVisible();
	}
	await expect(page.getByTestId('unknown-kind')).toHaveCount(0);
	// The next device in the order of the names.
	await page.getByRole('link', { name: 'Next device, dist1' }).click();
	await expect(page).toHaveURL(new RegExp(`device=${dist1}`));
	await expect(page.locator('.device-header h3')).toHaveText('dist1');
	await expect(page.getByTestId('dashboard-freshness')).toContainText(`?device=${dist1}`);
});

test('UI-004, E.63 #1: a page for a set of devices draws each kind', async ({ page, campus }) => {
	test.slow();
	const { interfaces, sites } = campus.fixtures;
	const every: [Body, string][] = [
		[section('attention', 'Attention'), 'tbody tr'],
		[section('group_delay', 'Group'), '[data-graph="group-delay"] canvas'],
		[section('counts', 'Counts', { width: 'half' }), '[data-testid="state-figures"]'],
		[section('health', 'Health', { width: 'half' }), 'table'],
		[section('wan_circuits', 'WAN'), 'tbody tr'],
		[section('high_priority', 'High'), 'tbody tr'],
		[section('events', 'Events'), 'h3'],
		[section('browse', 'Browse'), 'details[data-part="Browse"][open] a[href*="/sites/"]'],
		[section('site_facts', 'Site', { site_id: sites['Houston Campus'] }), 'dl.facts'],
		[section('note', 'Note', { text: 'Line one\n\tand two' }), '.note'],
		[section('interface_graphs', 'Use', { which: 'wan', look: 'use' }), '[data-graph="use"] canvas'],
		[section('interface_graphs', 'Packets', { which: 'wan', look: 'packets' }), '[data-graph="packets"] canvas'],
		[section('interface_graphs', 'State', { which: 'wan', look: 'state' }), '[data-graph="state"] canvas'],
		[section('interface_table', 'Table', { which: 'wan_sticky' }), 'tbody tr'],
		[section('site_graphs', 'Sites', { look: 'ping_wan', height: 'low' }), '[data-site] canvas'],
		[section('bands', 'Bands', { look: 'three', interfaces: [interfaces['core1/Gi0/0/1']] }), '[data-graph="bands"] canvas'],
		[section('ranking', 'Ranking', { ranking: 'errors' }), 'table'],
		[section('devices', 'Plot', { look: 'dots' }), '[data-plot="dots"] [data-mark]']
	]; // prettier-ignore
	const made = await makePage(page, campus.url, every.map(([body]) => body)); // prettier-ignore
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	for (const [body, part] of every) {
		const one = sectionOf(page, String(body['title']));
		await one.scrollIntoViewIfNeeded();
		await expect(one.locator(part).first(), String(body['kind'])).toBeVisible();
	}
	// The site with the worst device comes first, and names it (E.61 #11).
	await sectionOf(page, 'Sites').scrollIntoViewIfNeeded();
	const first = page.locator('[data-site]').first();
	await expect(first).toContainText(/\d+ of \d+ need attention/);
});

test('UI-014, E.63 #1: a kind that this release does not know says so, and hides nothing else', async ({
	page,
	campus
}) => {
	const made = await makePage(page, campus.url, [section('counts', 'Counts'), section('note', 'Note', { text: 'Still here' })]); // prettier-ignore
	await rewrite(page, /\/view$/, (json: { widgets: { kind: string }[] }) => {
		if (json.widgets[0]) json.widgets[0].kind = 'moon_phase';
	});
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	await expect(page.getByTestId('unknown-kind')).toHaveText(
		'This release does not know the section “Moon phase”.'
	);
	await expect(page.locator('.note')).toHaveText('Still here');
});

/**
 * Check that the slider says the graphs in the window first, and how many more there are.
 *
 * @param page - The page, scrolled to the graphs of traffic, with the keyboard on the slider.
 * @param slider - The slider.
 */
async function saysWhatIsInSight(page: Page, slider: Locator): Promise<void> {
	await expect(slider).toHaveAttribute('aria-valuetext', /Traffic: Inbound .*and \d+ more graphs/);
	await page.evaluate(() => window.scrollTo(0, 0));
	await expect(page.locator('[data-graph="ping"] canvas').first()).toBeInViewport();
	await page.keyboard.press('ArrowLeft');
	await expect(slider).toHaveAttribute(
		'aria-valuetext',
		/: Ping from east: delay .*jitter .*loss /
	);
}

test('E.63 #2, #3, #6, #7: graphs load as they come near, four at a time, on one axis, with one mark', async ({
	page,
	campus
}) => {
	const bodies = [
		section('ping_graph', 'Ping'),
		section('delay_graph', 'Delay', { look: 'line' }),
		section('interface_graphs', 'Traffic', { which: 'all', height: 'low', limit: 24 }),
		section('interface_graphs', 'Errors', { which: 'all', look: 'errors', height: 'low' })
	];
	const made = await makePage(page, campus.url, bodies, { about: 'device' });
	const seen = watchGraphs(page);
	await page.setViewportSize({ width: 1351, height: 640 });
	await page.goto(`${campus.url}/dashboards/${made.id}?device=${campus.fixtures.devices['core1']}`);
	await expect(page.locator('[data-graph="ping"] canvas')).toHaveCount(2);
	await settled(page);
	expect(
		seen.asked.filter((a) => a.includes('/errors')),
		'the errors are far below'
	).toEqual([]);
	await sectionOf(page, 'Traffic').scrollIntoViewIfNeeded();
	const traffic = page.locator('[data-graph="traffic"] .u-over');
	await expect(traffic.first()).toBeVisible();
	// Every plot of one width starts and ends at the same pixel, whatever stands beside it.
	const edges = () =>
		page.locator('.u-over').evaluateAll((plots) => {
			// A graph that was made a moment ago has no size yet.
			const boxes = plots.map((p) => p.getBoundingClientRect()).filter((b) => b.width > 0);
			return {
				many: boxes.length > 3,
				at: [...new Set(boxes.map((b) => `${b.left} ${b.right}`))].length
			};
		});
	await expect.poll(edges).toEqual({ many: true, at: 1 });
	// One slider: each graph says its values at the moment, beside its name.
	const legend = page.locator('[data-graph="traffic"] .u-legend').first();
	const newest = await legend.innerText();
	const slider = page.getByRole('slider', { name: 'Read values point by point' });
	await slider.focus();
	for (let n = 0; n < 40; n += 1) await page.keyboard.press('ArrowLeft');
	await expect(legend).not.toHaveText(newest);
	await saysWhatIsInSight(page, slider);
	const marks = await page
		.locator('.u-cursor-x')
		.evaluateAll((lines) => lines.map((l) => l.getBoundingClientRect().left.toFixed(1)));
	expect(new Set(marks).size, marks.join('; ')).toBe(1);
	expect(seen.most).toBeLessThanOrEqual(4);
});

test('E.63 #7, #8: a refresh moves the window of every graph together, and a failed one says so', async ({
	page,
	campus
}) => {
	const made = await makePage(page, campus.url, [section('ping_graph', 'Ping')], {
		about: 'device',
		refresh_s: 15
	});
	const seen = watchGraphs(page);
	let broken = false;
	let views = 0;
	await page.route(/\/view/, async (route) => {
		if (broken) return route.fulfill({ status: 503, json: { error: { code: 'unavailable', message: 'no store' } } }); // prettier-ignore
		const response = await route.fetch();
		const json = (await response.json()) as { generated_at: string };
		// Each answer is two minutes after the one before it.
		json.generated_at = new Date(Date.parse(json.generated_at) + views * 120_000).toISOString();
		views += 1;
		return route.fulfill({ response, json });
	});
	await page.clock.install();
	await page.goto(`${campus.url}/dashboards/${made.id}?device=${campus.fixtures.devices['core1']}`);
	await expect(page.locator('[data-graph="ping"] canvas')).toHaveCount(2);
	const ends = () => seen.asked.map((a) => new URLSearchParams(a.split('?')[1]).get('end'));
	expect(new Set(ends()).size).toBe(1);
	await page.clock.runFor('00:16');
	await expect.poll(() => new Set(ends()).size).toBe(2);
	broken = true;
	await page.clock.runFor('00:16');
	for (let n = 0; n < 4; n += 1) await page.clock.runFor('00:04'); // its two retries
	await expect(page.locator('[data-state="stale"]')).toContainText('The last refresh failed');
	await expect(page.locator('[data-graph="ping"] canvas')).toHaveCount(2);
	expect(new Set(ends()).size, 'the window stays').toBe(2);
});
