/**
 * Helpers of the laptop test: what scrolls sideways, where an element stands, and the answers of
 * a fleet in which every collector is well, or in which two collectors have data (UI-011, E.58 #1).
 *
 * @packageDocumentation
 */
import { expect, type Locator, type Page } from '@playwright/test';
import { rewrite } from './support.ts';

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
	/** Its words, and those of every other element that `find` finds, are not cut off. */
	whole?: boolean;
}

/**
 * Name what scrolls sideways: the page itself, and each box in it.
 *
 * @param page - The open page.
 * @param allowed - CSS selectors of boxes that may still scroll, each with its reason in the test.
 * @returns One line for each, such as `WAN circuits: 136 px`; empty when all fits.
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
			if (by <= 1 || !(scrolls || e.matches('.card'))) continue;
			const name = e.querySelector('caption')?.textContent.trim().slice(0, 40);
			over.push(`${name ?? `${e.tagName.toLowerCase()}.${e.classList[0] ?? ''}`}: ${by} px`);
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
	if (!band.whole) return;
	const cut = await band
		.find(page)
		.evaluateAll((all) => all.filter((e) => e.scrollWidth - e.clientWidth > 1).length);
	expect(cut, `${band.what}: how many are cut off`).toBe(0);
}

/**
 * Answer as a fleet whose collectors are all well does, so no page shows a collector notice.
 * The seed's collector `west` is silent, so without this each page shows one.
 *
 * @param page - The page, before it opens.
 */
export async function allCollectorsWell(page: Page): Promise<void> {
	type Answer = { health?: { collectors?: { state: object }[] } } | null;
	await rewrite(page, /^\/api\/v1\//, (json: Answer) => {
		for (const c of json?.health?.collectors ?? [])
			c.state = { text: 'healthy', value: 'healthy', reason: null, stale: false };
	});
}

/**
 * Answer as a fleet whose last poll of one direction is 80 seconds old does: the value of that direction has its
 * time beside it, and the key of a narrow graph takes a second line (E.58 #19).
 *
 * @param page - The page, before it opens.
 */
export async function oldReadings(page: Page): Promise<void> {
	type Answer = {
		generated_at: string;
		series: { metric: string; newest_at: string; interval_seconds: number }[];
	};
	await rewrite(page, /\/interfaces\/[^/]+\/history\/errors$/, (json: Answer) => {
		const before = (s: number) => new Date(Date.parse(json.generated_at) - s * 1000).toISOString();
		for (const s of json.series)
			Object.assign(s, {
				interval_seconds: 60,
				newest_at: before(s.metric.startsWith('in_') ? 80 : 5)
			});
	});
}

/** A series of an answer, as far as `twoCollectors` changes it. */
interface Told {
	label: string;
	position: string;
	metric: string;
	points: { t: string; value: number | null; low: number | null; high: number | null }[];
}

/** One collector's entry of a reachability answer, as far as `twoCollectors` changes it. */
interface Entry {
	collector_id: string;
	position: string;
	median: Told;
	loss: Told;
	jitter: Told;
	probes: { t: string; rtts_us: (number | null)[] }[];
}

const late = (t: string) => new Date(Date.parse(t) + 7000).toISOString();

/**
 * The series of `east`, slower by six tenths and seven seconds later.
 *
 * @param series - The series.
 * @returns The series of `west`.
 */
function slower(series: Told): Told {
	const by = (v: number | null) =>
		v === null || series.metric === 'loss_pct' ? v : Math.round(v * 1.6);
	return {
		...series,
		label: series.label.replace('east', 'west'),
		position: 'west',
		points: series.points.map((p) => ({
			...p,
			t: late(p.t),
			value: by(p.value),
			low: by(p.low),
			high: by(p.high)
		}))
	};
}

/**
 * Give the silent collector `west` the readings of `east`, slower and later, so that a device has
 * two collectors with data (MPOS-008).
 *
 * @param page - The page, before it opens.
 */
export async function twoCollectors(page: Page): Promise<void> {
	await rewrite(page, /\/history\/reachability$/, (json: { positions: Entry[] }) => {
		const [east, west] = json.positions;
		if (!east || !west) return;
		json.positions[1] = {
			...east,
			collector_id: west.collector_id,
			position: 'west',
			median: slower(east.median),
			loss: slower(east.loss),
			jitter: slower(east.jitter),
			probes: east.probes.map((p) => ({
				...p,
				t: late(p.t),
				rtts_us: p.rtts_us.map((rtt) => (rtt === null ? null : Math.round(rtt * 1.6)))
			}))
		};
	});
}

/** A name, tags and a comment as long as real ones are. */
const LONG = {
	operator: 'Example Organization of the Western Regions, Network Operations and Field Services',
	tags: [
		'billing',
		'core-routing',
		'distribution',
		'internet-edge',
		'managed-by-partner',
		'uplink'
	],
	comment: 'Rack 2, by the door. Call the site first, then the carrier, and write down the ticket.'
};

/**
 * Give a device a long organization, many tags and a long comment.
 *
 * @param page - The page, before it opens.
 */
export async function longFacts(page: Page): Promise<void> {
	type Answer = {
		row: { operator: string; tags: string[] };
		facts: [string, { text: string; value: string | null }][];
	};
	await rewrite(page, /\/devices\/[0-9a-f-]{36}$/, (json: Answer) => {
		json.row.operator = LONG.operator;
		json.row.tags = LONG.tags;
		const comment = json.facts.find(([name]) => name === 'Comment')?.[1];
		if (comment) Object.assign(comment, { text: LONG.comment, value: LONG.comment });
	});
}

/**
 * Take an interface's link away, and give it a long alias.
 *
 * @param page - The page, before it opens.
 */
export async function downWithLongAlias(page: Page): Promise<void> {
	const ago = (hours: number) => new Date(Date.now() - hours * 3_600_000).toISOString();
	const none = { text: '—', value: null, stale: false };
	type Answer = {
		interface: { if_alias: string; comment: string };
		current: { current: Record<string, object> };
	};
	await rewrite(page, /\/interfaces\/[0-9a-f-]{36}$/, (json: Answer) => {
		const alias = 'ACME internet, primary path to the western data center, order 0042, see runbook';
		json.interface.if_alias = `${alias}, shared with the lab`;
		json.interface.comment = LONG.comment;
		const now = json.current.current;
		now['link'] = {
			word: 'Down',
			level: 'warning',
			since: ago(30),
			last_traffic_at: ago(30),
			reason: null
		};
		now['state'] = { text: 'up/down', value: 'up/down', reason: null, stale: false };
		for (const key of [
			'in_rate',
			'out_rate',
			'in_util',
			'out_util',
			'in_pps',
			'out_pps',
			'errors',
			'discards'
		])
			now[key] = { ...none, reason: 'counters changed between 32-bit and 64-bit' }; // the longest
	});
}
