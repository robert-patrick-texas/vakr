/**
 * The graphs of one device and one interface as one picture (UI-010, UI-011, UI-017, ICMP-009,
 * MPOS-008, WEB-T05, WEB-T08, WEB-T09; Appendix E.58): one cursor over all of them, the ways to
 * draw, two collectors that are never joined, a device that is down in words, the state of a
 * port, and dropped packets.
 *
 * Where the seed has no such device, the test changes the API's answer on its way to the page.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { allCollectorsWell, twoCollectors } from './laptop-support.ts';
import { expect, fixtures, openPart, picture, settled, signIn, test } from './support.ts';

test.beforeEach(async ({ page }) => signIn(page));

/**
 * Change one JSON answer on its way to the page.
 *
 * @param page - The page, before it opens.
 * @param url - Which answers.
 * @param change - Changes the body in place.
 */
async function rewrite(page: Page, url: string, change: (json: never) => void): Promise<void> {
	await page.route(url, async (route) => {
		if (route.request().method() !== 'GET') return route.fallback();
		const response = await route.fetch();
		const json = (await response.json()) as never;
		change(json);
		return route.fulfill({ response, json });
	});
}

test('E.58 #13: the pointer over one graph marks the moment in all of them', async ({ page }) => {
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?range=6h&view=three`);
	await settled(page);
	const graphs = ['traffic', 'utilization', 'errors', 'packets'];
	const lines = () =>
		page.evaluate(
			(names) =>
				names.map((name) => {
					const over = document.querySelector(`[data-graph="${name}"] .u-over`);
					const line = over?.querySelector('.u-cursor-x');
					if (!over || !line) return -1;
					const at = line.getBoundingClientRect().left - over.getBoundingClientRect().left;
					return at / over.getBoundingClientRect().width;
				}),
			graphs
		);
	const moment = page.getByTestId('moment').first();
	await expect(moment).toHaveText('Newest values');
	expect((await lines()).every((at) => at < 0)).toBe(true);
	const over = page.locator('[data-graph="traffic"] .u-over');
	const box = (await over.boundingBox()) ?? { x: 0, y: 0, width: 0, height: 0 };
	await page.mouse.move(box.x + box.width / 4, box.y + 40);
	await expect(moment).toHaveText(/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/);
	await expect.poll(async () => Math.min(...(await lines()))).toBeGreaterThan(0.2);
	for (const at of await lines()) expect(Math.abs(at - 0.25)).toBeLessThan(0.02);
	await expect(page.locator('.over line')).toHaveAttribute('x1', /^2[45]\.\d+%$/); // the states
	await page.mouse.move(5, 5);
	await expect(moment).toHaveText('Newest values');
	await expect.poll(async () => Math.max(...(await lines()))).toBeLessThan(0);
});

test('E.58 #13, WEB-T08: the slider holds a moment, says every graph, and Now lets go', async ({
	page
}) => {
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?range=6h&view=three`);
	await settled(page);
	const slider = page.getByRole('slider', { name: 'Read values point by point' });
	await expect(slider).toHaveCount(1); // one for the page
	await slider.focus();
	await page.keyboard.press('PageDown');
	for (const words of [
		/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d: /,
		/Traffic: Inbound \(east\) [\d.]+ Mbit\/s, Outbound \(east\) [\d.]+ Mbit\/s/,
		/Use of capacity: Inbound \(east\) [\d.]+ %/,
		/Errors: Input errors \(east\) /,
		/Packets: Inbound \(east\) /,
		/State: admin up, oper up since /
	])
		await expect(slider).toHaveAttribute('aria-valuetext', words);
	const held = await page.getByTestId('moment').first().textContent();
	expect(held).not.toBe('Newest values');
	await page.mouse.move(5, 300); // the pointer elsewhere does not let it go
	await expect(page.getByTestId('moment').first()).toHaveText(held ?? '');
	await page.getByRole('button', { name: 'Now', exact: true }).click();
	await expect(page.getByTestId('moment').first()).toHaveText('Newest values');
	// A moment that the next range does not hold is let go.
	await slider.press('Home');
	await page.getByRole('button', { name: '1h', exact: true }).click();
	await expect(page.getByTestId('moment').first()).toHaveText('Newest values');
	// The bar stays in sight while the page scrolls.
	await page.locator('[data-graph="packets"]').scrollIntoViewIfNeeded();
	await expect(slider).toBeInViewport();
});

