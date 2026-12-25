/**
 * What a mark of a plot says of a device, as one collector sees it (Appendix E.63 #14 to #19;
 * MPOS-008, WEB-T09).
 *
 * Nothing here joins two collectors. A mark stands at the median of the last three polls, by which
 * the server judges a delay (E.60 #3), and at the newest poll where there is no such median. A device
 * that gives no answer has no delay: it stands at the edge of the plot, with a cross.
 *
 * @packageDocumentation
 */
import type { DelayCollector, DelayPosition, DelayRow, SpreadView } from '#lib/api/types.ts';

/** How a mark is drawn: its collector's own shape, a triangle, a cross, or a dashed ring. */
export type MarkState = 'well' | 'trouble' | 'none' | 'apart';

/** What the shapes mean, for the key. */
export const STATE_WORDS: Record<Exclude<MarkState, 'well'>, string> = {
	trouble: 'degraded',
	none: 'no answer',
	apart: 'maintenance, or no reading'
};

/**
 * Choose the shape of a device's mark.
 *
 * @param p - What one collector sees.
 * @returns The state.
 */
export function markState(
	p: Pick<DelayPosition, 'status' | 'delay_ms' | 'loss_percent'>
): MarkState {
	if (p.status.color === 'gray') return 'apart';
	if (p.status.color === 'red') return 'none';
	if (p.delay_ms === null) return p.loss_percent === 100 ? 'none' : 'apart';
	return p.status.color === 'amber' ? 'trouble' : 'well';
}

/**
 * The delay at which a mark stands.
 *
 * @param p - What one collector sees.
 * @returns Milliseconds; null for a device that gives no answer now.
 */
export function placed(p: Pick<DelayPosition, 'delay_ms' | 'judged_delay_ms'>): number | null {
	return p.delay_ms === null ? null : (p.judged_delay_ms ?? p.delay_ms);
}

/**
 * What the chosen collectors see of a device, in the order of the collectors.
 *
 * @param row - The device.
 * @param who - The collectors to draw.
 * @returns One view for each that has one.
 */
export function views(row: DelayRow, who: readonly string[]): DelayPosition[] {
	return who.flatMap((id) => row.positions.find((p) => p.collector_id === id) ?? []);
}

/**
 * Write a delay as a plot does.
 *
 * @param ms - Milliseconds, or null.
 * @returns Such as `172 ms`, `49.4 ms`, or `—`.
 */
export function msText(ms: number | null): string {
	if (ms === null) return '—';
	return `${ms >= 100 ? Math.round(ms) : ms.toFixed(1)} ms`;
}

/** The sign of a wide spread, apart from ▲ for a delay that is far now (E.63 #28). */
export const WIDE = '↕';

/**
 * Say how wide the spread of the last 5 hours is.
 *
 * @param s - The spread, which is there only while it is wide.
 * @returns Such as `wide spread in 5 hours: 33.0 ms to 95.0 ms, 4 of 20 steps far from usual`.
 */
export function spreadWords(s: SpreadView): string {
	const range = s.low_ms === null ? '' : `: ${msText(s.low_ms)} to ${msText(s.high_ms)}`;
	const why = s.far_steps > 0 ? [`${s.far_steps} of ${s.steps} steps far from usual`] : [];
	if (s.shaky) why.push('much more jitter than usual');
	return [`wide spread in 5 hours${range}`, ...why].join(', ');
}

/**
 * Say what one collector sees of a device.
 *
 * @param p - Its view.
 * @returns Such as `from east 49.4 ms, usual 18.0 ms, jitter 4.6 ms, loss 60%, packet loss`.
 */
export function viewWords(p: DelayPosition): string {
	const state = markState(p);
	const now =
		state === 'none' ? 'no answer' : p.delay_ms === null ? 'no reading' : msText(placed(p));
	const usual =
		p.usual_delay_ms === null ? 'usual not known yet' : `usual ${msText(p.usual_delay_ms)}`;
	return [
		`from ${p.position} ${now}`,
		usual,
		p.jitter_ms === null ? null : `jitter ${msText(p.jitter_ms)}`,
		p.loss_percent === null ? null : `loss ${Math.round(p.loss_percent)}%`,
		p.reason,
		p.spread ? spreadWords(p.spread) : null
	]
		.filter(Boolean)
		.join(', ');
}

/**
 * Say everything that a mark stands for.
 *
 * @param row - The device.
 * @param who - The collectors to draw.
 * @returns The name, the site, and a line for each collector.
 */
export function deviceLines(row: DelayRow, who: readonly string[]): string[] {
	return [row.name, ...(row.site ? [row.site] : []), ...views(row, who).map(viewWords)];
}

/**
 * Put devices in the order of their places: by region, site and name (E.63 #15).
 *
 * @param rows - The devices.
 * @returns A new list. Two maps of the same devices so have each site at the same angle.
 */
