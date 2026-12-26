/**
 * The drawing "Smoke" of a device's delay (ICMP-009, MPOS-008, UI-010, UI-011, UI-018, WEB-T05, WEB-T09,
 * 12.6; Appendix E.71): the colour and the mark of each step of a loss on a real canvas, in two themes; two
 * collectors under each other with one cursor; the key; and a custom page that has it.
 *
 * The tests change the API's answer on its way to the page, so that a window has every case.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { allCollectorsWell, twoCollectors } from './laptop-support.ts';
import { makePage, section, sectionOf } from './pages-support.ts';
import { expect, fixtures, rewrite, settled, signIn, test } from './support.ts';

/** A collector's entry of a reachability answer, as far as a test changes it. */
interface Entry {
	median: { points: { t: string; value: number | null }[] };
	loss: { points: { t: string; value: number | null }[] };
	probes: { t: string; rtts_us: (number | null)[] }[];
}

/** Lost probes of 5 in each stretch of ten polls; null is a stretch that was not measured. */
const STRETCHES = [0, 1, 3, 4, 5, null] as const;

/**
 * Give an hour of polls a stretch of each step of a loss, one without an answer, and one that is missing.
 *
 * @param page - The page, before it opens.
 */
async function everyStep(page: Page): Promise<void> {
	await rewrite(page, /\/history\/reachability$/, (json: { positions: Entry[] }) => {
		for (const { median, loss, probes } of json.positions) {
			const lost = (i: number) => STRETCHES[Math.min(Math.floor(i / 10), 5)] ?? null;
			const times = new Map(loss.points.map((p, i) => [p.t, i]));
			loss.points.forEach((p, i) => {
				const n = lost(i);
				p.value = n === null ? null : n * 20;
				const m = median.points[i];
				if (m) m.value = n === null || n === 5 ? null : 1000;
			});
			for (const probe of probes) {
				const n = lost(times.get(probe.t) ?? 0) ?? 5;
				probe.rtts_us = [600, 1000, 1400, 800, 1200].map((v, k) => (k < 5 - n ? v : null));
			}
		}
	});
}

/** The colours of the theme that a stretch can have, by the name of the variable. */
const MARKS = [1, 2, 3, 4].map((n) => `--loss-scale-${n}`).concat('--edge-error');

/**
 * Read which marks the canvas has in the middle of each stretch of ten polls, and how high they stand.
 *
 * @param page - The open page.
 * @returns For each stretch, the rows of pixels that have the colour of a mark, by its variable.
 */
async function marksOf(page: Page): Promise<Record<string, number>[]> {
	return page.locator('[data-graph="delay"] .canvas').evaluate((host, names) => {
		const canvas = host.querySelector('canvas');
		const over = host.querySelector('.u-over')?.getBoundingClientRect();
		const ctx = canvas?.getContext('2d');
		if (!canvas || !over || !ctx) return [];
		const box = canvas.getBoundingClientRect();
		const style = getComputedStyle(document.documentElement);
		const hex = (r = 0, g = 0, b = 0) =>
			`#${[r, g, b].map((v) => v.toString(16).padStart(2, '0')).join('')}`;
		return Array.from({ length: 6 }, (_, k) => {
			// Three polls around the middle: one of them has its tick under the column that is read.
			const from = over.left - box.left + ((k * 10 + 4) / 60) * over.width;
			const wide = Math.round((3 / 60) * over.width);
			const { data } = ctx.getImageData(Math.round(from), 0, wide, canvas.height);
			const rows: Record<string, Set<number>> = {};
			for (let i = 0; i < data.length; i += 4) {
				const colour = hex(data[i], data[i + 1], data[i + 2]);
				const name = names.find((n) => style.getPropertyValue(n).trim() === colour);
				if (name) (rows[name] ??= new Set()).add(Math.floor(i / 4 / wide));
			}
			return Object.fromEntries(Object.entries(rows).map(([name, set]) => [name, set.size]));
		});
	}, MARKS);
}

