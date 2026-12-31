/**
 * What the full graphs of one page share: the plot area, the window, and the cursor (12.6, UI-010;
 * Appendix E.58 #13).
 *
 * Only `src/lib/charts/` imports uPlot (ADR-035 #10).
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';
import { nearest, type Teller } from '#lib/state/page-cursor.svelte.ts';
import type { Span } from '#lib/state/range-pick.svelte.ts';

/**
 * What a full graph of a page has in common with the others there (E.58 #13): the plot stands at
 * the same place, the time axis covers the whole window, and the cursor is one upright line that
 * finds each series' own nearest sample.
 *
 * @param span - The window, in Unix seconds.
 * @param right - Room at the right: `PLOT_RIGHT`, or 0 beside an axis there.
 * @returns The options to spread into the chart's own.
 */
export function pageGraph(
	span: readonly [number, number],
	right: number
): Pick<uPlot.Options, 'padding' | 'cursor'> & { x: uPlot.Scale } {
	return {
		padding: [8, right, 0, 0],
		cursor: {
			drag: { x: false, y: false },
			y: false,
			dataIdx: (u, series, at) => nearestSample(u, series, at),
			// A dot in the line's own colour: uPlot's would blot out the value that it marks.
			points: { size: 7, fill: strokeOf, stroke: strokeOf }
		},
		x: { time: true, range: () => [span[0], span[1]] }
	};
}

/**
 * The colour of a series' line.
 *
 * @param u - The chart.
 * @param series - The series' index.
 * @returns A CSS colour.
 */
function strokeOf(u: uPlot, series: number): string {
	const stroke = u.series[series]?.stroke;
	const colour = typeof stroke === 'function' ? stroke(u, series) : stroke;
	return typeof colour === 'string' ? colour : 'currentColor';
}

/**
 * How many points of the shared axis a series may be away from its own next sample: enough for two
 * collectors of one device, which poll in turn.
 */
const SAMPLE_REACH = 6;

/**
 * Find a series' sample nearest to a point of the shared time axis.
 *
 * Two collectors poll some seconds apart, so a series has no sample at the other's times
 * (`undefined`). A gap (`null`) is an answer of its own, and stays one.
 *
 * @param u - The chart.
 * @param series - The series' index.
 * @param at - The index under the cursor.
 * @param reach - How many points away to look.
 * @returns The index of the series' sample, or `at` with none near.
 */
export function nearestSample(
	u: Pick<uPlot, 'data'>,
	series: number,
	at: number,
	reach = SAMPLE_REACH
): number {
	const values = u.data[series];
	if (!values) return at;
	for (let by = 0; by <= reach; by += 1) {
		if (values[at - by] !== undefined) return at - by;
		if (values[at + by] !== undefined) return at + by;
	}
	return at;
}

/**
 * The points that belong to a series: a value, or a gap (`null`). At the times of the others it has nothing.
 *
 * @param values - The series' column.
 * @returns Their indices.
 */
function ownPoints(values: ArrayLike<unknown>): number[] {
	return Array.from(values, (v, i) => (v === undefined ? -1 : i)).filter((i) => i >= 0);
}

/**
 * Cut a line from the last value before a gap to the first value after it.
 *
 * uPlot cuts only from the point before each `null` to the point after it. On an axis that a series shares
 * with others, such a point is mostly another one's: pieces of the line went on through an outage, as a
 * delay that nobody measured (invariant 1).
 *
 * @param u - The chart.
 * @param series - The series' index.
 * @param from - The first index that is drawn.
 * @param to - The last one.
 * @returns The gaps, in pixels of the canvas.
 */
export function ownGaps(
	u: Pick<uPlot, 'data' | 'valToPos'>,
	series: number,
	from: number,
	to: number
): [number, number][] {
	const values = u.data[series] ?? [];
	const place = (i: number) => Math.round(u.valToPos(u.data[0][i] ?? 0, 'x', true));
	const gaps: [number, number][] = [];
	let [last, open] = [from, false];
	for (const i of ownPoints(values)) {
		if (i < from || i > to) continue;
		if (values[i] === null) open = true;
		else {
			if (open) gaps.push([place(last), place(i)]);
			[last, open] = [i, false];
		}
	}
	return open ? [...gaps, [place(last), place(to)]] : gaps;
}

