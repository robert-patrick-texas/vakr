/**
 * The order and the scale of ranked bars, ranked columns and dots on lines (Appendix E.63 #18).
 *
 * The highest delay comes first. A device that gives no answer to any collector has no delay to
 * rank: `split` takes it out, and the page names it in words. It never has a bar of 0.
 *
 * @packageDocumentation
 */
import type { DelayPosition, DelayRow } from '#lib/api/types.ts';
import { deviceHref, siteHref } from '#lib/links.ts';
import { msText, placed, views, WIDE } from './marks.ts';

/** One line of a ranking. */
export interface Rank {
	row: DelayRow;
	/** The site, where one device stands for it; else the device. */
	name: string;
	/** The page of what the name names. */
	href: string;
	/** The name is a site's. */
	ofSite: boolean;
	views: DelayPosition[];
	/** Far from its usual delay, as any of the drawn collectors sees it. */
	far: boolean;
	/** Its spread in the last 5 hours is wide, wherever the delay is now (E.63 #28). */
	wide: boolean;
	/** The signs of both, such as `▲ ↕`; empty for a device that is usual. */
	signs: string;
	/** Its delays in words, such as `62.0 ms / 172 ms ▲`. */
	text: string;
}

/**
 * Rank devices by their delay, the highest first.
 *
 * @param rows - The devices.
 * @param who - The collectors to draw.
 * @param sites - Each device stands for its site.
 * @returns The ranking.
 */
export function ranked(rows: readonly DelayRow[], who: readonly string[], sites: boolean): Rank[] {
	const list = rows.map((row): Rank => {
		const seen = views(row, who);
		const far = seen.some((p) => p.far !== null);
		const wide = seen.some((p) => p.spread);
		const signs = [far ? '▲' : '', wide ? WIDE : ''].filter(Boolean).join(' ');
		const text = [seen.map((p) => msText(placed(p))).join(' / '), signs].filter(Boolean).join(' ');
		const site = sites && row.site_id !== null ? row.site : null;
		const name = site ?? row.name;
		const href = site && row.site_id ? siteHref(row.site_id) : deviceHref(row.device_id);
		return { row, name, href, ofSite: site !== null, views: seen, far, wide, signs, text };
	});
	const top = (r: Rank) => Math.max(0, ...r.views.map((p) => placed(p) ?? 0));
	const words = new Intl.Collator('en', { numeric: true });
	return list.sort((a, b) => top(b) - top(a) || words.compare(a.name, b.name));
}

/**
 * Part the ranking from the devices that have no delay at all.
 *
 * @param ranks - The ranking.
 * @returns Those with a delay, and the others.
 */
export function split(ranks: readonly Rank[]): { ranked: Rank[]; silent: Rank[] } {
	const speaks = (r: Rank) => r.views.some((p) => placed(p) !== null);
	return { ranked: ranks.filter(speaks), silent: ranks.filter((r) => !speaks(r)) };
}

const NICE = [1, 1.5, 2, 3, 4, 5, 6, 8, 10];

/**
 * The end of a scale that holds every bar, on a round number.
 *
 * @param ranks - The ranking.
 * @returns Milliseconds.
 */
export function rankEnd(ranks: readonly Rank[]): number {
	const every = ranks.flatMap((r) =>
		r.views.flatMap((p) => [
			placed(p) ?? 0,
			p.high_ms ?? 0,
			p.usual_delay_ms ?? 0,
			p.spread?.high_ms ?? 0
		])
	);
	const highest = Math.max(1, ...every);
	const size = 10 ** Math.floor(Math.log10(highest));
	return (NICE.find((n) => n * size >= highest) ?? 10) * size;
}

/** Where the lines of a linear scale stand, as shares of its end. */
export const QUARTERS = [0, 0.25, 0.5, 0.75, 1] as const;

/**
 * Write a line's value.
 *
 * @param ms - Milliseconds.
 * @returns Such as `75 ms` or `2.5 ms`.
 */
export function lineText(ms: number): string {
	return `${Number(ms.toFixed(ms < 10 ? 2 : 0))} ms`;
}