test('WEB-T05, WEB-T09, invariant 1: each step has its colour and its mark, and what was not measured has none', async ({
	page
}) => {
	await signIn(page);
	await everyStep(page);
	await page.goto(`/devices/${fixtures().devices['core1']}?range=1h`);
	await settled(page);
	// A stroke is 3 px high. The ticks on the foot are 4, 7 and 10 px, and "no answer" has the whole foot.
	const every = [
		{ '--loss-scale-1': 3 },
		{ '--loss-scale-2': 3 + 4 },
		{ '--loss-scale-3': 3 + 7 },
		{ '--loss-scale-4': 3 + 10 },
		{ '--edge-error': 14 },
		{}
	];
	await expect.poll(() => marksOf(page)).toEqual(every);
	// The colours of another theme, on the same page (UI-018).
	await page.evaluate(() => window.theme.choose('darkcb'));
	await expect.poll(() => marksOf(page)).toEqual(every);
	const slider = page.getByRole('slider');
	await slider.press('Home');
	await expect(slider).toHaveAttribute('aria-valuetext', /median 1\.00 ms, loss 0 %, probes/);
	await slider.press('End');
	await expect(slider).toHaveAttribute('aria-valuetext', /Delay from east: not measured/);
});

test('MPOS-008, E.71: two collectors have a graph each, one under the other, with one cursor', async ({
	page
}) => {
	await signIn(page);
	await allCollectorsWell(page);
	await twoCollectors(page);
	await page.goto(`/devices/${fixtures().devices['core1']}?range=6h`);
	await settled(page);
	const plots = page.locator('[data-graph="delay"] .u-over');
	await expect(plots).toHaveCount(2);
	const boxes = await plots.evaluateAll((all) =>
		all.map((e) => {
			const { left, right, top, height } = e.getBoundingClientRect();
			return { left, right, top, height };
		})
	);
	const [east, west] = boxes;
	expect([west?.left, west?.right, west?.height]).toEqual([east?.left, east?.right, east?.height]);
	expect(west?.top).toBeGreaterThan((east?.top ?? 0) + (east?.height ?? 0));
	await expect(page.locator('[data-graph="delay"] b')).toHaveText(['east', 'west']);
	for (const name of ['east', 'west'])
		await expect(page.getByRole('img', { name: `Delay from ${name}: median in` })).toBeVisible();
	const keys = page.locator('[data-graph="delay"] .u-legend');
	const newest = await keys.allInnerTexts();
	await plots.first().hover({ position: { x: 300, y: 30 } });
	for (const [n, text] of newest.entries()) await expect(keys.nth(n)).not.toHaveText(text);
	const marks = await page
		.locator('[data-graph="delay"] .u-cursor-x')
		.evaluateAll((all) => all.map((e) => Math.round(e.getBoundingClientRect().left)));
	// The pointer stands anywhere in its poll, and the other graph marks the time of that poll: half of 3.6 px.
	expect(Math.abs((marks[0] ?? 0) - (marks[1] ?? 99))).toBeLessThanOrEqual(3);
});

/**
 * How far the strokes of the first ten polls stand above the foot of their plot, in CSS pixels.
 *
 * @param page - The open page.
 * @returns One number for each graph.
 */
async function strokesOf(page: Page): Promise<number[]> {
	return page.locator('[data-graph="delay"] .canvas').evaluateAll((hosts) =>
		hosts.map((host) => {
			const canvas = host.querySelector('canvas');
			const over = host.querySelector('.u-over')?.getBoundingClientRect();
			const ctx = canvas?.getContext('2d');
			if (!canvas || !over || !ctx) return 0;
			const box = canvas.getBoundingClientRect();
			const colour = getComputedStyle(document.documentElement).getPropertyValue('--loss-scale-1');
			const [r, g, b] = [1, 3, 5].map((at) => parseInt(colour.trim().slice(at, at + 2), 16));
			const x = Math.round(over.left - box.left + (4 / 60) * over.width);
			const { data } = ctx.getImageData(x, 0, 1, canvas.height);
			const rows = Array.from({ length: canvas.height }, (_, y) => y).filter(
				(y) => data[y * 4] === r && data[y * 4 + 1] === g && data[y * 4 + 2] === b
			);
			const middle = rows.reduce((sum, y) => sum + y + 0.5, 0) / rows.length;
			return over.bottom - box.top - middle;
		})
	);
}

test('MPOS-008, E.71 #6: two collectors have one scale, so the slower one stands higher', async ({
	page
}) => {
	await signIn(page);
	await everyStep(page);
	await twoCollectors(page); // west is slower by six tenths
	await page.goto(`/devices/${fixtures().devices['core1']}?range=1h`);
	await settled(page);
	// The zero stands 17 px above the foot.
	const ratio = async () => {
		const [east = 0, west = 0] = (await strokesOf(page)).map((px) => px - 17);
		return west / east;
	};
	await expect.poll(ratio).toBeGreaterThan(1.5);
	expect(await ratio()).toBeLessThan(1.7);
});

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

const KEY = '[data-testid="smoke-key"]';