/**
 * Find the values that no line reaches, because a gap stands on both sides. Each gets a dot.
 *
 * @param u - The chart.
 * @param series - The series' index.
 * @param all - uPlot has the room to draw a dot for every value.
 * @returns Their indices; null leaves the dots to uPlot.
 */
export function loneValues(u: Pick<uPlot, 'data'>, series: number, all: boolean): number[] | null {
	if (all) return null;
	const values = u.data[series] ?? [];
	const own = ownPoints(values);
	const none = (k: number) => values[own[k] ?? -1] == null;
	return own.filter((_i, k) => !none(k) && none(k - 1) && none(k + 1));
}

/** How a line is drawn whose time axis has the points of others too. */
export const OWN_LINE = {
	spanGaps: false,
	gaps: ownGaps,
	points: { filter: loneValues }
} satisfies uPlot.Series;

/**
 * The window that a chart shows.
 *
 * @param u - The chart.
 * @returns Start and end, in Unix seconds; null before its first drawing, and without a sample.
 */
export function shownSpan(u: Pick<uPlot, 'scales'>): Span | null {
	const { min, max } = u.scales['x'] ?? {};
	return min == null || max == null ? null : [min, max];
}

/**
 * Mark a moment in a chart, or show its newest values in the legend when nothing is marked.
 *
 * @param u - The chart, drawn at least once.
 * @param at - Unix seconds, or null. A moment outside the chart's window marks nothing.
 */
export function markMoment(u: uPlot, at: number | null): void {
	const span = shownSpan(u);
	const inside = at !== null && span !== null && at >= span[0] && at <= span[1];
	const here = inside ? { left: u.valToPos(at, 'x'), top: 1 } : { left: -10, top: -10 };
	u.setCursor(here, false);
	if (at === null) showNewest(u);
}

/**
 * Show each series' newest measured value in the legend (E.58 #19). A gap after it has no value to
 * show: the time (`newest.ts`) then says that it is not the current one.
 *
 * @param u - The chart, with no moment marked.
 */
export function showNewest(u: uPlot): void {
	const newest = (values: ArrayLike<unknown>) => Array.from(values).findLastIndex((v) => v != null);
	u.setLegend({ idxs: u.data.map(newest) }, false);
}

/**
 * Tell whether the legend shows the newest values, which need their time when they are old. A
 * marked moment has its time already.
 *
 * @param u - The chart.
 * @returns True while no moment is marked.
 */
export function atNewest(u: Pick<uPlot, 'cursor'>): boolean {
	return u.cursor.idx == null;
}

/**
 * Make the words of a graph for the page's slider.
 *
 * @param times - Returns the graph's times, in Unix seconds.
 * @param readout - Says the values at one of them, by its index.
 * @param newest - The newest measured values, in words.
 * @returns What the slider asks.
 */
export function sayAt(
	times: () => ArrayLike<number>,
	readout: (i: number) => string,
	newest: string
): Teller {
	return (at) => {
		if (at === null) return newest;
		const i = nearest(times(), at);
		return i < 0 ? 'no data' : readout(i);
	};
}

/**
 * Tell when the pointer is over a chart, which then leads the page's cursor.
 *
 * @param over - uPlot's layer over the drawing.
 * @param signal - Ends the listening when the chart is destroyed.
 * @param on - Hears true while the pointer is over the chart, and false once it has left. By
 * then uPlot has cleared the chart's own cursor, because its listener was added first.
 */
export function watchPointer(
	over: HTMLElement,
	signal: AbortSignal,
	on: (pointing: boolean) => void
): void {
	over.addEventListener('pointermove', () => on(true), { signal });
	over.addEventListener('mouseleave', () => on(false), { signal });
}
