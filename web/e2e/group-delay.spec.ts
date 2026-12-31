/**
 * The section "Delay of a group" of a custom page: a line and a ping strip for each device, the parts of
 * a large selection, the names in the key, and Same scale (UI-004, UI-010, UI-011, ICMP-009, MPOS-008,
 * WEB-T08, WEB-T09; Appendix E.79).
 *
 * @packageDocumentation
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { makePage, section, sectionOf, watchGraphs, type Body } from './pages-support.ts';
import { realName, realNames } from './real-names.ts';
import { expect, rewrite, settled, test } from './support.ts';

/** What the tests change in the answer about several devices. */
interface Pings {
	devices: {
		device: string;
		positions: { position: string; median: { points: { value: number | null }[] } }[];
	}[];
}

/**
 * Choose devices by their names.
 *
 * @param texts - Names or patterns.
 * @returns The terms of a selection.
 */
const named = (...texts: string[]) => ({
	devices: texts.map((text) => ({ by: 'pattern', text, without: false }))
});

/**
 * Give each device a delay of its own: in the seed nearly all have the same.
 *
 * @param page - The page, before it asks.
 * @param factors - How many times slower a device is than the seed has it, by its name.
 */
async function spread(page: Page, factors: Record<string, number>): Promise<void> {
	await rewrite(page, /\/devices\/history\/reachability$/, (json: Pings) => {
		for (const { device, positions } of json.devices)
			for (const p of positions.flatMap((one) => one.median.points))
				if (p.value !== null) p.value *= factors[device] ?? 1;
	});
}

/**
 * The names in the key of a section, with the words after each.
 *
 * @param page - The page.
 * @param title - The section's title.
 * @returns The entries.
 */
const keyOf = (page: Page, title: string) =>
	sectionOf(page, title).locator('.u-legend .u-series:not(.u-quiet)');

/**
 * Count the pixels of a graph that have the pure colour of a line.
 *
 * @param page - The page.
 * @param place - The line's place in the key, from 0.
 * @returns How many there are.
 */
async function inkOf(page: Page, place: number): Promise<number> {
	const graph = page.locator('[data-graph="group-delay"] .canvas').first();
	return graph.evaluate((host, k) => {
		const canvas = host.querySelector('canvas');
		const ctx = canvas?.getContext('2d');
		const stroke = host.querySelectorAll('.sample-line')[k]?.getAttribute('stroke') ?? '';
		if (!canvas || !ctx) return -1;
		const wanted = [1, 3, 5].map((at) => parseInt(stroke.slice(at, at + 2), 16));
		const { data } = ctx.getImageData(0, 0, canvas.width, canvas.height);
		let found = 0;
		for (let i = 0; i < data.length; i += 4)
			if (wanted.every((v, c) => Math.abs(v - (data[i + c] ?? 0)) < 3)) found += 1;
		return found;
	}, place);
}

const GROUP = ['hou-rtr-01', 'hou-rtr-02', 'hou-core-01', 'hou-acc-29'];

