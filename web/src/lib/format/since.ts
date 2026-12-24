/**
 * Words for when a state began and what was last seen before it (12.5, UI-015; Appendix E.56,
 * E.58 #7).
 *
 * A time that is not known is said to be not known. It is never made up from another one.
 *
 * @example
 * ```ts
 * sinceWords('2026-12-24T15:18:00Z', 'America/Chicago', now); // 'since 09:18, 42 min'
 * ```
 *
 * @packageDocumentation
 */
import type { LatencyView, LinkView } from '#lib/api/types.ts';
import { age, formatInstant } from './time.ts';

/**
 * A short time: the clock, with the date where it is another day.
 *
 * @param iso - UTC ISO 8601 time.
 * @param zone - The display zone.
 * @param now - The time now.
 * @returns Such as `09:18`, or `2026-12-23 21:40`.
 */
export function shortTime(iso: string | Date, zone: string, now: Date): string {
	const text = formatInstant(iso, zone);
	const today = formatInstant(now, zone).slice(0, 10);
	return text.startsWith(today) ? text.slice(11, 16) : text.slice(0, 16);
}

/**
 * Say since when, and how long that is.
 *
 * @param iso - UTC ISO 8601 time, or null when it is not known.
 * @param zone - The display zone.
 * @param now - The time now.
 * @returns Such as `since 09:18, 42 min`; null when it is not known.
 */
export function sinceWords(iso: string | null, zone: string, now: Date): string | null {
	if (iso === null) return null;
	const seconds = (now.getTime() - Date.parse(iso)) / 1000;
	return `since ${shortTime(iso, zone, now)}, ${age(Math.max(0, seconds))}`;
}

/** The last answer that the graph's window holds. */
export interface LastAnswer {
	at: string;
	/** False: the graph has buckets, so the time is the start of one. */
	exact: boolean;
}

/**
 * Find the newest poll in the window that a probe answered, over all collectors.
 *
 * @param view - The reachability answer.
 * @returns The answer's time; null when no poll of the window was answered.
 */
export function lastAnswer(view: LatencyView | undefined): LastAnswer | null {
	let best: LastAnswer | null = null;
	for (const { loss } of view?.positions ?? []) {
		const point = loss.points.findLast((p) => p.value !== null && p.value < 100);
		if (!point || (best && Date.parse(best.at) >= Date.parse(point.t))) continue;
		best = { at: point.t, exact: loss.resolutions.at(-1)?.bucket_seconds == null };
	}
	return best;
}

/**
 * Say when a device that is down began to be, and when it last answered.
 *
 * @param since - `status_since` of the device's row.
 * @param last - The last answer in the window; null when the window has none. Left out while the
 * graph loads, and for a window that ended in the past, which says nothing of the last answer.
 * @param zone - The display zone.
 * @param now - The time now.
 * @returns Such as `since 09:18, 42 min; last answer about 09:16`.
 */
export function downWords(
	since: string | null,
	last: LastAnswer | null | undefined,
	zone: string,
	now: Date
): string {
	const began = sinceWords(since, zone, now) ?? 'since when is not known';
	if (last === undefined) return began;
	const answer = last
		? `last answer ${last.exact ? '' : 'about '}${shortTime(last.at, zone, now)}`
		: 'no answer in the window shown';
	return `${began}; ${answer}`;
}

/**
 * Say what is known of a port that is not up: since when, the last traffic, and the reason.
 *
 * @param link - The API's state of the port.
 * @param zone - The display zone.
 * @param now - The time now.
 * @returns Such as `since 09:18, 42 min; last traffic 09:17`; null for a port that is up.
 */
export function portTimes(link: LinkView, zone: string, now: Date): string | null {
	if (link.word === 'Up') return null;
	const traffic = link.last_traffic_at
		? `last traffic ${shortTime(link.last_traffic_at, zone, now)}`
		: null;
	const words = [sinceWords(link.since, zone, now), traffic, link.reason].filter(Boolean);
	return words.length > 0 ? words.join('; ') : null;
}
