/**
 * The one time window of a custom page, and the sizes of its graphs (Appendix E.63 #3, #5 to #7).
 *
 * Every graph of a page asks for the same start and end, so graphs that load at different
 * moments stand exactly under each other. The window ends at the time of the page's own answer,
 * on a whole minute, so a refresh moves all of them together.
 *
 * @example
 * ```ts
 * pageWindow({ preset: '1h' }, '2026-12-24T10:00:42Z');
 * // { start: '2026-12-24T09:00:00.000Z', end: '2026-12-24T10:00:00.000Z' }
 * ```
 *
 * @packageDocumentation
 */
import type { RangePreset, WindowView } from '#lib/api/types.ts';
import type { GraphRange } from '#lib/state/range.ts';

/** A closed window of time, UTC. */
export interface GraphWindow {
	start: string;
	end: string;
}

const MINUTE = 60_000;
const UNIT: Record<string, number> = { h: 60 * MINUTE, d: 1440 * MINUTE };
/** The routes for several subjects end here (E.60 #10). */
const LONG = 7 * 1440 * MINUTE;
/** The volume route ends here (E.60 #13). */
const COUNTED = 90 * 1440 * MINUTE;
/** Most stops of the slider (E.63 #6). */
const STOPS = 288;

/** Points of a graph, by the width of its section (E.63 #3). */
export const POINTS = { full: 300, half: 150 } as const;
/** Height of a graph in CSS pixels (E.63 #5). */
export const GRAPH_HEIGHT = { low: 110, middle: 170, high: 260 } as const;
/** Room for the graph of the drops, under the errors. */
export const DROPS = 90;
/** Least height of a drawing on a phone, where a key has several lines. */
export const LEAST = 80;
/** Height of a plot in CSS pixels (E.63 #5). */
export const PLOT_HEIGHT = { low: 360, middle: 480, high: 640 } as const;

/**
 * How long a preset is.
 *
 * @param preset - Such as `24h`.
 * @returns Milliseconds.
 */
export function spanOf(preset: RangePreset): number {
	return Number(preset.slice(0, -1)) * (UNIT[preset.slice(-1)] ?? 0);
}

/**
 * The window that every graph of a page shows.
 *
 * @param range - What the reader chose.
 * @param at - When the page's answer was worked out (UTC).
 * @returns The window; a custom range as it is.
 */
export function pageWindow(range: GraphRange, at: string): GraphWindow {
	if (range.preset === null) return { start: range.start, end: range.end };
	const end = Math.floor(Date.parse(at) / MINUTE) * MINUTE;
	return {
		start: new Date(end - spanOf(range.preset)).toISOString(),
		end: new Date(end).toISOString()
	};
}

/**
 * How long a window is.
 *
 * @param window - The window.
 * @returns Milliseconds.
 */
const lengthOf = (window: GraphWindow) => Date.parse(window.end) - Date.parse(window.start);

/**
 * Tell whether each subject of a window must be read alone.
 *
 * @param window - The window.
 * @returns True for more than 7 days.
 */
export function isLong(window: GraphWindow): boolean {
	return lengthOf(window) > LONG;
}

/**
 * Tell whether the volume of a window can be counted.
 *
 * @param window - The window.
 * @returns False for more than 90 days.
 */
export function isCounted(window: GraphWindow): boolean {
	return lengthOf(window) <= COUNTED;
}

/**
 * The moments at which the slider stops: even steps back from the end.
 *
 * @param window - The window.
 * @returns Unix seconds, ascending.
 */
export function sliderStops(window: GraphWindow): number[] {
	const end = Date.parse(window.end) / 1000;
	const length = lengthOf(window) / 1000;
	const step = Math.max(1, Math.ceil(length / STOPS / 60)) * 60;
	const many = Math.floor(length / step);
	return Array.from({ length: many + 1 }, (_, i) => end - (many - i) * step);
}

/** The time that a page shows. */
export interface PageTime {
	window: GraphWindow;
	/** The reader's preset; null for a custom range. */
	preset: RangePreset | null;
}

/**
 * Name the range that a page shows, to tell an answer about it from one about another range. A preset keeps
 * its name while its window moves on.
 *
 * @param page - The page's window and preset.
 * @returns Such as `24h`; both ends of a custom range.
 */
export function rangeName(page: PageTime): string {
	return page.preset ?? `${page.window.start} ${page.window.end}`;
}

/**
 * Put an answer on the page's own window.
 *
 * The routes for several subjects start their window on a step of their grid, a little before the
 * one that was asked for, and a closed window has no preset. With the page's window every graph has
 * one time axis, and words such as "since" know that it ends now.
 *
 * @param view - The answer.
 * @param page - The page's window and preset.
 * @returns The answer, with that window.
 */
export function inWindow<T extends { window: WindowView }>(view: T, page: PageTime): T {
	return { ...view, window: { ...view.window, ...page.window, preset: page.preset } };
}
