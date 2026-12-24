/**
 * Dropped packets on the interface page and in the ranking of errors (E.57; 12.5, UI-002, UI-010).
 *
 * The seed's `core1/Gi0/0/2` drops 2,000 packets a second beside a few errors, and its samples
 * older than 12 hours are from the release that did not read drops. `core1/Gi0/0/3` has no
 * counter of drops.
 *
 * @packageDocumentation
 */
import type { Locator, Page } from '@playwright/test';
import { expect, fixtures, openAndRead, openPart, settled, signIn, test } from './support.ts';

/**
 * The colour that most of a band of a graph has, at a height where the seed draws no line.
 *
 * @param graph - The graph.
 * @param from - The band's left edge, as a part of the canvas's width.
 * @param to - Its right edge.
 * @returns Red, green, blue, and opacity.
 */
async function ground(graph: Locator, from: number, to: number): Promise<string> {
	return graph.locator('canvas').evaluate(
		(node, [left, right]) => {
			const canvas = node as HTMLCanvasElement;
			const x = Math.round(canvas.width * left);
			const wide = Math.round(canvas.width * right) - x;
			const y = Math.round(canvas.height * 0.33);
			const row = canvas.getContext('2d')?.getImageData(x, y, wide, 1).data ?? [];
			const seen = new Map<string, number>();
			for (let i = 0; i < row.length; i += 4) {
				const colour = Array.from(row.slice(i, i + 4)).join(' ');
				seen.set(colour, (seen.get(colour) ?? 0) + 1);
			}
			return [...seen].sort((a, b) => b[1] - a[1])[0]?.[0] ?? 'nothing drawn';
		},
		[from, to] as const
	);
}

/**
 * The page's own colour, which a graph has wherever nothing is shaded.
 *
 * @param page - The page.
 * @returns Red, green, blue, and opacity, as `ground` gives them.
 */
async function plain(page: Page): Promise<string> {
	const colour = await page.evaluate(() => getComputedStyle(document.body).backgroundColor);
	return [...(colour.match(/\d+/g) ?? []).slice(0, 3), '255'].join(' ');
}

test('E.57 #14: many drops never make a small error rate read as 0', async ({ page }) => {
	await signIn(page);
	const id = fixtures().interfaces['core1/Gi0/0/2'];
	const api = await openAndRead(
		page,
		`/interfaces/${id}?range=1h`,
		`/api/v1/interfaces/${id}/history/errors?range=1h`
	);
	expect(
		api.series.map((s: { metric: string; unit: string | null }) => [s.metric, s.unit])
	).toEqual([
		['in_errors', null],
		['out_errors', null],
		['in_discards', 'drop/s'],
		['out_discards', 'drop/s']
	]);
	await settled(page);
	const errors = page.locator('[data-graph="errors"]');
	const rows = (await openPart(page, 'Numbers of these graphs')).locator('[data-numbers="errors"]');
	await expect(rows.filter({ hasText: 'Input errors (east)' })).toContainText('0.050 err/s');
	await expect(rows.filter({ hasText: 'Output drops (east)' })).toContainText('2000 drop/s');
	// One graph under the other, at one place and width, so that a moment stands above itself.
	const plots = errors.locator('.u-over');
	await expect(plots).toHaveCount(2);
	const [top, under] = [await plots.nth(0).boundingBox(), await plots.nth(1).boundingBox()];
	expect([under?.x, under?.width]).toEqual([top?.x, top?.width]);
	expect(under?.y ?? 0).toBeGreaterThan(top?.y ?? 0);
	await expect(errors.locator('.u-legend').first()).not.toContainText('drops');
	await expect(errors.locator('.u-legend').last()).toContainText('Output drops (east)');
});

test('E.57 #14: the time before drops were read is no outage in either graph', async ({ page }) => {
	await signIn(page);
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/2']}?range=24h`);
	await settled(page);
	const errors = page.locator('[data-graph="errors"]');
	const drops = errors.locator('[data-graph="drops"]');
	for (const graph of [errors.locator('.canvas').first(), drops.locator('.canvas')]) {
		await graph.scrollIntoViewIfNeeded();
		await expect.poll(() => ground(graph, 0.1, 0.45)).toBe(await plain(page));
	}
	const numbers = await openPart(page, 'Numbers of these graphs');
	await numbers.getByText(/Quality markers/).click();
	await expect(
		numbers.getByText('no dropped-packet count was stored for this stretch').first()
	).toBeVisible();
});

test('E.57 #3: a port with no counter of drops says so, and has no empty graph', async ({
	page
}) => {
	await signIn(page);
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/3']}?range=1h`);
	await settled(page);
	const errors = page.locator('[data-graph="errors"]');
	await expect(errors.locator('[data-graph="drops"]')).toContainText(
		'Dropped packets: no count in this window: the device does not report dropped packets.'
	);
	await expect(errors.locator('.u-over')).toHaveCount(1);
	const canvas = errors.locator('.canvas').first();
	await canvas.scrollIntoViewIfNeeded();
	await expect.poll(() => ground(canvas, 0.1, 0.9)).toBe(await plain(page));
	await page.goto('/rankings?window=1h&rows=50');
	await settled(page);
	const row = page
		.locator('table:has(caption:text("Top errors")) tbody tr')
		.filter({ hasText: 'core1 Gi0/0/3' });
	await expect(row).toContainText('drops not supported');
});

for (const width of [1351, 1265]) {
	test(`UI-011: the drops fit at ${width} px`, async ({ page }) => {
		await signIn(page);
		await page.setViewportSize({ width, height: 640 });
		for (const path of [
			'/',
			'/rankings?window=1h',
			`/interfaces/${fixtures().interfaces['core1/Gi0/0/2']}`
		]) {
			await page.goto(path);
			await settled(page);
			const excess = await page.evaluate(
				() => document.documentElement.scrollWidth - document.documentElement.clientWidth
			);
			expect(excess, path).toBeLessThanOrEqual(0);
			// The frame of the errors ranking has no scroll of its own, so Samples stays in sight.
			const frame = page.locator('.table-wrap:has(caption:text("Top errors"))');
			if ((await frame.count()) === 1)
				expect(await frame.evaluate((e) => e.scrollWidth - e.clientWidth), path).toBe(0);
		}
	});
}
