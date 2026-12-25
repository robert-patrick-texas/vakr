/**
 * The High-priority page's compact recent graphs: a graph for each row on screen, read a group
 * of rows at a time, a gap drawn as a gap, a failed load named, and no accessibility finding
 * (DASH-001, UI-008, Appendix E.52, UI-010, UI-011, WEB-T08).
 *
 * The seed marks one interface High priority, `core1/Gi0/0/3`, with 6 hours of samples: its
 * 24-hour graph has no data for its first 18 hours. The test of the groups puts 30 rows on
 * the page instead.
 *
 * @packageDocumentation
 */
import AxeBuilder from '@axe-core/playwright';
import type { Locator, Page } from '@playwright/test';
import { expect, settled, signIn, test } from './support.ts';

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
const GRAPHS = '/api/v1/interfaces/history/traffic';

interface Graph {
	subject_id: string;
	window: { start: string; end: string };
	series: { metric: string; points: { t: string; value: number | null }[] }[];
}

/**
 * Open the page and wait for the High-priority row's graph.
 *
 * @param page - The page.
 * @returns The row, and the graph its group's answer holds.
 */
async function openRow(page: Page): Promise<{ row: Locator; graph: Graph }> {
	const answer = page.waitForResponse((r) => new URL(r.url()).pathname === GRAPHS);
	await page.goto('/high-priority');
	const body = (await (await answer).json()) as { graphs: Graph[] };
	const graph = body.graphs[0];
	if (!graph) throw new Error('no graph in the answer');
	const row = page.locator('table tbody tr', { hasText: 'Gi0/0/3' });
	await expect(row.locator('canvas')).toBeVisible();
	await settled(page);
	return { row, graph };
}

/**
 * Count the pixels of a canvas near the inbound line's colour, before and after a point.
 *
 * @param canvas - The chart's canvas.
 * @param cut - Where the split is, as a part of the width.
 * @returns How many such pixels lie left and right of the split.
 */
async function inboundPixels(canvas: Locator, cut: number) {
	return canvas.evaluate((c, at) => {
		const chart = c as HTMLCanvasElement;
		const { width, height } = chart;
		const data = chart.getContext('2d')?.getImageData(0, 0, width, height).data ?? [];
		const hex = getComputedStyle(document.documentElement).getPropertyValue('--series-in').trim();
		const [r, g, b] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
		const counts = { left: 0, right: 0 };
		for (let k = 0; k < data.length; k += 4) {
			const near =
				Math.abs((data[k] ?? 0) - (r ?? 0)) +
					Math.abs((data[k + 1] ?? 0) - (g ?? 0)) +
					Math.abs((data[k + 2] ?? 0) - (b ?? 0)) <
				60;
			if (near) counts[(k / 4) % width < width * at ? 'left' : 'right'] += 1;
		}
		return counts;
	}, cut);
}

test.beforeEach(async ({ page }) => {
	await signIn(page);
});

test('DASH-001, UI-010: a row on screen gets its graph, and a gap is a gap, never 0', async ({
	page
}) => {
	await page.emulateMedia({ colorScheme: 'light' });
	const { row, graph } = await openRow(page);
	const inbound = graph.series.find((s) => s.metric === 'in_bps');
	const first = inbound?.points.findIndex((p) => p.value !== null) ?? -1;
	const missing = graph.series.flatMap((s) => s.points).filter((p) => p.value === null).length;
	expect(first).toBeGreaterThan(0);
	const chart = row.getByRole('img');
	await expect(chart).toHaveAccessibleName(
		new RegExp(
			'^Traffic of core1 Gi0/0/3 over 24 h: last Inbound \\(east\\) [\\d.]+ .?bit/s( at [^,]+)?, ' +
				'Outbound \\(east\\) [\\d.]+ .?bit/s at \\d{4}-\\d\\d-\\d\\d \\d\\d:\\d\\d \\S+; ' +
				`${missing} of \\d+ points have no data; ` +
				'shaded: [-\\d: ]+ to [-\\d: ]+ no data: nothing was stored for this stretch$'
		)
	);
	// The first 18 hours have no line at all: not a line along 0.
	const { start, end } = graph.window;
	const t = Date.parse(inbound?.points[first]?.t ?? '');
	const cut = (t - Date.parse(start)) / (Date.parse(end) - Date.parse(start));
	const pixels = await inboundPixels(row.locator('canvas'), cut - 0.03);
	expect(pixels.left).toBe(0);
	expect(pixels.right).toBeGreaterThan(0);
	// Its state and utilization are beside it.
	const headers = (await page.locator('table thead th').allInnerTexts()).map((h) =>
		h.trim().replace(/\s+/g, ' ')
	);
	const at = headers.indexOf('Last 24 h');
	expect(headers[at - 1]).toBe('Use in / out');
	expect(headers.indexOf('State')).toBeGreaterThan(-1);
	expect(headers.indexOf('State')).toBeLessThan(at);
});

