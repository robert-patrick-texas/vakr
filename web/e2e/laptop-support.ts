/**
 * Helpers of the laptop test: what scrolls sideways, where an element stands, and the answers of
 * a fleet in which every collector is well, or in which two collectors have data (UI-011, E.58 #1).
 *
 * @packageDocumentation
 */
import { expect, type Locator, type Page } from '@playwright/test';

/** The windows of the owner's two laptops, in CSS pixels: the browser's own bars are off. */
export const LAPTOPS = [
	{ width: 1351, height: 640 },
	{ width: 1265, height: 640 }
] as const;

/** An element that must stand between two heights of the first window. */
export interface Band {
	/** What it is, for the failure. */
	what: string;
	find: (page: Page) => Locator;
	/** It starts here or lower. Left out: it may start anywhere above `to`. */
	from?: number;
	/** It starts here or higher. */
	startsBy?: number;
	/** It ends here or higher. */
	to?: number;
}

/**
 * Name what scrolls sideways: the page itself, and each box in it.
 *
 * @param page - The open page.
 * @param allowed - CSS selectors of boxes that may still scroll, each with its reason in the test.
 * @returns One line for each, such as `div.table-wrap: 136 px`; empty when all fits.
 */
export async function sideways(page: Page, allowed: readonly string[] = []): Promise<string[]> {
	return page.evaluate((skip) => {
		const over: string[] = [];
		const root = document.documentElement;
		if (root.scrollWidth > root.clientWidth)
			over.push(`the page: ${root.scrollWidth - root.clientWidth} px`);
		for (const e of document.querySelectorAll('main *')) {
			if (skip.some((selector) => e.closest(selector))) continue;
			const scrolls = ['auto', 'scroll'].includes(getComputedStyle(e).overflowX);
			const by = e.scrollWidth - e.clientWidth;
			// One pixel is the browser's rounding of a width, not something to scroll to.
			if (scrolls && by > 1)
				over.push(`${e.tagName.toLowerCase()}.${e.classList[0] ?? ''}: ${by} px`);
		}
		return over;
	}, allowed);
}

/**
 * Check that an element stands where the first window shows it.
 *
 * @param page - The open page, at its top.
 * @param band - The element and its heights.
 */
export async function expectBand(page: Page, band: Band): Promise<void> {
	const box = await band.find(page).first().boundingBox();
	expect(box, `${band.what} is on the page`).not.toBeNull();
	const [top, bottom] = [box?.y ?? 0, (box?.y ?? 0) + (box?.height ?? 0)].map(Math.round);
	if (band.from !== undefined) expect(top, `${band.what} starts`).toBeGreaterThanOrEqual(band.from);
	if (band.startsBy !== undefined)
		expect(top, `${band.what} starts`).toBeLessThanOrEqual(band.startsBy);
	if (band.to !== undefined) expect(bottom, `${band.what} ends`).toBeLessThanOrEqual(band.to);
}

/**
 * Answer as a fleet whose collectors are all well does, so no page shows a collector notice.
 * The seed's collector `west` is silent, so without this each page shows one.
 *
 * @param page - The page, before it opens.
 */
export async function allCollectorsWell(page: Page): Promise<void> {
	await page.route('**/api/v1/**', async (route) => {
		if (route.request().method() !== 'GET') return route.fallback();
		const answer = await route.fetch();
		if (!(answer.headers()['content-type'] ?? '').includes('json'))
			return route.fulfill({ response: answer });
		const json = (await answer.json()) as { health?: { collectors?: { state: object }[] } };
		for (const c of json?.health?.collectors ?? [])
			c.state = { text: 'healthy', value: 'healthy', reason: null, stale: false };
		return route.fulfill({ response: answer, json });
	});
}

/** A series of an answer, as far as `twoCollectors` changes it. */
interface Told {
	label: string;
	position: string;
	metric: string;
	points: { t: string; value: number | null; low: number | null; high: number | null }[];
}

/**
 * Give the silent collector `west` the readings of `east`, slower by six tenths and seven seconds
 * later, so that a device has two collectors with data (MPOS-008).
 *
 * @param page - The page, before it opens.
 */
export async function twoCollectors(page: Page): Promise<void> {
	const late = (t: string) => new Date(Date.parse(t) + 7000).toISOString();
	await page.route('**/history/reachability?**', async (route) => {
		const answer = await route.fetch();
		const json = await answer.json();
		const [east, west] = json.positions;
		const slower = (series: Told): Told => ({
			...series,
			label: series.label.replace('east', 'west'),
			position: 'west',
			points: series.points.map((p) => {
				const by = (v: number | null) =>
					v === null || series.metric === 'loss_pct' ? v : Math.round(v * 1.6);
				return { ...p, t: late(p.t), value: by(p.value), low: by(p.low), high: by(p.high) };
			})
		});
		json.positions[1] = {
			...east,
			collector_id: west.collector_id,
			position: 'west',
			median: slower(east.median),
			loss: slower(east.loss),
			jitter: slower(east.jitter),
			probes: east.probes.map((p: { t: string; rtts_us: (number | null)[] }) => ({
				...p,
				t: late(p.t),
				rtts_us: p.rtts_us.map((r) => (r === null ? null : Math.round(r * 1.6)))
			}))
		};
		return route.fulfill({ response: answer, json });
	});
}
