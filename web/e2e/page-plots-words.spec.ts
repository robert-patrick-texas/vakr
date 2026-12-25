/**
 * What a plot says is known: no device is called usual that was not read and compared, the counts are those
 * of the collector that is drawn, and a name goes to the device that moved (UI-014, UI-015, MPOS-008; invariants 1
 * and 2; Appendix E.63 #14 to #18, #28).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { makePage, section, sectionOf, type Body } from './pages-support.ts';
import type { Server } from './servers.ts';
import { expect, rewrite, test } from './support.ts';

const plot = (look: string, more: Body = {}) => section('devices', look, { look, ...more });
/** The counts of a section, as the server gives them. */
type Counts = Record<string, number>;
interface Position {
	collector_id: string;
	status: Record<string, unknown>;
	[key: string]: unknown;
}
interface Row {
	name: string;
	site: string;
	site_id: string;
	region: string;
	positions: Position[];
}
interface Selected {
	widgets: { selection: { latency: Counts | null; latency_each: { collector_id: string | null; counts: Counts }[] } | null }[];
} // prettier-ignore

/**
 * Open a page with some plots.
 *
 * @param page - The page.
 * @param campus - The server.
 * @param plots - The sections.
 */
async function open(page: Page, campus: Server, plots: Body[]): Promise<void> {
	const made = await makePage(page, campus.url, plots);
	await page.goto(`${campus.url}/dashboards/${made.id}`);
}

/**
 * Change what each collector sees of one device in the latency answers.
 *
 * @param page - The page.
 * @param name - The device.
 * @param change - What is different at each collector.
 */
const see = (page: Page, name: string, change: Record<string, unknown>) =>
	rewrite(page, /\/latency$/, (json: { rows: Row[] }) => {
		for (const row of json.rows)
			if (row.name === name) for (const p of row.positions) Object.assign(p, change);
	});

test('E.63 #16: "no device stands out" is never said beside devices that give no answer', async ({
	page,
	campus
}) => {
	await open(page, campus, [plot('delay_loss', { per_site: 'one' })]);
	const loss = sectionOf(page, 'delay_loss');
	await expect(loss.getByTestId('plot-words')).toContainText('Of all 57: 9 give no answer');
	await expect(loss).not.toContainText('No device stands out');
	await expect(loss).not.toContainText('None stands out');
});

test('E.63 #16, invariant 1: without a usual figure nothing is within its usual', async ({
	page,
	campus
}) => {
	await rewrite(page, /\/view$/, (json: Selected) => {
		const all = { devices: 10, stands_out: 0, no_answer: 0, loss: 0, far: 0, shaky: 0, no_reading: 0, usual_unknown: 10, as_usual: 0, quiet: 0 }; // prettier-ignore
		for (const w of json.widgets)
			if (w.selection) {
				w.selection.latency = all;
				w.selection.latency_each = [];
			}
	});
	await open(page, campus, [plot('delay_loss'), plot('usual')]);
	for (const look of ['delay_loss', 'usual']) {
		const words = sectionOf(page, look);
		await expect(words.locator('[data-plot]')).toHaveText('Nothing to draw.');
		await expect(words.getByTestId('plot-words')).toContainText('10 have no usual figure yet.');
		await expect(words).not.toContainText('within their usual');
	}
});

test('UI-015, invariant 2: with telemetry lost a plot says that nothing is known', async ({
	page,
	degraded
}) => {
	await open(page, degraded, [plot('delay_loss'), plot('usual'), plot('radar')]);
	for (const look of ['delay_loss', 'usual', 'radar']) {
		const one = sectionOf(page, look);
		await one.scrollIntoViewIfNeeded();
		await expect(one.getByTestId('unread')).toContainText('Telemetry cannot be read');
		await expect(one).not.toContainText(/stands out|far from its usual|have no reading|no answer/);
	}
});

test('MPOS-008, E.63 #14: the words count what the chosen collector sees', async ({
	page,
	campus
}) => {
	let west: Counts | undefined;
	await rewrite(page, /\/view$/, (json: Selected) => {
		const each = json.widgets[0]?.selection?.latency_each ?? [];
		west = each[2]?.counts;
		if (west) west['no_answer'] = 1;
	});
	await open(page, campus, [plot('radar')]);
	const words = sectionOf(page, 'radar').getByTestId('plot-words');
	await expect(words).toContainText(/\d+ give no answer/);
	expect(west).toBeDefined();
	await page.getByRole('button', { name: 'West' }).click();
	await expect(words).toContainText('1 gives no answer');
	await page.getByRole('button', { name: 'Both' }).click();
	await expect(words).not.toContainText('1 gives no answer');
});

test('E.63 #16, invariant 1: a device without a reading has no mark in "No loss"', async ({
	page,
	campus
}) => {
	const nothing = { delay_ms: null, loss_percent: null, jitter_ms: null, judged_delay_ms: null, judged_jitter_ms: null, stands_out: false, far: null, shaky: false }; // prettier-ignore
	const unknown = { color: 'amber', icon: '?', label: 'Unknown', bucket: 'attention', row: 3, severity: 2 }; // prettier-ignore
	await see(page, 'core1', { ...nothing, status: unknown });
	await open(page, campus, [plot('delay_loss')]);
	const loss = sectionOf(page, 'delay_loss');
	await loss.getByRole('button', { name: 'Draw them too' }).click();
	await expect(loss.getByRole('button', { name: 'Hide the normal ones' })).toBeVisible();
	await expect(loss.locator('[data-mark="dist1"]').first()).toBeAttached();
	await expect(loss.locator('[data-mark="core1"]')).toHaveCount(0);
});

