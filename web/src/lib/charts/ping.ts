/**
 * What each poll's ping came to, as stretches of one state (ICMP-009, UI-010; Appendix E.58 #4).
 *
 * The loss series of a collector has one point for each poll, or for each bucket of polls in a
 * long window. Points that follow each other with the same state make one stretch:
 *
 * - `answered`: no probe was lost.
 * - `some`: some probes were lost.
 * - `none`: every probe was lost.
 * - `maintenance`: the record carries that mark, whatever it measured.
 * - `unmeasured`: nothing was stored. This is never "no answer" (invariant 2).
 *
 * @example
 * ```ts
 * pingStretches(position.loss, view.window); // [{ state: 'answered', start: …, end: … }]
 * ```
 *
 * @packageDocumentation
 */
import type { Point, Series, WindowView } from '#lib/api/types.ts';
import { formatInstant } from '#lib/format/time.ts';
import { timeSpan } from './plot-area.ts';
import { epoch } from './series.ts';

/** What a stretch of polls came to. */
export type PingState = 'answered' | 'some' | 'none' | 'maintenance' | 'unmeasured';

/** The words of each state, in the order of the key. */
export const PING_WORDS: Record<PingState, string> = {
	answered: 'answered',
	some: 'some loss',
	none: 'no answer',
	maintenance: 'maintenance',
	unmeasured: 'not measured'
};

/** One stretch, in Unix seconds. */
export interface Stretch {
	state: PingState;
	start: number;
	end: number;
}

/** Seconds of one poll when the answer names no step (E.9). */
const POLL_S = 60;

/**
 * The state of one point of a loss series.
 *
 * @param point - The point.
 * @returns Its state.
 */
export function pingState(point: Pick<Point, 'value' | 'flags'>): PingState {
	if (point.flags.includes('maintenance')) return 'maintenance';
	if (point.value === null) return 'unmeasured';
	if (point.value <= 0) return 'answered';
	return point.value >= 100 ? 'none' : 'some';
}

/**
 * How long one point of a series stands for.
 *
 * @param series - The series.
 * @returns Seconds: the bucket, else the usual distance between two points.
 */
export function stepOf(series: Series): number {
	const bucket = series.resolutions.at(-1)?.bucket_seconds;
	if (bucket) return bucket;
	const times = series.points.map((p) => epoch(p.t));
	const steps = times
		.slice(1)
		.map((t, i) => t - (times[i] ?? t))
		.sort((a, b) => a - b);
	return steps[steps.length >> 1] || POLL_S;
}

/**
 * Turn a collector's loss series into stretches that cover the window.
 *
 * @param loss - The loss series.
 * @param window - The answer's window.
 * @returns Stretches in time order. A sliver shorter than one step at either edge is left out:
 * the window starts between two polls, and nothing is missing there.
 */
export function pingStretches(loss: Series, window: WindowView): Stretch[] {
	const [start, end] = timeSpan(window);
	const step = stepOf(loss);
	const found: Stretch[] = [];
	const add = (state: PingState, from: number, to: number) => {
		const last = found.at(-1);
		if (to <= from) return;
		if (last?.state === state && last.end >= from) last.end = to;
		else found.push({ state, start: from, end: to });
	};
	const points = loss.points.map((p) => ({ at: Math.max(epoch(p.t), start), point: p }));
	add('unmeasured', start, points[0]?.at ?? end);
	points.forEach(({ at, point }, i) => {
		const next = points[i + 1]?.at;
		// The newest point stands for one step, not for the rest of the window.
		add(pingState(point), at, next ?? Math.min(at + step, end));
		if (next === undefined) add('unmeasured', at + step, end);
	});
	const edge = (s: Stretch) => s.state === 'unmeasured' && s.end - s.start < step * 1.5;
	if (found.length > 1 && found[0] && edge(found[0])) found.shift();
	const last = found.at(-1);
	if (found.length > 1 && last && edge(last)) found.pop();
	return found;
}

/**
 * A short time for a stretch: the clock, with the date where it is another day than the end.
 *
 * @param at - Unix seconds.
 * @param zone - The display zone.
 * @param now - The end of the window.
 * @returns Such as `09:18`, or `12-23 21:40`.
 */
export function clock(at: number, zone: string, now: number): string {
	const text = formatInstant(new Date(at * 1000), zone);
	const today = formatInstant(new Date(now * 1000), zone).slice(0, 10);
	return text.startsWith(today) ? text.slice(11, 16) : text.slice(5, 16);
}

/**
 * Say what a strip shows.
 *
 * @param stretches - The strip's stretches.
 * @param zone - The display zone.
 * @param end - The end of the window, in Unix seconds.
 * @param most - How many stretches to name, the newest ones.
 * @param live - The window ends now, so a stretch that reaches its end still lasts.
 * @returns Such as `No answer 13:50 to 13:52.` or `Every poll answered.`
 */
export function pingWords(
	stretches: readonly Stretch[],
	zone: string,
	end: number,
	most: number,
	live = true
): string {
	const other = stretches.filter((s) => s.state !== 'answered');
	if (stretches.length === 0 || stretches.every((s) => s.state === 'unmeasured'))
		return 'Not measured in this window.';
	if (other.length === 0) return 'Every poll answered.';
	const lasting = live ? stretches.at(-1) : undefined;
	const named = other.slice(-most).map((s) => {
		const word = PING_WORDS[s.state];
		const from = clock(s.start, zone, end);
		const text = s === lasting ? `since ${from}` : `${from} to ${clock(s.end, zone, end)}`;
		return `${word.charAt(0).toUpperCase()}${word.slice(1)} ${text}`;
	});
	const more = other.length - named.length;
	return `${named.join('; ')}${more > 0 ? `; and ${more} earlier` : ''}.`;
}
