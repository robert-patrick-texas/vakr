/**
 * The small interface graphs of a device's page: numbers that follow the cursor, graphs that
 * line up along a row, one zone line, and a picture that the browser's menu can save
 * (UI-016, WEB-T11, TIME-T09).
 *
 * @packageDocumentation
 */
import type { Locator, Page } from '@playwright/test';
import { expect, fixtures, settled, signIn, test } from './support.ts';

interface Point {
	t: string;
	value: number | null;
}
interface Graph {
	series: { metric: string; points: Point[] }[];
}

const LONG =
	'Circuit to the second data center by way of the north building, carrier handoff in room 114, ' +
	'ask the network desk before any change and name the ticket in the description afterwards';

/**
 * Take a value that the test can't do without.
 *
 * @param value - The value, if there is one.
 * @param what - Its name, for the failure.
 * @returns The value.
 */
function must<T>(value: T | null | undefined, what: string): T {
	if (value === null || value === undefined) throw new Error(`no ${what}`);
	return value;
}

/**
 * Where an element is drawn.
 *
 * @param element - The element.
 * @returns Its box, in CSS pixels.
 */
async function boxOf(element: Locator) {
	return must(await element.boundingBox(), `box of ${String(element)}`);
}

/**
 * Open core1's graph cards, and read the traffic graph that one card got.
 *
 * @param page - The page.
 * @param name - The interface.
 * @returns The card and its graph.
 */
async function openCard(page: Page, name: string): Promise<{ card: Locator; graph: Graph }> {
	const id = fixtures().interfaces[`core1/${name}`];
	const answer = page.waitForResponse((r) =>
		new URL(r.url()).pathname.endsWith(`/interfaces/${id}/history/traffic`)
	);
	await page.goto(`/devices/${fixtures().devices['core1']}?view=graphs&range=6h`);
	const card = page.locator(`article.graph-card[data-interface="${name}"]`);
	await card.scrollIntoViewIfNeeded();
	const graph = (await (await answer).json()) as Graph;
	await expect(card.locator('canvas')).toBeVisible();
	// A card grows when its graph comes, and moves the ones below it. A test that measured
	// before that would point beside the graph.
	await settled(page);
	// The graphs above it came meanwhile too, and can have moved it out of the window.
	await card.scrollIntoViewIfNeeded();
	return { card, graph };
}

/**
 * The distances of one part of each card from the top of the page.
 *
 * @param cards - The cards.
 * @param part - A selector inside a card.
 * @returns One number for each card, in CSS pixels.
 */
async function tops(cards: Locator[], part: string): Promise<number[]> {
	const boxes = await Promise.all(cards.map((c) => boxOf(c.locator(part))));
	return boxes.map((b) => Math.round(b.y));
}

test.beforeEach(async ({ page }) => {
	await signIn(page);
});

test('UI-016: In, Out and Errors follow the pointer, and come back when it leaves', async ({
	page
}) => {
	const errorGraphs: string[] = [];
	page.on('request', (r) => {
		if (r.url().includes('/history/errors')) errorGraphs.push(r.url());
	});
	const { card } = await openCard(page, 'Gi0/0/1');
	const figures = card.getByTestId('figures');
	const moment = card.getByTestId('moment');
	await expect(moment).toHaveText('Read values point by point');
	const latest = await figures.innerText();
	expect(latest).toMatch(/In [\d.]+ .?b\/s/);
	// No card asks for its errors before a person points at it (E.31 decision 11).
	expect(errorGraphs).toEqual([]);

	const before = await card.boundingBox();
	const plot = card.locator('.u-over');
	const box = await boxOf(plot);
	const seen = new Set<string>();
	for (const part of [0.1, 0.3, 0.7, 0.9]) {
		await page.mouse.move(box.x + box.width * part, box.y + box.height / 2);
		await expect(moment).toHaveText(/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/);
		seen.add(`${await moment.innerText()} ${await figures.innerText()}`);
	}
	expect(seen.size).toBe(4);
	await expect(figures).toContainText(/Errors\/s (0|[\d.]+)\/(0|[\d.]+)/);
	// One card was pointed at, so one error graph was read, as bounded as the traffic graph.
	expect(errorGraphs).toHaveLength(1);
	expect(errorGraphs[0]).toContain('max_points=120');
	// The numbers change in place: nothing in the card moves.
	expect(await card.boundingBox()).toEqual(before);

	await page.mouse.move(0, 0);
	await expect(moment).toHaveText('Read values point by point');
	await expect(figures).toContainText(/Errors \d+\/\d+/);
});

test('UI-016, UI-010: the slider reads each point, errors too, and a gap is never 0', async ({
	page
}) => {
	const { card, graph } = await openCard(page, 'Gi0/0/1');
	const { points: inbound } = must(
		graph.series.find((s) => s.metric === 'in_bps'),
		'inbound series'
	);
	const slider = card.getByRole('slider', { name: 'Read values point by point' });
	const figures = card.getByTestId('figures');

	// The window's first bucket is cut short, and has no sample for one minute in five.
	const gap = inbound.findIndex((p, i) => i > 0 && p.value === null);
	expect(gap).toBeGreaterThan(0);
	await slider.fill(String(gap));
	await expect(figures).toContainText(/In —.*Out —/s);

	// The seed has inbound errors from 35 to 30 minutes before its end.
	const answer = await page.request.get(
		`/api/v1/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}/history/errors?range=6h&max_points=120`
	);
	const { series } = (await answer.json()) as Graph;
	const errors = must(
		series.find((s) => s.metric === 'in_errors'),
		'error series'
	);
	const bad = must(
		errors.points.find((p) => (p.value ?? 0) > 0),
		'point with errors'
	);
	const index = inbound.findIndex((p) => p.t === bad.t);
	expect(index).toBeGreaterThan(gap);
	await slider.fill(String(index));
	const rate = String(Number(must(bad.value, 'value').toPrecision(2)));
	await expect(figures).toContainText(`Errors/s ${rate}/0`);
	await expect(slider).toHaveAttribute('aria-valuetext', /Inbound .* Outbound/);

	await slider.blur();
	await expect(figures).toContainText(/Errors \d+\/\d+/);
	await expect(card.getByTestId('moment')).toHaveText('Read values point by point');
});