/** Far slower than usual, at the edge of the scale. */
const FAR = { delay_ms: 770, judged_delay_ms: 770, usual_delay_ms: 20, loss_percent: 0, stands_out: true, shaky: false, far: { direction: 'slower', large: true, by_ms: 750, times: 38.5 } }; // prettier-ignore

test('E.63 #15: the device that moved has its name in the radar and on the map', async ({
	page,
	campus
}) => {
	await see(page, 'core1', FAR);
	await open(page, campus, [
		plot('radar', { height: 'low', width: 'half' }),
		plot('map', { per_site: 'all', height: 'low', width: 'half' })
	]);
	const radar = sectionOf(page, 'radar');
	await expect(radar.locator('text.name', { hasText: /^core1$/ })).toHaveCount(1);
	// Its name, the names of the regions and those of the sites stay inside the drawing.
	const map = sectionOf(page, 'map');
	await expect(map.locator('text.name', { hasText: /^Dallas DC1/ }).first()).toBeVisible();
	const cut = await page.locator('[data-plot] svg[role="group"]').evaluateAll((all) =>
		all.flatMap((svg) => {
			const box = svg.getBoundingClientRect();
			return [...svg.querySelectorAll('text.name, text.quiet, text[data-region]')]
				.filter((t) => {
					const b = t.getBoundingClientRect();
					return b.left < box.left - 1 || b.right > box.right + 1 || b.top < box.top - 1;
				})
				.map((t) => t.textContent);
		})
	);
	expect(cut).toEqual([]);
	// No region is covered by a mark or by a name.
	const covered = await radar.locator('svg[role="group"]').evaluate((svg) => {
		const boxes = (what: string) => [...svg.querySelectorAll(what)].map((e) => ({ t: e.textContent, b: e.getBoundingClientRect() })); // prettier-ignore
		const over = [...boxes('text.name'), ...boxes('[data-mark] .shape, [data-mark] path')];
		return boxes('text[data-region]')
			.filter(({ b: r }) =>
				over.some(
					({ b }) => b.left < r.right && b.right > r.left && b.top < r.bottom && b.bottom > r.top
				)
			)
			.map(({ t }) => t);
	});
	expect(covered).toEqual([]);
});

test('E.63 #18, #28: a wide spread has a bracket, a sign and words of its own in the rankings', async ({
	page,
	campus
}) => {
	const spread = { far_steps: 5, steps: 20, shaky: false, low_ms: 1.2, high_ms: 95 };
	await see(page, 'hou-rtr-01', { spread });
	await see(page, 'core1', { ...FAR, spread: null });
	await open(page, campus, [plot('bars'), plot('columns'), plot('dots')]);
	for (const look of ['bars', 'columns']) {
		const one = sectionOf(page, look);
		await one.scrollIntoViewIfNeeded();
		await expect(one.locator('[data-mark="core1"] rect.far').first()).toBeAttached();
		await expect(one.locator('[data-mark="core1"] [data-wide]')).toHaveCount(0);
		await expect(one).toContainText('Bracket, ↕: wide spread in the last 5 hours');
	}
	const bars = sectionOf(page, 'bars');
	await bars.scrollIntoViewIfNeeded();
	// It is not among the slowest twenty, so a line names it before its bar is there.
	await expect(bars.getByTestId('wide-below')).toContainText('hou-rtr-01');
	await bars.getByRole('button', { name: 'Show all' }).click();
	const wide = bars.locator('[data-mark="hou-rtr-01"]');
	await expect(wide.locator('[data-wide]')).toHaveCount(2); // one for each collector
	await expect(wide.locator('rect.far')).toHaveCount(0);
	await expect(wide).toHaveAttribute(
		'aria-label',
		/wide spread in 5 hours: 1\.2 ms to 95\.0 ms, 5 of 20 steps far from usual/
	);
	// The slow router of the seed has both signs: it moved in these hours, and is far now.
	await expect(bars.locator('text.number', { hasText: '▲ ↕' })).toHaveCount(1);
	await expect(bars.locator('text.number', { hasText: '↕' })).toHaveCount(2);
	await expect(bars.locator('text.number', { hasText: '▲' }).first()).toBeAttached();
});

test('UI-011, E.63 #5, #18: half the width cuts no number of an axis, and breaks no state', async ({
	page,
	campus
}) => {
	await see(page, 'hou-rtr-02', { ...FAR, delay_ms: 1450, judged_delay_ms: 1450, high_ms: 1450 });
	await page.setViewportSize({ width: 1351, height: 800 });
	await open(page, campus, [
		plot('columns', { width: 'half' }),
		plot('usual', { width: 'half' }),
		plot('strips', { width: 'half' })
	]);
	for (const [look, highest] of [
		['columns', '1500 ms'],
		['usual', '3000 ms']
	] as const) {
		const svg = sectionOf(page, look).locator('svg[role="group"]').first();
		const [inside, text] = await Promise.all([
			svg.boundingBox(),
			svg
				.locator('text', { hasText: new RegExp(`^${highest}$`) })
				.first()
				.boundingBox()
		]);
		expect(text?.x ?? -1, look).toBeGreaterThanOrEqual(inside?.x ?? 0);
	}
	const strips = sectionOf(page, 'strips');
	await strips.scrollIntoViewIfNeeded();
	const ok = strips.locator('.status', { hasText: 'OK' }).first();
	await expect(ok).toBeVisible();
	expect((await ok.boundingBox())?.height ?? 99).toBeLessThan(24); // one line of letters
	await expect(strips.locator('[role="img"]').first()).toBeVisible();
});
