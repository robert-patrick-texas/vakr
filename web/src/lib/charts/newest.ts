/**
 * The newest measured value of a series, as a graph's key and the page's slider say it (UI-010,
 * 12.6; Appendix E.58 #19).
 *
 * A value older than one poll interval is not the current one, so it stands with its time. A
 * collector that has stopped then never looks current (invariant 2). The times are the API's: a
 * point of a long window has the start of its bucket, and not the time of its last poll.
 *
 * @example
 * ```ts
 * newestText(view.series[0], view.unit, view.generated_at, zone); // '255 Mbit/s at 17:14'
 * ```
 *
 * @packageDocumentation
 */
import type { Series, Unit } from '#lib/api/types.ts';
import { clock } from './ping.ts';
import { epoch, formatValue } from './series.ts';
import { sumIn, sumText } from './sum-words.ts';

/**
 * The time of a series' newest value, when that value is not the current one.
 *
 * @param s - The series.
 * @param now - When the answer was made (UTC ISO 8601).
 * @param zone - The display zone.
 * @returns Such as `17:14`; nothing for a value at most one poll interval old, or for none.
 */
export function oldTime(s: Series, now: string, zone: string): string {
	const point = s.points.findLast((p) => p.value !== null);
	if (!point) return '';
	const at = epoch(s.newest_at ?? point.t);
	// An answer that does not say how often it polls gets the time: nothing may look current.
	if (s.interval_seconds != null && epoch(now) - at <= s.interval_seconds) return '';
	return clock(at, zone, epoch(now));
}

/**
 * The time of an old value as it stands after the value.
 *
 * @param s - The series.
 * @param now - When the answer was made (UTC ISO 8601).
 * @param zone - The display zone.
 * @returns Such as ` at 17:14`; nothing where `oldTime` has nothing.
 */
export function oldText(s: Series, now: string, zone: string): string {
	const time = oldTime(s, now, zone);
	return time && ` at ${time}`;
}

/**
 * The one time of a graph whose newest values are all from one sample, and old.
 *
 * Beside each value it would give the key of a narrow graph a second line, and move the page down
 * each time that a poll is a little late.
 *
 * @param series - The series of the graph.
 * @param now - When the answer was made (UTC ISO 8601).
 * @param zone - The display zone.
 * @returns Such as `17:14`; nothing when the times differ, or the values are current.
 */
export function sharedTime(series: readonly Series[], now: string, zone: string): string {
	const measured = series.filter((s) => s.points.some((p) => p.value !== null));
	const times = new Set(measured.map((s) => oldTime(s, now, zone)));
	return times.size === 1 ? ([...times][0] ?? '') : '';
}

/**
 * The newest measured value in words.
 *
 * @param s - The series.
 * @param unit - Its unit.
 * @param now - When the answer was made (UTC ISO 8601).
 * @param zone - The display zone.
 * @returns Such as `255 Mbit/s`, or `255 Mbit/s at 17:14`; "at least" of a sum that lacks an interface;
 * null when nothing was measured.
 */
export function newestText(s: Series, unit: Unit, now: string, zone: string): string | null {
	const point = s.points.findLast((p) => p.value !== null);
	if (point?.value == null) return null;
	const value = formatValue(point.value / unit.divisor, unit.display);
	return `${sumText(sumIn(s), epoch(point.t), value)}${oldText(s, now, zone)}`;
}