test('UI-011, E.71 #8: the key stands beside the heading on a laptop, and never on the values', async ({
	page
}) => {
	await signIn(page);
	await page.setViewportSize({ width: 1265, height: 640 });
	const device = `/devices/${fixtures().devices['branch3']}`;
	await page.goto(`${device}?range=1h`);
	await settled(page);
	const key = page.getByTestId('smoke-key');
	await expect(key).toHaveText(
		/^\s*no loss\s*up to 20% lost\s*up to 60%\s*over 60%\s*no answer\s*the probes\s*$/
	);
	const [heading] = await placesOf(page, 'h3');
	const [names] = await placesOf(page, KEY);
	expect(Math.abs((names?.top ?? 0) - (heading?.top ?? 99))).toBeLessThan(6);
	expect(names?.left).toBeGreaterThan(heading?.right ?? 0);
	const height = (await page.locator('[data-graph="delay"]').boundingBox())?.height ?? 0;
	// A long name gives the values a second line: they keep off the key, and the drawing gives the line up.
	await rewrite(page, /\/history\/reachability$/, (json: { positions: { position: string }[] }) => {
		if (json.positions[0]) json.positions[0].position = 'data-center-of-the-east';
	});
	await page.reload();
	await settled(page);
	const values = () => placesOf(page, '.u-legend .u-series');
	await expect.poll(async () => new Set((await values()).map((v) => v.top)).size).toBe(2);
	for (const value of await values()) expect(value.left).toBeGreaterThan(names?.right ?? 9999);
	const now = (await page.locator('[data-graph="delay"]').boundingBox())?.height;
	expect(now, 'the second line is not added to the page').toBeLessThan(height + 5);
});

test('UI-011, E.71 #2, #8: the key stands under the graph on a phone and on paper, and names the smoke of a long window', async ({
	page
}) => {
	await signIn(page);
	await page.setViewportSize({ width: 1265, height: 640 });
	await page.goto(`/devices/${fixtures().devices['branch3']}?range=7d`);
	await settled(page);
	await expect(page.getByTestId('smoke-key')).toContainText('range of medians');
	await expect(page.getByTestId('smoke-key')).not.toContainText('the probes');
	const under = async () => {
		const [key] = await placesOf(page, KEY);
		const [canvas] = await placesOf(page, 'canvas');
		const [values] = await placesOf(page, '.u-legend');
		const inside = (key?.right ?? 9999) <= (page.viewportSize()?.width ?? 0);
		return inside && (key?.top ?? 0) >= (canvas?.bottom ?? 9999) && (values?.bottom ?? 0) > 0;
	};
	expect(await under()).toBe(false);
	await page.emulateMedia({ media: 'print' });
	await expect.poll(under).toBe(true);
	const [paper] = await placesOf(page, '.u-legend');
	expect((paper?.bottom ?? 99) - (paper?.top ?? 0), 'the values keep their one line').toBeLessThan(
		30
	);
	await page.emulateMedia({ media: 'screen' });
	await page.setViewportSize({ width: 390, height: 800 });
	await expect.poll(under).toBe(true);
});

test('E.63 #4, #6, E.71: a custom page that was saved with `range` draws the smoke, on the axis of its other graphs', async ({
	page,
	campus
}) => {
	const sections = [
		section('delay_graph', 'Delay', { look: 'range', height: 'low' }),
		section('interface_graphs', 'Traffic', { which: 'wan', height: 'low' })
	];
	const made = await makePage(page, campus.url, sections, { about: 'device' });
	await page.setViewportSize({ width: 1351, height: 900 });
	await page.goto(`${campus.url}/dashboards/${made.id}?device=${campus.fixtures.devices['core1']}`);
	await expect(sectionOf(page, 'Delay').locator('.u-over')).toHaveCount(2);
	await expect(sectionOf(page, 'Delay').getByTestId('smoke-key')).toBeVisible();
	await expect(sectionOf(page, 'Traffic').locator('.u-over').first()).toBeVisible();
	const places = () =>
		page.locator('.u-over').evaluateAll((all) => {
			const boxes = all.map((e) => e.getBoundingClientRect()).filter((b) => b.width > 0);
			return { many: boxes.length > 2, at: new Set(boxes.map((b) => `${b.left} ${b.right}`)).size };
		});
	await expect.poll(places).toEqual({ many: true, at: 1 });
	await page.goto(`${campus.url}/dashboards/${made.id}/edit`);
	await expect(page.locator('option', { hasText: /^Smoke$/ })).toHaveCount(1);
});
