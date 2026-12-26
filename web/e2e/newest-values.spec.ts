/**
 * The end of a graph (UI-010, invariants 1 and 2; Appendix E.19, E.58 #19, E.59 #18): the newest
 * measured values in the key and in the words of the slider, with their time once they are old, and
 * the small graphs of a table, which have a title and no letters.
 *
 * The seed's samples are as old as the test run, so the test sets the clock of the answers: it says
 * that an answer was made some seconds after its newest sample.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { expect, fixtures, rewrite, settled, signIn, test } from './support.ts';

/** A series of an answer, as far as a test reads or changes it. */
interface Series {
	newest_at: string | null;
	points: { t: string; value: number | null; low: null; high: null; flags: string[] }[];
	markers: { kind: string; start: string; end: string; text: string }[];
}

/** A graph's answer. */
interface Answer {
	generated_at: string;
	window: { end: string };
	series: Series[];
}

/** How long after the newest sample the answers are made, in seconds; a test changes it. */
interface Clock {
	seconds: number;
}

const HISTORY = /\/history\/(traffic|utilization|errors|packets)$/;
const GRAPHS = ['traffic', 'utilization', 'errors', 'packets'];

/**
 * Set the clock of every graph answer of an interface; after 90 s the end is a gap (E.19).
 *
 * @param page - The page.
 * @param clock - The seconds since the newest sample.
 */
async function setClock(page: Page, clock: Clock): Promise<void> {
	await rewrite(page, HISTORY, (json: Answer) => {
		const newest = Math.max(...json.series.map((s) => Date.parse(s.newest_at ?? '')));
		const now = new Date(newest + clock.seconds * 1000).toISOString();
		json.generated_at = json.window.end = now;
		if (clock.seconds <= 90) return;
		const start = new Date(newest + 60_000).toISOString();
		for (const s of json.series) {
			s.points.push({ t: start, value: null, low: null, high: null, flags: [] });
			s.markers.push({ kind: 'gap', start, end: now, text: 'no samples' });
		}
	});
}

/**
 * Read the keys of an interface's graphs, and the words of the slider.
 *
 * @param page - The page.
 * @returns The texts.
 */
async function said(page: Page): Promise<string[]> {
	const keys = GRAPHS.map((name) => page.locator(`[data-graph="${name}"] .u-legend`).first());
	const texts = await Promise.all(keys.map((key) => key.innerText()));
	return [...texts, (await page.getByRole('slider').getAttribute('aria-valuetext')) ?? ''];
}

test.beforeEach(async ({ page }) => signIn(page));

for (const seconds of [5, 35, 59])
	test(`E.58 #19: ${seconds} s after a sample the key has the current values`, async ({ page }) => {
		await setClock(page, { seconds });
		await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/2']}?view=three&range=6h`);
		await settled(page);
		await expect(page.locator('[data-graph="traffic"] .u-legend')).toContainText(
			/Inbound \(east\)\s*[\d.]+ Mbit\/s/
		);
		const texts = await said(page);
		for (const text of texts.slice(0, -1)) expect(text).not.toMatch(/—|\d\d:\d\d/);
		expect(texts.at(-1)).toMatch(/^Newest values: .*Traffic: Inbound \(east\) [\d.]+ Mbit\/s, /);
		expect(texts.at(-1)).not.toMatch(/—|no data| at \d/);
	});

for (const [seconds, what] of [
	[75, 'a poll is late'],
	[600, 'the collector has stopped']
] as const)
	test(`E.58 #19, invariant 2: when ${what}, each value has its time`, async ({ page }) => {
		await page.setViewportSize({ width: 1265, height: 640 });
		await setClock(page, { seconds });
		await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/2']}?view=three&range=6h`);
		await settled(page);
		const key = page.locator('[data-graph="traffic"] .u-legend');
		// The values are from one sample, so the key says the time once, and no key gets a second line.
		const old =
			/^At\s*(\d\d-\d\d )?\d\d:\d\d\s*In\w+[ \w]* \(east\)\s*[\d.]+\s*Out\w+[ \w]* \(east\)\s*[\d.]+\s*$/;
		await expect(key).toHaveText(old);
		const texts = await said(page);
		for (const text of texts.slice(0, -1)) expect(text.trim()).toMatch(old);
		expect(texts.at(-1)).toMatch(/Inbound \(east\) [\d.]+ Mbit\/s at (\d\d-\d\d )?\d\d:\d\d, /);
		expect(texts.at(-1)).not.toMatch(/—|no data/);
		const heights = page.locator('.u-legend');
		for (const legend of await heights.all())
			expect((await legend.boundingBox())?.height).toBeLessThan(30);
		// A marked moment has its own time, in the bar.
		await page.getByRole('slider').press('PageDown');
		await expect(key).toContainText(/Inbound \(east\)\s*[\d.]+ Mbit\/s/);
		await expect(key).not.toContainText(/\d\d:\d\d/);
		await page.getByRole('button', { name: 'Now', exact: true }).click();
		await expect(key).toHaveText(old);
	});

test('E.58 #19, UI-013: a refresh takes the time of an old value away', async ({ page }) => {
	await page.clock.install();
	const clock = { seconds: 75 };
	await setClock(page, clock);
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?range=6h`);
	const key = page.locator('[data-graph="traffic"] .u-legend');
	await expect(key).toContainText(/^At\s*(\d\d-\d\d )?\d\d:\d\d/);
	clock.seconds = 5;
	await page.clock.fastForward('01:01');
	await expect(key).not.toContainText(/\d\d:\d\d/);
	await expect(key).toContainText(/Inbound \(east\)\s*[\d.]+ Mbit\/s/);
});

test('E.58 #19: a device that is down keeps its last delay, with its time', async ({ page }) => {
	await page.goto(`/devices/${fixtures().devices['branch3']}?range=1h`);
	await settled(page);
	const key = page.locator('[data-graph="delay"] .u-legend');
	// Just after midnight the last delay is of the day before, and says so.
	await expect(key).toContainText(
		/Median \(east\)\s*[\d.]+ ms, [\d.]+ to [\d.]+ at (\d\d-\d\d )?\d\d:\d\d/
	);
	await expect(key).toContainText(/Loss \(east\)\s*100 %/);
	await expect(page.getByRole('slider')).toHaveAttribute(
		'aria-valuetext',
		/^Newest values: Delay from east: median [\d.]+ ms at (\d\d-\d\d )?\d\d:\d\d, loss 100 %/
	);
});

test('E.58 #19: the graphs of the Health page have their newest values too', async ({ page }) => {
	await page.goto('/health');
	await settled(page);
	const graph = page.locator('[data-graph="spool"]');
	const newest = /Spool use \(east\)\s*1\.50 %/;
	await expect(graph.locator('.u-legend')).toContainText(newest);
	await graph.locator('.u-over').hover(); // and again once the pointer has left
	await page.mouse.move(2, 2);
	await expect(graph.locator('.u-legend')).toContainText(newest);
});

test('E.59 #18: the small graph of a row says in its title what is shaded', async ({ page }) => {
	await page.goto('/wan');
	const graph = page.locator('tr', { hasText: 'ACME-1001' }).locator('.canvas');
	await graph.scrollIntoViewIfNeeded();
	await expect(graph).toHaveAttribute(
		'title',
		/^Traffic of core1 Gi0\/0\/1 over 24 h: last .*; shaded: .*\d\d:\d\d to (\d\d-\d\d )?\d\d:\d\d /
	);
	await expect(graph).toHaveAttribute(
		'aria-label',
		(await graph.getAttribute('title')) ?? 'no title'
	);
});
