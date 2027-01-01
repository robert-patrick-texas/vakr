/**
 * The interface page: gaps and markers, resolution and zone, filters kept on the way back
 * (WEB-T03, WEB-T04, WEB-T06; UI-002, UI-010, TIME-003, STATE-005, RATE-004).
 *
 * @packageDocumentation
 */
import { readFileSync } from 'node:fs';
import { circuitsOf } from './examples-support.ts';
import {
	OPERATOR,
	expect,
	fixtures,
	openAndRead,
	openPart,
	picture,
	settled,
	signIn,
	test
} from './support.ts';

const zoned = new Intl.DateTimeFormat('en-CA', {
	timeZone: 'America/Chicago',
	year: 'numeric',
	month: '2-digit',
	day: '2-digit',
	hour: '2-digit',
	minute: '2-digit',
	second: '2-digit',
	hourCycle: 'h23'
});

/**
 * Format a UTC time in America/Chicago as the page does.
 *
 * @param iso - UTC ISO time.
 * @returns `YYYY-MM-DD HH:MM:SS`.
 */
function chicago(iso: string): string {
	const p = Object.fromEntries(zoned.formatToParts(new Date(iso)).map((x) => [x.type, x.value]));
	return `${p['year']}-${p['month']}-${p['day']} ${p['hour']}:${p['minute']}:${p['second']}`;
}

test.beforeEach(async ({ page }) => {
	await signIn(page);
});

test('WEB-T04: missing and invalid-baseline intervals are gaps and markers, never zero', async ({
	page
}) => {
	const id = fixtures().interfaces['core1/Gi0/0/1'];
	const api = await openAndRead(
		page,
		`/interfaces/${id}?range=6h`,
		`/api/v1/interfaces/${id}/history/traffic?range=6h`
	);
	const inbound = api.series.find((s: { metric: string }) => s.metric === 'in_bps');
	const nulls = inbound.points.filter((p: { value: number | null }) => p.value === null).length;
	expect(nulls).toBeGreaterThan(0);
	await settled(page);
	const numbers = await openPart(page, 'Numbers of these graphs');
	const row = numbers.locator('[data-numbers="traffic"]', { hasText: 'Inbound (east)' });
	await expect(row.locator('td').last()).toHaveText(`${inbound.points.length} (${nulls})`);
	await numbers.getByText(/Quality markers/).click();
	for (const kind of ['gap', 'baseline', 'discontinuity']) {
		// Once for all the graphs that have it, and it names them (E.58 #10).
		const marker = numbers.locator('.markers li', { hasText: kind }).first();
		await expect(marker.locator('strong')).toBeVisible();
		await expect(marker).toContainText('Traffic, Use of capacity, Packets, Errors');
	}
	const gapAt = inbound.points.findIndex((p: { value: number | null }) => p.value === null);
	const slider = page.getByRole('slider');
	await slider.fill(String(gapAt));
	await expect(slider).toHaveAttribute('aria-valuetext', /Inbound \(east\) no data \(gap\)/);
});

test('WEB-T04, UI-013: a refresh draws the quality markers of the new answer', async ({ page }) => {
	await page.clock.install();
	const id = fixtures().interfaces['core1/Gi0/0/1'];
	const seen = await (
		await page.request.get(`/api/v1/interfaces/${id}/history/traffic?range=6h`)
	).json();
	// The same samples each time; only the third answer has the markers.
	const unmarked = seen.series.map((s: object) => ({ ...s, markers: [] }));
	let answers = 0;
	await page.route('**/history/traffic?**', (route) => {
		answers += 1;
		const series = answers < 3 ? unmarked : seen.series;
		return route.fulfill({ json: { ...seen, series, notes: [`answer ${answers}`] } });
	});
	await page.goto(`/interfaces/${id}?range=6h`);
	const traffic = page.locator('[data-graph="traffic"]');
	const notes = page.locator('details[data-part="Numbers of these graphs"]');
	await expect(notes).toContainText('answer 1');
	const pictures: string[] = [];
	for (const n of [2, 3]) {
		await page.clock.fastForward('01:01');
		await expect(notes).toContainText(`answer ${n}`);
		pictures.push(await picture(traffic));
	}
	expect(pictures[1]).not.toBe(pictures[0]);
});

