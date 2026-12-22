/**
 * The Health page: the move from Collectors, its graphs and its two tables (OBS-001, OBS-004, E.45).
 *
 * The e2e harness runs no collector, so the performance answer is served here: two
 * reports of the east collector with a gap between them, one slow device, and one slow
 * request. The real API's answer is checked for its shape and its role.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { OPERATOR, expect, fixtures, settled, signIn, test } from './support.ts';

const AT = ['2026-10-21T11:00:00Z', '2026-10-21T11:30:00Z'];

/**
 * One graph view with one series a measure, and a gap between the two reports.
 *
 * @param kind - The graph.
 * @param metrics - Its measures.
 * @returns The graph view, as the API sends it.
 */
function graph(kind: string, metrics: string[]): object {
	const window = {
		start: '2026-10-21T10:45:00Z',
		end: '2026-10-21T11:45:00Z',
		preset: '1h',
		timezone: 'UTC',
		site_time_zone: null
	};
	return {
		kind,
		subject_id: '00000000-0000-0000-0000-000000000000',
		subject: 'vakr',
		window,
		source: 'native',
		unit: { base: '%', display: '%', divisor: 1 },
		series: metrics.map((metric) => ({
			metric,
			label: `${metric} (east)`,
			collector_id: fixtures().collectors['east'],
			position: 'east',
			points: [
				{ t: AT[0], value: 12.5, low: null, high: null, flags: [] },
				{ t: '2026-10-21T11:15:00Z', value: null, low: null, high: null, flags: [] },
				{ t: AT[1], value: 20, low: null, high: null, flags: [] }
			],
			resolutions: [
				{ source: 'native', start: window.start, end: window.end, bucket_seconds: null }
			],
			truncated: false,
			gaps: 1,
			markers: []
		})),
		references: [],
		truncated: false,
		available: true,
		reason: null,
		generated_at: '2026-10-21T11:45:00Z',
		notes: []
	};
}

/**
 * Serve the performance answer, and note each range the page asks for.
 *
 * @param page - The page.
 * @param ranges - Collects the `range` of each request.
 * @returns Nothing.
 */
async function answerPerf(page: Page, ranges: string[]): Promise<void> {
	await page.route('**/api/v1/health/performance?*', (route) => {
		ranges.push(new URL(route.request().url()).searchParams.get('range') ?? '');
		return route.fulfill({
			json: {
				window: { start: AT[0], end: AT[1], preset: '1h', timezone: 'UTC', site_time_zone: null },
				graphs: [
					graph('cpu', ['process_cpu_pct', 'host_cpu_pct']),
					graph('memory', ['process_rss_bytes', 'host_memory_used_bytes']),
					graph('lag', ['event_loop_lag_us']),
					graph('polls', ['polls_late', 'polls_missed']),
					graph('spool', ['spool_used_pct'])
				],
				devices: [
					{
						device_id: '0190a3c4-0000-7000-8000-0000000000d1',
						name: 'core-1.example.net',
						state: 'enabled',
						position: 'east',
						seconds: 4.25,
						at: AT[1]
					}
				],
				requests: [{ group: 'history', method: 'GET', status: '200', at: AT[1], seconds: 1.5 }]
			}
		});
	});
}

test('E.45 #44: /collectors opens the Health page, named Health in the navigation', async ({
	page
}) => {
	await signIn(page);
	await page.goto('/collectors');
	await expect(page).toHaveURL(/\/health$/);
	await expect(page.getByRole('heading', { level: 1 })).toHaveText('Health');
	const nav = page.getByRole('navigation', { name: 'Main' });
	await expect(nav.getByRole('link', { name: 'Health' })).toHaveAttribute('aria-current', 'page');
});

test('OBS-001, OBS-004, E.45: graphs over a range, the slowest devices and requests', async ({
	page
}) => {
	const ranges: string[] = [];
	await signIn(page);
	await answerPerf(page, ranges);
	await page.goto('/health');
	await settled(page);
	for (const kind of ['cpu', 'memory', 'lag', 'polls', 'spool'])
		await expect(page.locator(`figure[data-graph="${kind}"]`)).toBeVisible();
	const devices = page.getByTestId('slowest-devices').locator('tbody tr');
	await expect(devices).toHaveCount(1);
	await expect(devices).toContainText('core-1.example.net');
	await expect(devices).toContainText('4.25 s');
	const requests = page.getByTestId('slowest-requests').locator('tbody tr');
	await expect(requests).toHaveCount(1);
	await expect(requests).toContainText('history');
	await page.getByRole('group', { name: 'Range' }).getByRole('button', { name: '7 d' }).click();
	await expect.poll(() => ranges).toEqual(expect.arrayContaining(['1h', '7d']));
	await expect(
		page.getByRole('group', { name: 'Range' }).getByRole('button', { name: '7 d' })
	).toHaveAttribute('aria-pressed', 'true');
});

test('UI-018, WEB-T12: in a dark theme, the dots of a graph with few points are not white', async ({
	page
}) => {
	await page.emulateMedia({ colorScheme: 'dark' });
	await signIn(page);
	await answerPerf(page, []);
	await page.goto('/health');
	await settled(page);
	const drawing = page.locator('figure[data-graph="cpu"] canvas');
	const count = (light: boolean) =>
		drawing.evaluate((c, white) => {
			const canvas = c as HTMLCanvasElement;
			const all = canvas.getContext('2d')?.getImageData(0, 0, canvas.width, canvas.height).data;
			const at = [...(all ?? [])];
			const paper = at.slice(0, 3);
			const same = (i: number, want: number[]) => want.every((v, k) => at[i + k] === v);
			let n = 0;
			for (let i = 0; i < at.length; i += 4) if (same(i, white ? [255, 255, 255] : paper)) n += 1;
			return n;
		}, light);
	expect(await count(false)).toBeGreaterThan(1000); // the theme's own colour is behind the lines
	expect(await count(true)).toBe(0);
});

test('E.45 #45: an operator reads the measures; the API answers five graphs', async ({ page }) => {
	await signIn(page, OPERATOR);
	const answer = await page.request.get('/api/v1/health/performance?range=24h');
	expect(answer.status()).toBe(200);
	const body = (await answer.json()) as { graphs: { kind: string }[]; requests: unknown[] };
	expect(body.graphs.map((g) => g.kind)).toEqual(['cpu', 'memory', 'lag', 'polls', 'spool']);
	expect((await page.request.get('/api/v1/health/performance?range=30d')).status()).toBe(422);
});
