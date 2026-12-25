/**
 * Words for a compact recent graph: its span, its last values and when, and its points with no
 * data (DASH-001, UI-010, 12.8).
 *
 * A list row's graph has no axes and no legend, so its text alternative says what a reader
 * would take from it. Missing points are counted, never read as 0.
 *
 * @example
 * ```ts
 * sparkText(view); // 'Traffic of core1 Gi0/0/3 over 24 h: last Inbound (east) 12.3 Mbit/s, …'
 * ```
 *
 * @packageDocumentation
 */
import type { GraphView } from '#lib/api/types.ts';
import { formatZoned, knownZone } from '#lib/format/time.ts';
import { clock } from './ping.ts';
import { epoch, formatValue, sharedBands, summarize } from './series.ts';

/** Shaded stretches that the words name, the newest ones. */
const STRETCHES = 3;

/**
 * A graph window's length in words.
 *
 * @param view - The graph.
 * @returns Such as `24 h`, or `30 min` under an hour.
 */
export function spanText(view: GraphView): string {
	const minutes = Math.round((Date.parse(view.window.end) - Date.parse(view.window.start)) / 60000);
	return minutes >= 60 ? `${Math.round(minutes / 60)} h` : `${minutes} min`;
}

/**
 * An instant to the minute, with the zone's short name (UI-010).
 *
 * @param iso - UTC ISO 8601 time.
 * @param zone - The display zone.
 * @returns Such as `2026-10-20 12:01 UTC`.
 */
function minuteText(iso: string, zone: string): string {
	const text = formatZoned(iso, zone); // '2026-10-20 12:01:30 UTC'
	return `${text.slice(0, 16)}${text.slice(19)}`;
}

/**
 * Say what the shaded stretches of a graph are: a small graph has no letters for them (E.59 #18).
 *
 * @param view - The graph.
 * @param zone - The display zone.
 * @returns Such as `; shaded: 13:44 to 14:15 no data`; nothing without one.
 */
function shadedText(view: GraphView, zone: string): string {
	const bands = sharedBands([{ title: view.kind, series: view.series }]);
	if (bands.length === 0) return '';
	const now = epoch(view.window.end);
	const named = bands
		.slice(-STRETCHES)
		.map((b) => `${clock(b.start, zone, now)} to ${clock(b.end, zone, now)} ${b.text}`);
	const more = bands.length - named.length;
	return `; shaded: ${named.join('; ')}${more > 0 ? `; and ${more} earlier` : ''}`;
}

/**
 * The text alternative of a compact graph, which is its title too.
 *
 * One time follows the values when every series has its last value at the same minute;
 * otherwise each value has its own time, so an older value never reads as current.
 *
 * @param view - The graph.
 * @returns What, over which span, the last value of each series and when, the gaps, and what is
 * shaded.
 */
export function sparkText(view: GraphView): string {
	const zone = knownZone(view.window.timezone) ? view.window.timezone : 'UTC';
	const sums = view.series.map((s) => summarize(s, view.unit));
	const at = sums.map((s) => (s.lastAt === null ? null : minuteText(s.lastAt, zone)));
	const times = new Set(at.filter((t) => t !== null));
	const shared = times.size === 1 ? [...times][0] : null;
	const last = sums.map((s, i) => {
		const value = `${s.label} ${formatValue(s.last, view.unit.display)}`;
		return shared === null && at[i] !== null ? `${value} at ${at[i]}` : value;
	});
	const missing = sums.reduce((n, s) => n + s.missing, 0);
	const points = sums.reduce((n, s) => n + s.points, 0);
	const what = `${view.kind.charAt(0).toUpperCase()}${view.kind.slice(1)} of ${view.subject}`;
	const when = shared === null ? '' : ` at ${shared}`;
	const gaps = missing > 0 ? `; ${missing} of ${points} points have no data` : '';
	return `${what} over ${spanText(view)}: last ${last.join(', ')}${when}${gaps}${shadedText(view, zone)}`;
}