test('WEB-T06: the range picks native or rollup data and the zone is the configured one', async ({
	page,
	campus
}) => {
	const id = fixtures().interfaces['core1/Gi0/0/2'];
	const api = await openAndRead(
		page,
		`/interfaces/${id}?range=6h`,
		`/api/v1/interfaces/${id}/history/traffic?range=6h`
	);
	await settled(page);
	const numbers = await openPart(page, 'Numbers of these graphs');
	await expect(numbers.getByTestId('zone')).toHaveText('Times in America/Chicago');
	await expect(numbers.getByTestId('resolution')).toContainText('native samples');
	const last = api.series[0].points
		.filter((p: { value: number | null }) => p.value !== null)
		.at(-1);
	const row = numbers.locator('[data-numbers="traffic"]', { hasText: api.series[0].label });
	await expect(row.locator('td').nth(2)).toHaveText(chicago(last.t));
	await page
		.getByRole('group', { name: 'Graph range' })
		.getByRole('button', { name: '90d' })
		.click();
	await expect(page).toHaveURL(/range=90d/);
	// This server has no rollup yet, so its samples have the whole range. The large site has some.
	const says = numbers.getByTestId('resolution');
	await expect(says).toHaveText('Resolution: native, 2 h buckets', { timeout: 20_000 });
	await signIn(page, undefined, campus.url);
	await page.goto(
		`${campus.url}/interfaces/${campus.fixtures.interfaces['core1/Gi0/0/1']}?range=90d`
	);
	await settled(page);
	await openPart(page, 'Numbers of these graphs');
	await expect(says).toHaveText('Resolution: 2 h rollup buckets, then native, 2 h buckets');
});

test('WEB-T03: a link from a filtered list keeps the filters on the way back', async ({ page }) => {
	await page.goto('/interfaces?carrier=ACME');
	await settled(page);
	await page.getByRole('link', { name: 'Gi0/0/1', exact: true }).first().click();
	await expect(page).toHaveURL(/\/interfaces\/[0-9a-f-]+\?.*from=/);
	await page.getByRole('link', { name: '← Back to the list' }).click();
	await expect(page).toHaveURL(/\/interfaces\?carrier=ACME$/);
});

test('ADR-035 #9: the ECharts chunk loads only with the state timeline', async ({ page }) => {
	const manifest = JSON.parse(readFileSync('build/vakr-web.json', 'utf8'));
	const chunk: string = manifest.lazy.echarts;
	const scripts: string[] = [];
	page.on('request', (r) => {
		if (r.resourceType() === 'script') scripts.push(new URL(r.url()).pathname);
	});
	await page.goto('/');
	await settled(page);
	await page.goto(`/devices/${fixtures().devices['core1']}`);
	await settled(page);
	expect(scripts).not.toContain(`/${chunk}`);
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?range=6h`);
	await expect(page.locator('.timeline canvas')).toBeVisible();
	expect(scripts).toContain(`/${chunk}`);
	await expect(page.getByText(/^State segments \(/)).toBeVisible();
});

test('12.5, SNMP-006, E.82: the state timeline says "down" for the time a circuit was down', async ({
	page,
	groups
}) => {
	const [, , lost = ''] = circuitsOf(groups);
	await signIn(page, OPERATOR, groups.url);
	await page.goto(`${groups.url}/interfaces/${lost}?range=6h`);
	await settled(page);
	await expect(page.locator('.timeline canvas')).toBeVisible();
	await page.getByText(/^State segments \(/).click();
	const states = page.getByRole('table', { name: /^State segments of/ }).locator('tbody tr');
	// Down for 50 minutes without a sample. Where every circuit lacks its samples, vakr does not know.
	await expect(states.filter({ hasText: 'down' })).toHaveText(/up\s*down\s*0$/);
	await expect(states.filter({ hasText: 'no data' })).toHaveCount(1);
	await expect(states.last()).toHaveText(/up\s*up\s*\d+$/);
});

test('WCAG 1.4.10: on a phone no time under the state timeline lies over another one', async ({
	page
}) => {
	await page.addInitScript(() => {
		const write = CanvasRenderingContext2D.prototype.fillText;
		CanvasRenderingContext2D.prototype.fillText = function (text, x, y) {
			if (/^\d\d-\d\d \d\d:\d\d$/.test(text)) {
				const [middle, half] = [this.getTransform().e + x, this.measureText(text).width / 2];
				const known = JSON.parse(this.canvas.dataset['times'] ?? '{}') as Record<string, number[]>;
				known[text] = [middle - half, middle + half];
				this.canvas.dataset['times'] = JSON.stringify(known);
			}
			write.call(this, text, x, y);
		};
	});
	await page.setViewportSize({ width: 420, height: 900 });
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?range=1h`);
	await settled(page);
	const canvas = page.locator('.timeline canvas').first();
	await expect(canvas).toHaveAttribute('data-times', /:/);
	const times = JSON.parse((await canvas.getAttribute('data-times')) ?? '{}') as Record<
		string,
		[number, number]
	>;
	const spans = Object.values(times).sort(([a], [b]) => a - b);
	expect(spans.length).toBeGreaterThan(1);
	for (const [n, [, end]] of spans.slice(0, -1).entries())
		expect(end).toBeLessThan(spans[n + 1]?.[0] ?? 0);
});