test('DASH-001, E.52: rows ask for their graphs in groups of 12, only once on screen', async ({
	page
}) => {
	const listed = (await (await page.request.get('/api/v1/interfaces?limit=30')).json()) as {
		rows: { ref: { interface_id: string } }[];
	};
	const ids = listed.rows.map((r) => r.ref.interface_id);
	expect(ids).toHaveLength(30);
	await page.route(/\/api\/v1\/high-priority\?/, async (route) => {
		const answer = await route.fetch();
		const body = (await answer.json()) as { rows: unknown[]; page: Record<string, unknown> };
		body.rows = listed.rows;
		body.page = { ...body.page, total: ids.length };
		await route.fulfill({ response: answer, json: body });
	});
	const asked: string[][] = [];
	page.on('request', (r) => {
		const url = new URL(r.url());
		if (url.pathname !== GRAPHS) return;
		expect(url.searchParams.get('range')).toBe('24h');
		expect(url.searchParams.get('max_points')).toBe('120');
		asked.push(url.searchParams.getAll('interface'));
	});
	await page.setViewportSize({ width: 1400, height: 600 });
	await page.goto('/high-priority');
	const rows = page.locator('table tbody tr');
	await expect(rows).toHaveCount(30);
	await expect(rows.first().locator('[data-recent="ready"]')).toBeVisible();
	await settled(page);
	// The first group, perhaps the second too (200 px ahead of the screen); never the last.
	const groups = [ids.slice(0, 12), ids.slice(12, 24), ids.slice(24)];
	expect(asked).toContainEqual(groups[0]);
	expect(groups.slice(0, 2)).toEqual(expect.arrayContaining(asked));
	await expect(rows.last().locator('[data-state="deferred"]')).toHaveText('Loads when shown');

	await rows.last().scrollIntoViewIfNeeded();
	await expect(rows.last().locator('[data-recent="ready"]')).toBeVisible();
	await settled(page);
	expect(asked).toHaveLength(3);
	expect(asked).toEqual(expect.arrayContaining(groups));
});

test('DASH-001, UI-014: a failed load is named, not an empty graph', async ({ page }) => {
	await page.clock.install();
	await page.route(`**${GRAPHS}?**`, (route) =>
		route.fulfill({
			status: 503,
			json: { code: 'unavailable', message: 'vakr-api is starting', request_id: 'r1', fields: [] }
		})
	);
	await page.goto('/high-priority');
	const row = page.locator('table tbody tr', { hasText: 'Gi0/0/3' });
	const failed = row.locator('[data-state="failed"]');
	// The read and its two retries (1 s, then 2 s) run on the fake clock, so the test never waits.
	await expect
		.poll(async () => {
			await page.clock.fastForward('00:02');
			return failed.count();
		})
		.toBe(1);
	await expect(failed).toHaveText('Load failed: Backend unavailable');
	await expect(row.locator('canvas')).toHaveCount(0);
});

for (const scheme of ['light', 'dark'] as const) {
	test(`DASH-001, WEB-T08, UI-011: axe finds nothing on the page with its graph (${scheme}, 320 px and wide)`, async ({
		page
	}) => {
		await page.emulateMedia({ colorScheme: scheme, reducedMotion: 'reduce' });
		for (const width of [320, 1400]) {
			await page.setViewportSize({ width, height: 900 });
			await openRow(page);
			const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
			const found = result.violations.map((v) => `${v.id}: ${v.nodes[0]?.target.join(' ')}`);
			expect(found, `${width} px`).toEqual([]);
			const wider = await page.evaluate(
				() => document.documentElement.scrollWidth - document.documentElement.clientWidth
			);
			expect(wider, `${width} px`).toBe(0);
		}
	});
}
