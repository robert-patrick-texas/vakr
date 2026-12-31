/**
 * Graphs of interfaces as the API makes them, for the tests of sums (Appendix E.78).
 *
 * @packageDocumentation
 */
import type { GraphView, Series } from '#lib/api/types.ts';
import type { Part } from './sum-steps.ts';

export const START = Date.parse('2026-12-24T10:00:00Z') / 1000;
const MINUTE = 60;
/**
 * A time after the start.
 *
 * @param minutes - How long after it.
 * @returns Unix seconds.
 */
export const T = (minutes: number) => START + minutes * MINUTE;
/**
 * Write a time as the API does.
 *
 * @param seconds - Unix seconds.
 * @returns UTC ISO 8601.
 */
export const iso = (seconds: number) => new Date(seconds * 1000).toISOString();

/** How a series is read. */
interface Read {
	/** Seconds of a step of the grid. */
	step?: number;
	interval?: number;
	/** Seconds from the start to the first poll. */
	from?: number;
	/** The end of the window, in minutes. */
	end?: number;
}

/**
 * A series on a grid as the API makes it: a point for each step with a poll, and one without a value for
 * each step of a stretch without polls.
 *
 * @param metric - Such as `in_bps`.
 * @param value - What each poll reads.
 * @param away - The stretch without polls, in minutes.
 * @param read - The steps and the polls.
 * @returns The series, over an hour if `read` has no other end.
 */
export function series(
	metric: string,
	value: number,
	away: [number, number],
	read: Read = {}
): Series {
	const { step = 120, interval = 60, from = 0, end = 60 } = read;
	const at = new Map<number, number | null>();
	for (let t = T(away[0]); t < T(away[1]); t += step) at.set(t, null);
	let newest: string | null = null;
	for (let t = START + from; t < T(end); t += interval) {
		if (t >= T(away[0]) && t < T(away[1])) continue;
		at.set(Math.floor(t / step) * step, value);
		newest = iso(t);
	}
	const points = [...at].sort(([a], [b]) => a - b).map(([t, v]) => ({ t: iso(t), value: v, flags: [], high: v })); // prettier-ignore
	return { metric, label: metric, collector_id: 'e', position: 'east', points, gaps: 0, markers: [],
		resolutions: [{ source: 'native', start: iso(START), end: iso(T(end)), bucket_seconds: step }],
		truncated: false, newest_at: newest, interval_seconds: interval,
		unit: metric.endsWith('_discards') ? 'drop/s' : null }; // prettier-ignore
}

/**
 * One interface of a sum.
 *
 * @param id - Its ID.
 * @param all - Its series.
 * @returns The interface with its graph.
 */
export function part(id: string, ...all: Series[]): Part {
	const view: GraphView = { kind: 'traffic', subject_id: id, subject: id, available: all.length > 0,
		reason: all.length > 0 ? null : 'telemetry unavailable', source: 'auto', series: all,
		window: { start: iso(START), end: iso(T(60)), preset: null, timezone: 'UTC' },
		unit: { base: 'bit/s', display: 'Mbit/s', divisor: 1e6 }, truncated: false,
		references: [{ kind: 'capacity', value: 1e9, label: 'Capacity' }], generated_at: iso(T(60)),
		notes: ['one'] }; // prettier-ignore
	return { id, view };
}