test('MPOS-008, ICMP-009, invariant 2: a line and a strip for each device, on one time axis, from one collector', async ({
	page,
	campus
}) => {
	const made = await makePage(page, campus.url, [
		section('group_delay', 'Houston', named(...GROUP))
	]);
	const seen = watchGraphs(page);
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	const one = sectionOf(page, 'Houston');
	await expect(one.locator('canvas')).toBeVisible();
	const key = keyOf(page, 'Houston');
	await expect(key).toHaveCount(4);
	// hou-acc-29 has given no answer for 25 minutes: its last delay never stands as if it were now.
	await expect(key.filter({ hasText: 'hou-acc-29' })).toHaveText(/no answer since \d\d:\d\d$/);
	await expect(key.filter({ hasText: 'hou-rtr-01' })).toHaveText(/\d ms( at \d\d:\d\d)?$/);
	await expect(one.locator('[data-track="ping"]')).toHaveCount(4);
	const words = one.getByTestId('ping-words');
	await expect(words).toHaveText(/^\s*hou-acc-29: No answer since \d\d:\d\d\.\s*$/);
	await expect(words.getByRole('link')).toHaveAttribute('href', /\/devices\//);
	// The strips stand exactly under the plot.
	const edges = await one.locator('.u-over, [data-track="ping"] svg').evaluateAll((all) =>
		all.map((e) => {
			const { left, right } = e.getBoundingClientRect();
			return `${Math.round(left)} ${Math.round(right)}`;
		})
	);
	expect(edges).toHaveLength(5);
	expect(new Set(edges).size).toBe(1);
	// The slider says each device, and the pointer on a strip moves the mark of the graph.
	const slider = page.getByRole('slider', { name: 'Read values point by point' });
	await expect(slider).toHaveAttribute(
		'aria-valuetext',
		/Houston, delay: .*hou-acc-29 no answer since.*hou-rtr-01 [\d.]+ ms/
	);
	const strip = one.locator('[data-track="ping"] svg').first();
	await strip.hover({ position: { x: ((await strip.boundingBox())?.width ?? 0) * 0.8, y: 5 } });
	await expect(key.filter({ hasText: 'hou-acc-29' })).toHaveText(/no answer$/);
	await expect(key.filter({ hasText: 'hou-rtr-01' })).toHaveText(/\d ms$/);
	await page.mouse.move(0, 0);
	// Each collector is drawn apart, and the answer has both.
	const asked = seen.asked.length;
	expect(asked).toBe(1);
	const west = one.getByRole('button', { name: 'West' });
	await west.click();
	await expect(west).toHaveAttribute('aria-pressed', 'true');
	await expect(one.getByRole('button', { name: 'Both' })).toHaveCount(0);
	await expect(key).toHaveCount(4);
	expect(seen.asked).toHaveLength(asked);
});

test('UI-004, E.79: a large selection has parts of eight, and says how many are left out', async ({
	page,
	campus
}) => {
	const made = await makePage(page, campus.url, [
		section('group_delay', 'Access', named('hou-acc-*'))
	]);
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	const one = sectionOf(page, 'Access');
	await expect(keyOf(page, 'Access')).toHaveCount(8);
	await expect(one.getByTestId('left-out')).toHaveText('28 of 36 devices are not in this graph.');
	const pager = one.getByTestId('section-pager');
	await expect(pager).toContainText('1 to 8 of 36 devices');
	// Eight lines, and no two samples of the key are alike.
	const samples = await one
		.locator('.sample-line')
		.evaluateAll((all) => all.map((l) => `${l.getAttribute('stroke')} ${l.getAttribute('stroke-dasharray')}`)); // prettier-ignore
	expect(new Set(samples).size).toBe(8);
	await expect(keyOf(page, 'Access').first()).toContainText('hou-acc-01');
	await pager.getByRole('button', { name: 'Next' }).click();
	await expect(pager).toContainText('9 to 16 of 36 devices');
	await expect(keyOf(page, 'Access').first()).toContainText('hou-acc-09');
});

test('E.79: Same scale puts the groups side by side on one scale, and is off at first', async ({
	page,
	campus
}) => {
	await spread(page, { 'hou-rtr-01': 10, 'hou-core-01': 40 });
	const half = { width: 'half' };
	const groups: Body[] = [
		section('group_delay', 'East', { ...named('hou-rtr-01', 'hou-fw-01'), ...half }),
		section('group_delay', 'West', { ...named('hou-core-01', 'hou-core-02'), ...half })
	];
	const made = await makePage(page, campus.url, groups);
	await page.setViewportSize({ width: 1400, height: 900 });
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	await expect(page.locator('[data-graph="group-delay"] canvas')).toHaveCount(2);
	await settled(page);
	const boxes = await page.locator('[data-section]').evaluateAll((all) => all.map((e) => e.getBoundingClientRect().top)); // prettier-ignore
	expect(new Set(boxes).size).toBe(1);
	const drawn = () => page.locator('[data-graph="group-delay"] canvas').first().screenshot();
	const same = page.getByRole('button', { name: 'Same scale' });
	await expect(same).toHaveAttribute('aria-pressed', 'false');
	const before = await drawn();
	await same.click();
	await expect(same).toHaveAttribute('aria-pressed', 'true');
	await expect.poll(async () => (await drawn()).equals(before)).toBe(false);
	await same.click();
	await page.mouse.move(0, 0);
	await expect.poll(async () => (await drawn()).equals(before)).toBe(true);
	// One group has nothing to share a scale with.
	const alone = await makePage(page, campus.url, groups.slice(0, 1));
	await page.goto(`${campus.url}/dashboards/${alone.id}?range=1h`);
	await expect(page.locator('[data-graph="group-delay"] canvas')).toBeVisible();
	await expect(same).toHaveCount(0);
});

test('WEB-T09, UI-011, E.79: a name in the key shows its line, for the pointer and the keyboard', async ({
	page,
	campus
}) => {
	await spread(page, { 'hou-rtr-01': 10, 'hou-core-01': 20, 'hou-core-02': 30 });
	const made = await makePage(page, campus.url, [
		section('group_delay', 'Group', named('hou-rtr-01', 'hou-core-01', 'hou-core-02'))
	]);
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	const key = keyOf(page, 'Group');
	await expect(key).toHaveCount(3);
	await settled(page);
	await expect.poll(() => inkOf(page, 0)).toBeGreaterThan(0);
	const [first, second] = [await inkOf(page, 0), await inkOf(page, 1)];
	const plot = await page.locator('[data-graph="group-delay"] .u-over').boundingBox();
	await key.first().hover();
	await expect.poll(() => inkOf(page, 0)).toBeGreaterThan(first * 1.5);
	expect(await inkOf(page, 1)).toBeLessThan(second / 4);
	// No word of the key moves the graph under the pointer.
	expect(await page.locator('[data-graph="group-delay"] .u-over').boundingBox()).toEqual(plot);
	await page.mouse.move(0, 0);
	await expect.poll(() => inkOf(page, 0)).toBe(first);
	const button = page.getByRole('button', { name: 'hou-core-01', exact: true });
	await page.getByRole('slider', { name: 'Read values point by point' }).focus();
	for (let n = 0; n < 6 && !(await button.evaluate((e) => e === document.activeElement)); n += 1)
		await page.keyboard.press('Tab');
	await expect(button).toBeFocused();
	await expect.poll(() => inkOf(page, 0)).toBeGreaterThan(first * 1.5);
	const { violations } = await new AxeBuilder({ page }).include('[data-section]').analyze();
	expect(violations.map((v) => v.id)).toEqual([]);
});

test('E.60 #10, DASH-001: over more than 7 days each device is read alone, at most four at a time', async ({
	page,
	campus
}) => {
	const made = await makePage(page, campus.url, [
		section('group_delay', 'Long', named('hou-rtr-*', 'hou-core-*', 'hou-fw-01', 'hou-acc-29'))
	]);
	const seen = watchGraphs(page);
	await page.goto(`${campus.url}/dashboards/${made.id}?range=30d`);
	await expect(keyOf(page, 'Long')).toHaveCount(6);
	expect(seen.asked).toHaveLength(6);
	expect(seen.most).toBeLessThanOrEqual(4);
	await expect(sectionOf(page, 'Long').locator('[data-track="ping"]')).toHaveCount(6);
});

test('UI-014, invariant 2: telemetry that cannot be read is never a device without an answer', async ({
	page,
	campus
}) => {
	await rewrite(
		page,
		/\/devices\/history\/reachability$/,
		(json: { devices: { available: boolean; reason: string; positions: unknown[] }[] }) => {
			for (const one of json.devices)
				Object.assign(one, { available: false, reason: 'the database is locked', positions: [] });
		}
	);
	const made = await makePage(page, campus.url, [
		section('group_delay', 'Houston', named('hou-rtr-*'))
	]);
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	const one = sectionOf(page, 'Houston');
	await expect(one.locator('[data-state="partial"]')).toContainText('the database is locked');
	await expect(one).not.toContainText(/not measured|no answer/i);
});

test('UI-011, E.62 #14, E.79: names of real length are told apart in the key and beside the strips', async ({
	page,
	campus
}) => {
	const seeds = ['access2', 'access10', 'branch3', 'branch7', 'core1', 'dist1'];
	const devices = seeds.map((name) => ({ by: 'device', id: campus.fixtures.devices[name] }));
	const made = await makePage(page, campus.url, [
		section('group_delay', 'Wide', { devices }),
		section('group_delay', 'Narrow', { devices, width: 'half' })
	]);
	await realNames(page);
	await page.setViewportSize({ width: 1265, height: 1400 });
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	for (const title of ['Wide', 'Narrow']) {
		const key = keyOf(page, title);
		await expect(key).toHaveCount(seeds.length);
		await settled(page);
		const names = await key.locator('.u-label').allTextContents();
		expect(new Set(names).size, title).toBe(seeds.length);
		expect(names.join(' ')).not.toContain('example.com');
		// Nothing that stands after a name is cut either.
		const cut = await key.evaluateAll((all) => all.filter((e) => e.scrollWidth > e.clientWidth).length); // prettier-ignore
		expect(cut, title).toBe(0);
		const strips = await sectionOf(page, title).locator('.track .name').allTextContents();
		expect(new Set(strips).size, title).toBe(strips.length);
	}
	const whole = realName('access10');
	const entry = sectionOf(page, 'Wide').getByRole('button', { name: whole, exact: true });
	await expect(entry).toHaveCount(1);
	await expect(page.getByRole('slider', { name: 'Read values point by point' })).toHaveAttribute(
		'aria-valuetext',
		new RegExp(`Wide, delay: .*${whole} `)
	);
});
