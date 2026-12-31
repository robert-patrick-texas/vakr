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
 * @param window - The window of the answer, or of the page.
 * @returns Start and end, in Unix seconds.
 */
export function timeSpan(window: Pick<WindowView, 'start' | 'end'>): [number, number] {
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

/**
 * The moment under the pointer: the other way round from `placeOf`.
 *
 * @param event - Where the pointer is.
 * @param plot - The element that covers the plot area.
 * @param span - The window.
 * @returns Unix seconds; an end of the window once the pointer is past it.
 */
export function momentAt(
	event: Pick<PointerEvent, 'clientX'>,
	plot: Element,
	span: readonly [number, number]
): number {
	const box = plot.getBoundingClientRect();
	const share = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width));
	return span[0] + share * (span[1] - span[0]);
}

/** The least width of a stretch, in percent: SVG draws nothing of no width. */
const THIN = 0.1;

/**
 * Where a stretch of time stands on the time axis.
 *
 * @param stretch - Its start and its end, in Unix seconds; null for none.
 * @param span - The window.
 * @returns The part that the window holds, such as `{ x: '25.000%', width: '12.500%' }`; null for none.
 */
export function stretchOf(
	stretch: readonly [number, number] | null,
	span: readonly [number, number]
): { x: string; width: string } | null {
	if (!stretch || stretch[1] < span[0] || stretch[0] > span[1]) return null;
	const share = (at: number) =>
		Math.min(1, Math.max(0, (at - span[0]) / (span[1] - span[0]))) * 100;
	const [from, to] = [share(stretch[0]), share(stretch[1])];
	return { x: `${from.toFixed(3)}%`, width: `${Math.max(THIN, to - from).toFixed(3)}%` };
}
