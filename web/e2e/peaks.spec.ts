/**
 * The peaks and the 95th percentile on the graphs of an interface (12.6, RATE-008, UI-010, WEB-T04,
 * WEB-T09; Appendix E.72).
 *
 * The seed has 24 hours of samples of `Gi0/0/1`. A step of its 24-hour graph holds two polls.
 *
 * @packageDocumentation
 */
import type { Locator, Page } from '@playwright/test';
import type { GraphView } from '#lib/api/types.ts';
import { makePage, section } from './pages-support.ts';
import { expect, fixtures, openPart, rewrite, settled, signIn, test } from './support.ts';

test.beforeEach(async ({ page }) => signIn(page));

const BOX = 'Show the 95th percentile';

/**
 * Open the page of the interface.
 *
 * @param page - The page.
 * @param query - The range, such as `range=24h`.
 * @returns The traffic and the use graph.
 */
async function open(page: Page, query: string): Promise<[Locator, Locator]> {
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?view=three&${query}`);
	await settled(page);
	return [page.locator('[data-graph="traffic"]'), page.locator('[data-graph="utilization"]')];
}

test('E.72: a key says average and peak where a step holds several polls, and not otherwise', async ({
	page
}) => {
	const [traffic, use] = await open(page, 'range=24h');
	const key = traffic.locator('.u-legend');
	// The narrow graph under it leaves the first words, and their colon, to a screen reader.
	const words = (graph: Locator) => graph.locator('.u-words-above > th').boundingBox();
	expect((await words(traffic))?.width).toBeGreaterThan(60);
	expect((await words(use))?.width).toBeLessThan(10);
	await expect(key).toContainText(/^Average \/ peak/);
	await expect(key).toContainText(
		/Inbound \(east\)[\d.]+ \/ [\d.]+Outbound \(east\)[\d.]+ \/ [\d.]+$/
	);
	const slider = page.getByRole('slider', { name: 'Read values point by point' });
	await slider.focus();
	await page.keyboard.press('PageDown');
	await expect(slider).toHaveAttribute(
		'aria-valuetext',
		/Traffic: Inbound \(east\) average [\d.]+, peak [\d.]+ Mbit\/s, Outbound/
	);
	const figure = page.locator('[data-figure="Largest use"]');
	await expect(figure).toContainText(/(in|out)bound, in the 2 min from /);
	await open(page, 'range=6h');
	await expect(key).toContainText('Inbound (east)');
	await expect(key).not.toContainText('peak');
	await expect(figure).not.toContainText(' min from ');
});

test('E.72, E.58 #15, #19: two values and an old time in a key move nothing under the graph', async ({
	page
}) => {
	await page.setViewportSize({ width: 1265, height: 640 });
	const clock = { seconds: 5 };
	await rewrite(page, /\/history\/(traffic|utilization|errors|packets)$/, (view: GraphView) => {
		const newest = Math.max(...view.series.map((s) => Date.parse(s.newest_at ?? '')));
		view.generated_at = new Date(newest + clock.seconds * 1000).toISOString();
	});
	const places: number[][] = [];
	for (const seconds of [5, 75]) {
		clock.seconds = seconds;
		const [traffic] = await open(page, 'range=24h');
		await expect(traffic.locator('.u-legend')).toContainText(seconds > 60 ? /at \d/ : /peak/);
		const box = async (graph: string) =>
			(await page.locator(`[data-graph="${graph}"]`).boundingBox()) ?? { y: 0, height: 0 };
		const [errors, packets] = [await box('errors'), await box('packets')];
		places.push([(await box('utilization')).y, errors.y + errors.height, packets.y]);
	}
	// A key's second line is not a whole number of pixels, and the drawing's height is one.
	places[1]?.forEach((y, i) => expect(Math.abs(y - (places[0]?.[i] ?? 0)), `${i}`).toBeLessThan(2));
});

test('E.72: one box shows the 95th percentile on both graphs, and the browser keeps it', async ({
	page
}) => {
	const [traffic, use] = await open(page, 'range=24h');
	const box = traffic.getByRole('checkbox', { name: BOX });
	await expect(box).not.toBeChecked(); // under 10 days it waits for a person
	await expect(traffic.getByTestId('percentile')).toHaveCount(0);
	const canvas = traffic.locator('canvas');
	const plain = await canvas.screenshot();
	await box.check();
	await expect(traffic.getByTestId('percentile')).toHaveText(
		/^in [\d.]+ Mbit\/s, out [\d.]+ Mbit\/s \(15-minute averages, \d+% measured\)$/
	);
	expect((await canvas.screenshot()).equals(plain)).toBe(false);
	await expect(use.getByRole('checkbox', { name: BOX })).toBeChecked();
	await expect(use.getByTestId('percentile')).toHaveText(/^in [\d.]+%, out [\d.]+% /);
	await expect(traffic.getByRole('checkbox', { name: /capacity/ })).not.toBeChecked();
	await page.reload();
	await settled(page);
	await expect(box).toBeChecked();
	const numbers = await openPart(page, 'Numbers of these graphs');
	const row = numbers.locator('[data-numbers="traffic"]', { hasText: 'Inbound (east)' });
	await expect(row).toContainText(/in the 2 min from \d{4}-\d\d-\d\d \d\d:\d\d/);
	await expect(row).toContainText(/[\d.]+ Mbit\/s \(\d+% measured\)/);
	await expect(numbers.getByTestId('percentile-note')).toContainText('5-minute averages');
});

test('E.72: from 10 days on the lines show unasked, and an answer without them says why', async ({
	page
}) => {
	const ago = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString();
	const [traffic] = await open(page, `start=${ago(12)}&end=${ago(0)}`);
	const box = traffic.getByRole('checkbox', { name: BOX });
	await expect(box).toBeChecked();
	await expect(traffic.getByTestId('percentile')).toHaveText(/ 7% measured\)$| 8% measured\)$/);
	await box.uncheck();
	await expect(traffic.getByTestId('percentile')).toHaveCount(0);
	await page.reload();
	await settled(page);
	await expect(box).not.toBeChecked();
	await box.check();
	await open(page, 'range=1h');
	await expect(traffic.getByTestId('percentile')).toHaveText(
		/^none: the 95th percentile needs 20 measured quarter-hours \(5 hours\), and this window has \d$/
	);
});

test('E.72, invariant 1: a step without a peak leaves a gap, and no average in its place', async ({
	page
}) => {
	await rewrite(page, /\/history\/traffic$/, (view: GraphView) => {
		for (const s of view.series) for (const p of s.points.slice(-30)) p.high = null;
	});
	const [traffic] = await open(page, 'range=24h');
	await expect(traffic.locator('.u-legend')).toContainText(/Inbound \(east\)[\d.]+ \/ —/);
});

test('E.72, WEB-T09: the key shows a sample of each line, and no more room than a square took', async ({
	page
}) => {
	const [traffic] = await open(page, 'range=24h');
	const sample = (name: string) =>
		traffic.locator('.u-series', { hasText: name }).last().locator('.u-marker');
	const dash = (name: string) =>
		sample(name).locator('.sample-line').getAttribute('stroke-dasharray');
	expect([await dash('Inbound (east)'), await dash('Outbound (east)')]).toEqual(['none', '7 4']);
	await expect(sample('Inbound (east)').locator('.sample-peak')).not.toHaveCSS('display', 'none');
	expect((await sample('Inbound (east)').boundingBox())?.width).toBeLessThanOrEqual(15);
	await open(page, 'range=6h');
	expect(await dash('Outbound (east)')).toBe('7 4');
	await expect(traffic.locator('.sample-peak')).toHaveCount(0);
});

test('E.72: peaks in nearly every step are a fill without lines, and room brings the lines back', async ({
	page
}) => {
	await rewrite(page, /\/history\/(traffic|utilization)$/, (view: GraphView) => {
		for (const s of view.series)
			s.points.forEach((p, i) => {
				if (p.high != null) p.high *= i % 2 ? 4 : 1;
			});
	});
	await page.setViewportSize({ width: 1265, height: 900 });
	const [traffic, use] = await open(page, 'range=24h');
	const crowded = (graph: Locator) => graph.locator('.uplot.u-crowded');
	await expect(crowded(use)).toHaveCount(1);
	await expect(use.locator('.sample-peak').first()).toHaveCSS('display', 'none');
	await expect(use.locator('.u-legend')).toContainText(/Inbound \(east\)[\d.]+ \/ [\d.]+/);
	await rewrite(page, /\/history\/(traffic|utilization)$/, (view: GraphView) => {
		for (const s of view.series)
			s.points.forEach((p, i) => {
				if (p.high != null && i % 2 && i % 8 !== 1) p.high /= 4;
			});
	});
	await open(page, 'range=24h');
	await expect(crowded(traffic)).toHaveCount(0);
	await expect(crowded(use)).toHaveCount(0);
	await page.setViewportSize({ width: 390, height: 900 }); // the same answer on a phone
	await expect(crowded(use)).toHaveCount(1);
	await page.setViewportSize({ width: 1265, height: 900 });
	await expect(crowded(use)).toHaveCount(0);
});

test('E.72: the low graphs of errors and drops have the top of their scale', async ({ page }) => {
	const texts: string[] = [];
	await page.exposeFunction('written', (text: string) => texts.push(text));
	await page.addInitScript(() => {
		const fill = CanvasRenderingContext2D.prototype.fillText;
		CanvasRenderingContext2D.prototype.fillText = function (text, ...at) {
			const graph = (this.canvas.closest('[data-graph]') as HTMLElement | null)?.dataset['graph'];
			(window as never as { written: (t: string) => void }).written(`${graph}: ${text}`);
			fill.call(this, text, ...at);
		};
	});
	await rewrite(page, /\/history\/errors$/, (view: GraphView) => {
		for (const s of view.series)
			s.points.forEach((p, i) => {
				if (p.value !== null) [p.value, p.high] = [0.005, i % 40 ? 0.02 : 0.318];
			});
	});
	await page.setViewportSize({ width: 1265, height: 900 });
	await open(page, 'range=24h');
	await expect
		.poll(() => texts.filter((t) => /^(errors|drops): 0(\.318)?$/.test(t)))
		.toEqual(expect.arrayContaining(['errors: 0', 'errors: 0.318', 'drops: 0', 'drops: 0.318']));
});

test('E.72, E.63 #22: on a page without a wide graph the key keeps its first words in sight', async ({
	page,
	campus
}) => {
	await page.setViewportSize({ width: 1351, height: 900 });
	const made = await makePage(page, campus.url, [
		section('site_graphs', 'Sites', { look: 'ping_wan', height: 'low' })
	]);
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	await settled(page);
	const words = page.locator('[data-graph="use"] .u-words > th').first();
	await words.scrollIntoViewIfNeeded();
	await expect(words).toHaveText('Avg / peak');
	expect((await words.boundingBox())?.width).toBeGreaterThan(50);
});
