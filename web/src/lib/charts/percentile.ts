/**
 * The 95th percentile of a traffic graph's window, in words, and when it is drawn (12.6, RATE-008;
 * Appendix E.72).
 *
 * The API works it out: one figure for each direction of each collector, from the averages of the
 * quarter-hours. A person switches the lines on and off, and the browser keeps that. Until then they
 * show in a window of 10 days and more, where such a figure says something.
 *
 * @packageDocumentation
 */
import type { GraphView, Series, WindowView } from '#lib/api/types.ts';
import { formatValue, unitOf } from './series.ts';

/** The browser's word for the choice. */
export const PERCENTILE_KEY = 'vakr.percentile';
/** `auto` is the choice of a person who made none. */
export const PERCENTILE_CHOICES = ['on', 'off', 'auto'] as const;
export type PercentileChoice = (typeof PERCENTILE_CHOICES)[number];

/** The shortest window that shows the lines unasked. */
const LONG_MS = 10 * 86_400_000;

/**
 * Tell whether the lines show.
 *
 * @param choice - The person's choice.
 * @param window - The graph's window.
 * @returns True when they do.
 */
export function showsPercentile(
	choice: PercentileChoice,
	window: Pick<WindowView, 'start' | 'end'>
): boolean {
	if (choice !== 'auto') return choice === 'on';
	return Date.parse(window.end) - Date.parse(window.start) >= LONG_MS;
}

/**
 * Tell a line of the 95th percentile from a capacity line.
 *
 * @param kind - The kind of a reference.
 * @returns True for `p95_in` and `p95_out`.
 */
export function isPercentile(kind: string): boolean {
	return kind === 'p95_in' || kind === 'p95_out';
}

/**
 * Say how much of the window a figure rests on.
 *
 * @param s - The series.
 * @returns Such as `98% measured`. It says 100% only when no quarter-hour is missing, and never 0%.
 */
export function measuredText(s: Series): string {
	const { measured = 0, quarter_hours: all = 0 } = s.p95 ?? {};
	if (all === 0 || measured === 0) return 'not measured';
	const percent = Math.floor((100 * measured) / all);
	return percent === 0 ? 'under 1% measured' : `${percent}% measured`;
}

/**
 * Say the figures of a graph, for the line beside the box.
 *
 * @param view - The answer.
 * @returns Such as `in 398 Mbit/s, out 412 Mbit/s (15-minute averages, 98% measured)`, or why there
 * is none; null for a graph that has no such figure.
 */
export function percentileText(view: GraphView): string | null {
	const series = view.series.filter((s) => s.p95);
	if (series.length === 0) return null;
	const several = new Set(series.map((s) => s.position)).size > 1;
	const shares = new Set(series.map(measuredText));
	const each = series.map((s) => {
		const { display, divisor } = unitOf(s, view.unit);
		const value = s.p95?.value ?? null;
		const way = s.metric.startsWith('out_') ? 'out' : 'in';
		const share = shares.size > 1 ? ` (${measuredText(s)})` : '';
		const says = value === null ? 'none' : formatValue(value / divisor, display);
		return `${way}${several ? ` from ${s.position}` : ''} ${says}${share}`;
	});
	const reasons = new Set(series.map((s) => s.p95?.reason).filter(Boolean));
	if (series.every((s) => s.p95?.value == null)) return `none: ${[...reasons].join('; ')}`;
	const alike = shares.size === 1 ? `, ${[...shares][0]}` : '';
	const why = reasons.size > 0 ? `. None: ${[...reasons].join('; ')}` : '';
	return `${each.join(', ')} (15-minute averages${alike})${why}`;
}
