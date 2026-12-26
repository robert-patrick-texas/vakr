/**
 * The key of the drawing "Smoke" and the values beside it (UI-011, 12.8; Appendix E.71 #2, #8): on a laptop, on
 * a phone and on paper, with a reading of now and with an old one, whose time gives the values a second line.
 *
 * How old a reading is must not depend on how long the test's server has run, so the tests set the clock
 * of the answer.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { twoCollectors } from './laptop-support.ts';
import { SHEET, readyForPaper, toPaper } from './paper-support.ts';
import { expect, fixtures, rewrite, settled, signIn, test } from './support.ts';

/** A reachability answer, as far as a test changes it. */
interface Answer {
	generated_at: string;
	positions: { position: string; loss: { newest_at: string | null } }[];
}

const HISTORY = /\/history\/reachability$/;
const KEY = '[data-testid="smoke-key"]';

/**
 * Say that each answer was made some seconds after its newest poll.
 *
 * @param page - The page, before it opens.
 * @param seconds - Up to 60 is a reading of now, because a device is polled each minute.
 */
async function answeredAfter(page: Page, seconds: number): Promise<void> {
	await rewrite(page, HISTORY, (json: Answer) => {
		const polls = json.positions.flatMap(({ loss }) => loss.newest_at ?? []);
		const newest = Math.max(...polls.map((t) => Date.parse(t)));
		json.generated_at = new Date(newest + seconds * 1000).toISOString();
	});
}

/** Where an element of the delay graph stands, in CSS pixels. */
interface Place {
	left: number;
	right: number;
	top: number;
	bottom: number;
}

/**
 * Where the elements of the delay graph that are in sight stand.
 *
 * @param page - The open page.
 * @param css - Finds them in the graph.
 * @returns Their places.
 */
async function placesOf(page: Page, css: string): Promise<Place[]> {
	return page.locator(`[data-graph="delay"] ${css}`).evaluateAll((all) =>
		all
			.map((e) => e.getBoundingClientRect())
			.filter((b) => b.width > 0)
			.map(({ left, right, top, bottom }) => ({ left, right, top, bottom }))
	);
}

const valuesOf = (page: Page) => placesOf(page, '.u-legend .u-series');

/**
 * Count the lines that the values take.
 *
 * @param page - The open page.
 * @returns The lines.
 */
const linesOf = async (page: Page) => new Set((await valuesOf(page)).map((v) => v.top)).size;

/**
 * Tell whether the key stands under the drawing, whole.
 *
 * @param page - The open page.
 * @returns False while it stands beside the heading.
 */
async function isUnder(page: Page): Promise<boolean> {
	const [key] = await placesOf(page, KEY);
	const [canvas] = await placesOf(page, 'canvas');
	const inside = (key?.right ?? 9999) <= (page.viewportSize()?.width ?? 0);
	return inside && (key?.top ?? 0) >= (canvas?.bottom ?? 9999);
}

test.beforeEach(async ({ page }) => signIn(page));

test('UI-011, E.71 #8: the key stands beside the heading on a laptop, and never on the values', async ({
	page
}) => {
	await answeredAfter(page, 5);
	await page.setViewportSize({ width: 1265, height: 640 });
	await page.goto(`/devices/${fixtures().devices['branch3']}?range=1h`);
	await settled(page);
	await expect(page.getByTestId('smoke-key')).toHaveText(
		/^\s*no loss\s*up to 20% lost\s*up to 60%\s*over 60%\s*no answer\s*the probes\s*$/
	);
	const [heading] = await placesOf(page, 'h3');
	const [names] = await placesOf(page, KEY);
	expect(Math.abs((names?.top ?? 0) - (heading?.top ?? 99))).toBeLessThan(6);
	expect(names?.left).toBeGreaterThan(heading?.right ?? 0);
	expect(await linesOf(page)).toBe(1);
	const height = (await page.locator('[data-graph="delay"]').boundingBox())?.height ?? 0;
	// A long name gives the values a second line: they keep off the key, and the drawing gives the line up.
	await rewrite(page, HISTORY, (json: Answer) => {
		if (json.positions[0]) json.positions[0].position = 'data-center-of-the-east';
	});
	await page.reload();
	await settled(page);
	await expect.poll(() => linesOf(page)).toBe(2);
	for (const value of await valuesOf(page))
		expect(value.left).toBeGreaterThan(names?.right ?? 9999);
	const now = (await page.locator('[data-graph="delay"]').boundingBox())?.height;
	expect(now, 'the second line is not added to the page').toBeLessThan(height + 5);
});

test('UI-011, E.71 #2, #8: the key stands under the graph on a phone, and names the smoke of a long window', async ({
	page
}) => {
	await page.setViewportSize({ width: 1265, height: 640 });
	await page.goto(`/devices/${fixtures().devices['branch3']}?range=7d`);
	await settled(page);
	await expect(page.getByTestId('smoke-key')).toContainText('range of medians');
	await expect(page.getByTestId('smoke-key')).not.toContainText('the probes');
	expect(await isUnder(page)).toBe(false);
	await page.setViewportSize({ width: 390, height: 800 });
	await expect.poll(() => isUnder(page)).toBe(true);
});

for (const [seconds, reading] of [
	[5, 'a reading of now'],
	[90, 'an old reading']
] as const)
	test(`UI-011, E.71 #8, #10: on paper ${reading} is whole, and nothing covers it`, async ({
		page
	}) => {
		await answeredAfter(page, seconds);
		await twoCollectors(page);
		await readyForPaper(page);
		await page.setViewportSize({ width: 1351, height: 640 });
		await page.goto(`/devices/${fixtures().devices['branch3']}?range=7d`);
		await settled(page);
		const legend = page.locator('[data-graph="delay"] .u-legend').first();
		const old = / at (\d\d-\d\d )?\d\d:\d\d\s*Loss \(east\):?\s*100 % at /;
		await (seconds > 60
			? expect(legend).toContainText(old)
			: expect(legend).not.toContainText(old));
		await toPaper(page);
		expect(await isUnder(page)).toBe(true);
		const [heading] = await placesOf(page, 'h3');
		const canvases = await placesOf(page, 'canvas');
		const names = await placesOf(page, 'b');
		const values = await valuesOf(page);
		expect([canvases.length, names.length, values.length]).toEqual([2, 2, 4]);
		for (const { right } of [...canvases, ...names, ...values])
			expect(right).toBeLessThanOrEqual(SHEET);
		// The first two are of the graph above, and the others of the one under it.
		values.forEach((value, i) => {
			const above = canvases[Math.floor(i / 2) - 1]?.bottom ?? heading?.top ?? 9999;
			expect(value.top).toBeGreaterThanOrEqual(above - 1);
			expect(value.bottom).toBeLessThanOrEqual((canvases[Math.floor(i / 2)]?.top ?? 0) + 1);
			if (i < 2) expect(value.left).toBeGreaterThan(heading?.right ?? 9999);
		});
		// The key has left the heading's line, so even old values with their time have the room for one.
		expect(values[1]?.top).toBe(values[0]?.top);
		names.forEach((name, i) => {
			expect(name.top).toBeGreaterThanOrEqual(canvases[i]?.top ?? 9999);
			expect(name.bottom).toBeLessThanOrEqual(canvases[i]?.bottom ?? 0);
		});
	});
