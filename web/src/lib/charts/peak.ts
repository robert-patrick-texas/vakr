/**
 * The peaks of a graph: the highest value that was measured in each step (RET-004, 10.6; Appendix
 * E.72).
 *
 * In a long window a step holds many polls, and the line is their average. A short burst does not show
 * in it. The API sends the highest value of each step beside the average, and these functions
 * read it. A step without one has no peak: a gap, and never the average in its place (invariant 1).
 *
 * vakr knows of a peak in which step it was, and not at which minute. So its time is that step, in
 * words such as "in the 2 h from 14:00".
 *
 * @example
 * ```ts
 * const peak = peakUse(view);
 * peak && `${peak.value} % ${whenText(peak, (iso) => shortInstant(iso, zone))}`;
 * ```
 *
 * @packageDocumentation
 */
import type { GraphView, Series, Unit } from '#lib/api/types.ts';
import { epoch, formatValue } from './series.ts';

/** The highest or the lowest value of a series, with the time that vakr knows. */
export interface Peak {
	value: number;
	/** The start of its step, or the time of its poll. */
	at: string;
	/** Seconds of the step, as far as the window holds it; null for a single poll. */
	step: number | null;
}

/** The largest use, and which way. */
export interface UsePeak extends Peak {
	direction: 'in' | 'out';
}

/**
 * Say how long the step of a point is.
 *
 * A step begins at a round time. So the window may cut the first one and the last one, and then
 * only the part in the window counts. A step may hold the end of the rollups and the first
 * samples after them: both parts have one width, and it is one step.
 *
 * @param s - The series.
 * @param at - The time of the point, in Unix seconds.
 * @returns Seconds; null where each point is one poll.
 */
function stepAt(s: Series, at: number): number | null {
	const from = Math.max(
		s.resolutions.findLastIndex((r) => epoch(r.start) <= at),
		0
	);
	const width = s.resolutions[from]?.bucket_seconds ?? null;
	if (width === null) return null;
	const other = s.resolutions.findIndex((r, i) => i > from && r.bucket_seconds !== width);
	const last = s.resolutions.at(other === -1 ? -1 : other - 1);
	return Math.min((Math.floor(at / width) + 1) * width, epoch(last?.end ?? '')) - at;
}

/**
 * Tell whether a point is a single poll. Its value is its own peak, and no average (E.72).
 *
 * @param s - The series.
 * @param at - The time of the point, in Unix seconds.
 * @returns False for a step, whatever it holds.
 */
export function isPoll(s: Series, at: number): boolean {
	return stepAt(s, at) === null;
}

/**
 * Tell whether a graph draws the peaks of a series: its steps are longer than one poll.
 *
 * Traffic, use, packets, errors and drops have a direction. The Health page's lines have none, and
 * keep their one line.
 *
 * @param s - The series.
 * @returns False in a window of single polls, where the line is each value itself.
 */
export function hasPeaks(s: Series): boolean {
	const poll = s.interval_seconds ?? 0;
	return (
		/^(in|out)_/.test(s.metric) &&
		s.resolutions.some((r) => r.bucket_seconds !== null && r.bucket_seconds > poll) &&
		s.points.some((p) => p.high != null)
	);
}

/**
 * The peaks of a series on a graph's time axis.
 *
 * @param s - The series.
 * @param divisor - Of the unit that the graph shows.
 * @param xs - The axis, in Unix seconds.
 * @returns One value for each time; `null` for a step without a peak, and `undefined` where the series
 * has no step. A single poll is its own peak.
 */
export function peakColumn(
	s: Series,
	divisor: number,
	xs: readonly number[]
): (number | null | undefined)[] {
	const high = new Map(
		s.points.map((p) => {
			const at = epoch(p.t);
			const value = isPoll(s, at) ? p.value : p.high;
			return [at, value == null ? null : value / divisor];
		})
	);
	return xs.map((x) => high.get(x));
}

/**
 * Find the highest or the lowest value that was measured in the window.
 *
 * @param s - The series.
 * @param end - Which of the two.
 * @returns The value, in the unit of the answer; null when nothing was measured.
 */
export function extreme(s: Series, end: 'high' | 'low'): Peak | null {
	const sign = end === 'high' ? 1 : -1;
	let best: Peak | null = null;
	for (const p of s.points) {
		const step = stepAt(s, epoch(p.t));
		const value = step === null ? p.value : p[end];
		if (value == null || (best && sign * value <= sign * best.value)) continue;
		best = { value, at: p.t, step };
	}
	return best;
}

/**
 * Find the largest use in the window, in either direction (E.58 #12, RATE-008).
 *
 * @param view - The use graph's answer.
 * @returns The peak; null when no point has a value.
 */
export function peakUse(view: GraphView | undefined): UsePeak | null {
	const peaks = (view?.available ? view.series : []).flatMap((s): UsePeak[] => {
		const peak = extreme(s, 'high');
		return peak ? [{ ...peak, direction: s.metric.startsWith('out_') ? 'out' : 'in' }] : [];
	});
	return peaks.reduce<UsePeak | null>((a, b) => (a && a.value >= b.value ? a : b), null);
}

/**
 * Say when a peak was, and no more than vakr knows.
 *
 * @param peak - The peak.
 * @param instant - Words a time.
 * @returns Such as `in the 2 h from 14:00`; for a single poll the time alone.
 */
export function whenText(peak: Peak, instant: (iso: string) => string): string {
	if (peak.step === null) return instant(peak.at);
	const minutes = Math.max(1, Math.round(peak.step / 60));
	const long = minutes % 60 === 0 ? `${minutes / 60} h` : `${minutes} min`;
	return `in the ${long} from ${instant(peak.at)}`;
}

/** The first words of a key whose graph has peaks. */
export const PAIR = 'Average / peak';
/** The same where no wide graph stands above that says it in full. */
export const SHORT_PAIR = 'Avg / peak';

/**
 * Say an average and its peak in the few characters of a key, in the order of `PAIR`.
 *
 * @param average - The average, in the unit of the graph's heading.
 * @param peak - The highest value of the same step.
 * @returns Such as `255 / 412`; a dash for a value that is not there.
 */
export function pairText(
	average: number | null | undefined,
	peak: number | null | undefined
): string {
	return [average, peak].map((v) => formatValue(v, '').trim()).join(' / ');
}

/**
 * Say an average and its peak in words, as the page's slider does.
 *
 * @param average - The average, in the unit that is shown.
 * @param peak - The highest value of the same step.
 * @param display - The unit; empty where the heading has it.
 * @returns Such as `average 255, peak 412 Mbit/s`.
 */
export function bothText(
	average: number | null | undefined,
	peak: number | null | undefined,
	display: string
): string {
	if (average == null) return formatValue(average, display);
	if (peak == null) return `average ${formatValue(average, display).trim()}, no peak`;
	return `average ${formatValue(average, '').trim()}, peak ${formatValue(peak, display)}`.trim();
}

/**
 * The newest average and its peak.
 *
 * @param s - The series.
 * @param unit - Its unit.
 * @returns Such as `average 255, peak 412 Mbit/s`; the value alone for a single poll; null when
 * nothing was measured.
 */
export function newestBoth(s: Series, unit: Unit): string | null {
	const point = s.points.findLast((p) => p.value !== null);
	if (point?.value == null) return null;
	const value = point.value / unit.divisor;
	if (isPoll(s, epoch(point.t))) return formatValue(value, unit.display);
	return bothText(value, point.high == null ? null : point.high / unit.divisor, unit.display);
}
