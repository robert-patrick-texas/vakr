/**
 * Where the time axis of a page's graphs starts and ends, so that graphs, ping strips and the
 * state timeline stand exactly under each other (Appendix E.58 #4, #13).
 *
 * @packageDocumentation
 */
import type { WindowView } from '#lib/api/types.ts';
import { epoch } from './series.ts';

/** Width of the value axis at the left, in CSS pixels. */
export const PLOT_LEFT = 60;
/** Room at the right of a graph with no axis there. */
export const PLOT_RIGHT = 16;
/** Width of the loss axis at the right of the delay graph. */
export const LOSS_AXIS = 50;

/**
 * The time window of a graph, as every graph of a page draws it.
 *
 * @param window - The answer's window.
 * @returns Start and end, in Unix seconds.
 */
export function timeSpan(window: WindowView): [number, number] {
	return [epoch(window.start), epoch(window.end)];
}

/**
 * Where a moment stands on the time axis.
 *
 * @param at - Unix seconds.
 * @param span - The window.
 * @returns Such as `12.5%`; null outside the window.
 */
export function placeOf(at: number | null, span: readonly [number, number]): string | null {
	const share = at === null ? NaN : (at - span[0]) / (span[1] - span[0]);
	return share >= 0 && share <= 1 ? `${(share * 100).toFixed(3)}%` : null;
}