for (const width of [1400, 1000]) {
	test(`UI-016: graphs and sliders line up along a row, whatever the description, at ${width} px`, async ({
		page
	}) => {
		const texts = [LONG, '', 'short', 'x'.repeat(200)];
		await page.route(/\/devices\/[^/]+\/interfaces\?/, async (route) => {
			const answer = await route.fetch();
			const body = (await answer.json()) as { rows: { ref: { alias: string } }[] };
			body.rows.forEach((row, i) => (row.ref.alias = texts[i % texts.length] ?? ''));
			await route.fulfill({ response: answer, json: body });
		});
		await page.setViewportSize({ width, height: 1600 });
		await page.goto(`/devices/${fixtures().devices['core1']}?view=graphs`);
		const all = page.locator('article.graph-card');
		await expect(all).toHaveCount(12);
		await all.first().scrollIntoViewIfNeeded();
		const starts = await tops(await all.all(), 'h3');
		const row = (await all.all()).filter((_, i) => starts[i] === starts[0]);
		expect(row.length).toBeGreaterThan(1);
		for (const card of row) await expect(card.locator('canvas')).toBeVisible();
		for (const part of ['.now', '.alias', 'canvas', 'input[type="range"]'])
			expect(new Set(await tops(row, part)).size, part).toBe(1);
		// The numbers come first, then the description, at most two lines of it.
		const first = must(row[0], 'card');
		const now = await boxOf(first.locator('.now'));
		const alias = await boxOf(first.locator('.alias'));
		const canvas = await boxOf(first.locator('canvas'));
		expect(now.y).toBeLessThan(alias.y);
		expect(alias.y + alias.height).toBeLessThanOrEqual(canvas.y);
		const line = await first
			.locator('.alias')
			.evaluate((e) => Number.parseFloat(getComputedStyle(e).lineHeight));
		expect(Math.round(alias.height / line)).toBe(2);
		await expect(first.locator('.alias')).toHaveAttribute('title', LONG);
	});
}

test('TIME-T09: the zone is named once above the cards, and in none of them', async ({ page }) => {
	await page.goto(`/devices/${fixtures().devices['core1']}?view=graphs`);
	const cards = page.locator('article.graph-card');
	await expect(cards).toHaveCount(12);
	await cards.first().scrollIntoViewIfNeeded();
	await expect(cards.first().locator('canvas')).toBeVisible();
	const section = page.locator('section[aria-labelledby="ifaces-h"]');
	await expect(section.getByTestId('zone')).toHaveText('Times in America/Chicago');
	await expect(cards.getByTestId('zone')).toHaveCount(0);
	await expect(cards.filter({ hasText: 'Times in' })).toHaveCount(0);
	await settled(page);
});

test('UI-016, UI-011: one column fits a telephone', async ({ page }) => {
	await page.setViewportSize({ width: 375, height: 900 });
	const { card } = await openCard(page, 'Gi0/0/1');
	const figures = card.getByTestId('figures');
	expect((await boxOf(card)).width).toBeLessThanOrEqual(375);
	const { height } = await boxOf(figures);
	const plot = await boxOf(card.locator('.u-over'));
	await page.mouse.move(plot.x + plot.width / 2, plot.y + plot.height / 2);
	await expect(figures).toContainText('Errors/s');
	expect((await boxOf(figures)).height).toBe(height);
});

test('UI-016: "Copy image" finds the picture after a right-click, and the numbers go on', async ({
	page
}) => {
	const { card } = await openCard(page, 'Gi0/0/1');
	const plot = await boxOf(card.locator('.u-over'));
	const [x, y] = [plot.x + plot.width / 2, plot.y + plot.height / 2];
	// The browser looks for the picture a second time, at what is on top there.
	const onTop = () =>
		page.evaluate(([a, b]) => document.elementFromPoint(a, b)?.tagName, [x, y] as const);
	expect(await onTop()).toBe('DIV');
	await page.mouse.click(x, y, { button: 'right' });
	await expect.poll(onTop).toBe('CANVAS');
	await page.mouse.move(x + 10, y);
	await expect.poll(onTop).toBe('DIV');
	await page.mouse.move(x + 20, y);
	await expect(card.getByTestId('figures')).toContainText('Errors/s');
	// The picture has the card's own background, so its text is readable in any viewer.
	const corner = await card.locator('canvas').evaluate((c) => {
		const canvas = c as HTMLCanvasElement;
		return [...(canvas.getContext('2d')?.getImageData(1, 1, 1, 1).data ?? [])];
	});
	const behind = await card.evaluate((e) => getComputedStyle(e).backgroundColor);
	expect(`rgb(${corner.slice(0, 3).join(', ')})`).toBe(behind);
	expect(corner[3]).toBe(255);
});