export function byPlace(rows: readonly DelayRow[]): DelayRow[] {
	const words = new Intl.Collator('en', { numeric: true });
	// What has no region, or no site, comes last.
	const compare = (a: string | null, b: string | null) =>
		a === b ? 0 : a === null ? 1 : b === null ? -1 : words.compare(a, b);
	return [...rows].sort(
		(a, b) =>
			compare(a.region, b.region) || compare(a.site, b.site) || words.compare(a.name, b.name)
	);
}

/**
 * How much a device stands out: what a person should see first comes first.
 *
 * @param row - The device.
 * @param who - The collectors to draw.
 * @returns Larger for worse: no answer, then the loss, then the size of the move, then jitter.
 */
export function oddness(row: DelayRow, who: readonly string[]): number {
	const each = views(row, who).map((p) => {
		if (!p.stands_out) return 0;
		if (markState(p) === 'none') return 1e6;
		const move = p.far ? Math.max(p.far.times ?? 1, 1 / (p.far.times || 1)) : 0;
		return 1 + (p.loss_percent ?? 0) * 1000 + move * 10 + (p.shaky ? 1 : 0);
	});
	return Math.max(0, ...each);
}

/**
 * Tell whether what one collector sees of a device has a place on a scatter plot.
 *
 * A device that gives no answer has one, with a cross. What was not read has none, and neither has a delay
 * that cannot be compared: at the foot of the plot it would read as usual (invariant 1).
 *
 * @param p - What one collector sees.
 * @param delayOnly - The plot of the delay against usual; else that of the loss.
 * @returns False for a mark that would claim what nobody knows.
 */
export function hasPlace(p: DelayPosition, delayOnly: boolean): boolean {
	if (markState(p) === 'none') return true;
	if (p.loss_percent === null || p.delay_ms === null) return false;
	return p.usual_delay_ms !== null && p.judged_delay_ms !== null
		? true
		: !delayOnly && p.loss_percent > 0;
}

/**
 * Choose the devices that a crowded plot names (E.63 #15).
 *
 * Those that give no answer have a cross at the edge already, and there may be many. So they take at most
 * three names while another device stands out: the one that moved always has its name.
 *
 * @param rows - The devices that are drawn.
 * @param who - The collectors to draw.
 * @param most - Names that the plot has room for.
 * @returns The devices, the first call on the room first.
 */
export function namedRows(
	rows: readonly DelayRow[],
	who: readonly string[],
	most: number
): DelayRow[] {
	const top = (row: DelayRow) => Math.max(0, ...views(row, who).map((p) => placed(p) ?? 0));
	const sorted = [...rows]
		.filter((row) => views(row, who).length > 0)
		.sort((a, b) => oddness(b, who) - oddness(a, who) || top(b) - top(a));
	const silent = sorted.filter((row) => views(row, who).some((p) => markState(p) === 'none'));
	const moved = sorted.filter((row) => !silent.includes(row) && oddness(row, who) > 0);
	const calm = sorted.filter((row) => !silent.includes(row) && !moved.includes(row));
	const first = moved.slice(0, Math.max(most - Math.min(silent.length, 3), 0));
	const rest = [...silent, ...moved.slice(first.length), ...calm];
	return [...first, ...rest].slice(0, most);
}

/** Devices that a scatter plot draws (E.63 #16). */
export const SCATTER_MOST = 40;

/**
 * Choose what a scatter plot draws: what stands out, the worst first.
 *
 * @param rows - The devices that were read.
 * @param who - The collectors to draw.
 * @param delayOnly - Only what is far from its usual delay, or gives no answer.
 * @param normal - Fill up with devices that do not stand out, as far as they have a place.
 * @returns At most `SCATTER_MOST` devices.
 */
export function drawnRows(
	rows: readonly DelayRow[],
	who: readonly string[],
	delayOnly: boolean,
	normal: boolean
): DelayRow[] {
	const odd = (row: DelayRow) =>
		views(row, who).some(
			(p) => p.stands_out && (!delayOnly || p.far !== null || markState(p) === 'none')
		);
	const sorted = [...rows].sort((a, b) => oddness(b, who) - oddness(a, who));
	const out = sorted.filter(odd);
	const known = (row: DelayRow) => views(row, who).some((p) => hasPlace(p, delayOnly));
	const rest = normal ? sorted.filter((r) => !odd(r) && known(r)) : [];
	return [...out, ...rest].slice(0, SCATTER_MOST);
}

/**
 * Name the collectors, the first letter large, for a button.
 *
 * @param c - The collector.
 * @returns Such as `East`.
 */
export function collectorName(c: Pick<DelayCollector, 'position'>): string {
	return c.position.charAt(0).toUpperCase() + c.position.slice(1);
}