test('E.58 #11: the view is in the address and the browser keeps it', async ({ page }) => {
	const address = `/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}`;
	await page.goto(`${address}?range=6h`);
	await settled(page);
	await expect(page.locator('[data-graph]')).toHaveCount(4);
	await page.getByRole('button', { name: 'One graph' }).click();
	await expect(page).toHaveURL(/range=6h.*view=one/);
	await expect(page.locator('[data-graph="utilization"]')).toHaveCount(0);
	await page.getByRole('button', { name: 'Use of capacity' }).click();
	await expect(page.locator('[data-graph="utilization"]')).toBeVisible();
	await expect(page.locator('[data-graph="traffic"]')).toHaveCount(0);
	await page.goto(address); // no view in the address: the browser's last choice
	await settled(page);
	await expect(page.getByRole('button', { name: 'One graph' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	await page.goto(`${address}?view=three`); // the address wins, for this visit
	await settled(page);
	await expect(page.locator('[data-graph]')).toHaveCount(4);
});

test('E.58 #6: the delay is drawn as a line, a line and its range, or colour', async ({ page }) => {
	await page.goto(`/devices/${fixtures().devices['core1']}?range=6h`);
	await settled(page);
	const delay = page.locator('[data-graph="delay"]');
	const drawing = page.getByRole('group', { name: 'Show delay as' });
	await expect(drawing.getByRole('button', { name: 'Line and range' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	const range = await picture(delay);
	await drawing.getByRole('button', { name: 'Line', exact: true }).click();
	await expect.poll(async () => (await picture(delay)) === range).toBe(false);
	await drawing.getByRole('button', { name: 'Colour' }).click();
	const shades = page.getByTestId('delay-shades');
	await expect(
		shades.getByRole('img', { name: /^Delay from east\. From .* ms to .* ms\.$/ })
	).toBeVisible();
	await expect(shades.getByTestId('shade-now')).toHaveText(/^\s*from east [\d.]+ ms\s*$/);
	await page.reload();
	await settled(page);
	await expect(shades).toBeVisible(); // this browser keeps it
	expect(page.url()).not.toContain('colour');
	expect(await page.evaluate(() => document.cookie)).not.toContain('delay');
});

test('MPOS-008, E.58 #4, #5: two collectors have a strip and a line each, never one mean', async ({
	page
}) => {
	await allCollectorsWell(page);
	await twoCollectors(page);
	await page.goto(`/devices/${fixtures().devices['core1']}?range=6h`);
	await settled(page);
	await expect(page.locator('[data-track="ping"]')).toHaveCount(2);
	await expect(page.getByRole('img', { name: /^Ping from west\. .*No answer/ })).toBeVisible();
	const legend = page.locator('[data-graph="delay"] .u-legend');
	for (const series of ['Median (east)', 'Loss (east)', 'Median (west)', 'Loss (west)'])
		await expect(legend).toContainText(series);
	await page.getByRole('slider').press('PageDown');
	const said = (await page.getByRole('slider').getAttribute('aria-valuetext')) ?? '';
	const [, east, west] =
		/from east median ([\d.]+) ms.*from west median ([\d.]+) ms/.exec(said) ?? [];
	expect(Number(west) / Number(east)).toBeCloseTo(1.6, 1);
});

test('E.58 #5: a collector with no reading has words, and no empty graph', async ({ page }) => {
	await page.goto(`/devices/${fixtures().devices['core1']}?range=6h`);
	await settled(page);
	await expect(page.getByTestId('ping-words')).toContainText(
		/west:\s*Not measured in this window\./
	);
	await expect(page.locator('[data-track="ping"]')).toHaveCount(1);
	await expect(page.locator('[data-graph="delay"] canvas')).toHaveCount(1);
	const part = await openPart(page, 'About these graphs');
	await expect(part.locator('table.summary tr', { hasText: 'Median RTT (west)' })).toHaveCount(1);
});

test('E.58 #7: a device that is down says since when and its last answer, or that neither is known', async ({
	page
}) => {
	const id = fixtures().devices['branch3'];
	await page.goto(`/devices/${id}?range=1h`);
	await settled(page);
	const words = page.getByTestId('status-since');
	await expect(words).toContainText('no answer in the window shown');
	await rewrite(page, `**/api/v1/devices/${id}`, (json: { row: { status_since: string } }) => {
		json.row.status_since = new Date(Date.now() - 42 * 60_000).toISOString();
	});
	await rewrite(
		page,
		`**/devices/${id}/history/reachability?**`,
		(json: { positions: { loss: { points: { value: number }[] } }[] }) => {
			const point = json.positions[0]?.loss.points[3];
			if (point) point.value = 20;
		}
	);
	await page.reload();
	await settled(page);
	await expect(words).toHaveText(/^since (.* )?\d\d:\d\d, 42 min; last answer (.* )?\d\d:\d\d$/);
	await expect(page.getByTestId('ping-words')).toContainText(/No answer since/);
});

test('E.56 #13, E.58 #4: maintenance has a state of its own on the ping strip', async ({
	page
}) => {
	await rewrite(
		page,
		'**/history/reachability?**',
		(json: { positions: { loss: { points: { flags: string[] }[] } }[] }) => {
			for (const point of json.positions[0]?.loss.points.slice(20, 40) ?? [])
				point.flags = ['maintenance'];
		}
	);
	await page.goto(`/devices/${fixtures().devices['core1']}?range=6h`);
	await settled(page);
	await expect(page.locator('[data-track="ping"] rect.maintenance')).toHaveCount(1);
	await expect(page.getByRole('img', { name: /^Ping from east\. .*Maintenance / })).toBeVisible();
});

test('E.58 #16, WEB-T09: a port says one word, how much it matters, and since when', async ({
	page
}) => {
	const id = fixtures().interfaces['core1/Gi0/0/3'];
	const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();
	const cases = [
		['Down', 'error', 't-error', '✖'],
		['Down', 'warning', 't-warning', '◆'],
		['Down', 'attention', 't-attention', '▲'],
		['Admin down', 'neutral', 't-neutral', '○'],
		['Down', 'none', null, null]
	] as const;
	let now: (typeof cases)[number] = cases[0];
	type Row = { current: { current: { link: object; state: object } } };
	await rewrite(page, `**/api/v1/interfaces/${id}`, (json: Row) => {
		const [word, level] = now;
		const times = { since: ago(50), last_traffic_at: ago(51), reason: null };
		json.current.current.link = { word, level, ...times };
		json.current.current.state = { text: 'up/down', value: 'up/down', reason: null, stale: false };
	});
	for (const at of cases) {
		now = at;
		await page.goto(`/interfaces/${id}`);
		await settled(page);
		const [word, level, family, sign] = at;
		const state = page.getByTestId('port-state');
		await expect(state).toHaveAttribute('data-level', level);
		await expect(state.locator('.word')).toHaveText(
			sign ? new RegExp(`^${sign}\\s+${word}$`) : word
		);
		await expect(state.locator('.t-badge')).toHaveCount(family ? 1 : 0);
		if (family) await expect(state.locator('.t-badge')).toHaveClass(new RegExp(family));
		await expect(state).toContainText(
			/since (.* )?\d\d:\d\d, 50 min; last traffic (.* )?\d\d:\d\d/
		);
		await expect(state).toContainText('up/down'); // the pair stands beside the word
	}
});

test('E.58 #15: drops stand beside the errors, and without them the graph says so', async ({
	page
}) => {
	const address = `/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?range=6h`;
	await page.goto(address);
	await settled(page);
	const words = page.getByTestId('errors-words');
	await expect(words).toContainText('vakr counts errors here, not dropped packets.');
	type Errors = { series: { metric: string; label: string; unit?: string }[] };
	await rewrite(page, '**/history/errors?**', (json: Errors) => {
		const drops = json.series.map((s) => ({
			...s,
			metric: s.metric.replace('errors', 'discards'),
			label: s.label.replace('errors', 'drops'),
			unit: 'drop/s'
		}));
		json.series = [...json.series.filter((s) => s.metric.endsWith('_errors')), ...drops].slice(
			0,
			4
		);
	});
	await page.goto(address);
	await settled(page);
	const legend = page.locator('[data-graph="errors"] .u-legend');
	await expect(legend).toContainText('Input drops (east)');
	await expect(legend).toContainText('drop/s');
	await expect(words).not.toContainText('not dropped packets');
	const numbers = await openPart(page, 'Numbers of these graphs');
	await expect(numbers.locator('[data-numbers="errors"]')).toHaveCount(4);
});
