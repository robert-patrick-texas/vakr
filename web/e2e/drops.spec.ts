/**
 * Dropped packets on the interface page and in the ranking of errors (E.57; 12.5, UI-002, UI-010).
 *
 * @packageDocumentation
 */
import { expect, fixtures, openAndRead, settled, signIn, test } from './support.ts';

test('E.57: the errors graph has drops as series of their own, with their own unit', async ({
	page
}) => {
	await signIn(page);
	const id = fixtures().interfaces['core1/Gi0/0/1'];
	const api = await openAndRead(
		page,
		`/interfaces/${id}?range=6h`,
		`/api/v1/interfaces/${id}/history/errors?range=6h`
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
	const rows = page.locator('[data-graph="errors"] table.summary tbody tr');
	await expect(rows.filter({ hasText: 'Input errors (east)' })).toContainText('err/s');
	await expect(rows.filter({ hasText: 'Output drops (east)' })).toContainText('drop/s');
	await expect(rows.filter({ hasText: 'Output drops (east)' })).not.toContainText('err/s');
});

for (const width of [1351, 1265]) {
	test(`UI-011: the drops fit at ${width} px`, async ({ page }) => {
		await signIn(page);
		await page.setViewportSize({ width, height: 640 });
		for (const path of [
			'/',
			'/rankings?window=1h',
			`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}`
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
