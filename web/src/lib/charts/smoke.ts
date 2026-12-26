/**
 * What the drawing "Smoke" shows of one collector: the smoke around the median, and the loss of each
 * poll in four steps (ICMP-009, 12.6, WEB-T05, WEB-T09; Appendix E.71).
 *
 * It follows SmokePing. The probes of a poll are sorted and paired: the fastest with the slowest, the second
 * with the second slowest. Each pair gives one shade of grey, so the smoke is darker where the probes
 * lie closer together. A long window has no probes: there the smoke is the band between the lowest
 * and the highest median, in one shade.
 *
 * Nothing here knows of a canvas: `smoke-options.ts` draws what this module works out.
 *
 * @example
 * ```ts
 * lossStep(20); // 1
 * probePairs([900, 1000, 1100, 1200, 1500]); // [[900, 1500], [1000, 1200]]
 * ```
 *
 * @packageDocumentation
 */
import type { LatencyData } from './latency.ts';

/** The highest loss of each step but the last, in percent of the probes (Appendix E.71). */
const STEP_ENDS = [0, 20, 60];
/** The step of a poll that nobody answered: it has no median, and so no stroke. */
export const NO_ANSWER = 4;
/** The words of each step, in the order of the key. */
export const STEP_NAMES = ['no loss', 'up to 20% lost', 'up to 60%', 'over 60%', 'no answer'];
/** The most shades: the collector sends at most 5 probes (`icmp.probes`). */
const SHADES = 2;

type Column = (number | null | undefined)[];

/** The lowest and the highest value of one shade at one point. */
export type Spread = [number, number];

/** One collector's drawing, point by point. */
export interface Smoke {
	/** Where each point starts and ends, in Unix seconds. */
	edges: [number, number][];
	/** The median of each point; null breaks the line. */
	median: (number | null)[];
	/** The step of each point's loss; null where nothing was measured. */
	steps: (number | null)[];
	/** The shades of the smoke, the widest first. */
	shades: (Spread | null)[][];
	/** The highest value drawn. */
	highest: number;
}

/**
 * The step of a loss, chosen from the loss as the words show it: with one decimal. The stored steps of a long
 * window are rounded, so a true 20% can come as 20.025. No loss and no answer are exact: a single lost
 * probe is never "no loss", and a single answer never "no answer".
 *
 * @param loss - Percent of the probes; null or undefined where nothing was measured.
 * @returns 0 for no loss, to 4 for no answer; null for "not measured", which is neither.
 */
export function lossStep(loss: number | null | undefined): number | null {
	if (loss == null) return null;
	if (loss <= 0) return 0;
	if (loss >= 100) return NO_ANSWER;
	// The words round with `toFixed` too (`formatValue`), so the two never differ.
	const step = STEP_ENDS.findIndex((end) => end > 0 && Number(loss.toFixed(1)) <= end);
	return step < 0 ? STEP_ENDS.length : step;
}

/**
 * Pair the answered probes of a poll from the outside in.
 *
 * @param rtts - The round-trip times, in any order.
 * @returns The pairs, the widest first. A probe left over in the middle has none.
 */
export function probePairs(rtts: readonly number[]): Spread[] {
	const sorted = rtts.toSorted((a, b) => a - b);
	return Array.from({ length: sorted.length >> 1 }, (_, k) => [
		sorted[k] ?? 0,
		sorted[sorted.length - 1 - k] ?? 0
	]);
}

/**
 * The time that each point stands for: to the middle between it and its neighbours.
 *
 * @param xs - The times, ascending, in Unix seconds.
 * @param step - The usual distance between two of them.
 * @returns Start and end of each. Beside a longer distance a point keeps half a step, so a time
 *   without a poll stays empty.
 */
export function pointEdges(xs: readonly number[], step: number): [number, number][] {
	const half = (from: number, to: number | undefined) => {
		const by = to === undefined ? Infinity : Math.abs(to - from);
		return (by > step * 1.5 ? step : by) / 2;
	};
	return xs.map((x, i) => [x - half(x, xs[i - 1]), x + half(x, xs[i + 1])]);
}

/**
 * The spread of one shade at one point.
 *
 * @param data - The collector's readings.
 * @param i - The point.
 * @param shade - 0 for the widest pair.
 * @returns The two values; the median twice where the poll has no such pair, so the shade ends there.
 */
function spreadAt(data: LatencyData, i: number, shade: number): Spread | null {
	const median = data.median[i];
	if (median == null) return null;
	return probePairs(data.smoke[i] ?? [])[shade] ?? [median, median];
}

/**
 * Work out one collector's drawing.
 *
 * @param data - Its readings, on its own time axis.
 * @param envelope - The window is long: the smoke is the band of medians.
 * @param step - Seconds from one point to the next.
 * @returns The drawing.
 */
export function smokeOf(data: LatencyData, envelope: boolean, step: number): Smoke {
	const steps = data.loss.map(lossStep);
	const measured = (column: Column) =>
		column.map((v, i) => (v == null || steps[i] == null ? null : v));
	const median = measured(data.median);
	const band = (_: unknown, i: number): Spread | null => {
		const [low, high] = [data.low[i], data.high[i]];
		return median[i] == null || low == null || high == null ? null : [low, high];
	};
	const shades = envelope
		? [median.map(band)]
		: Array.from({ length: SHADES }, (_, shade) =>
				median.map((v, i) => (v === null ? null : spreadAt(data, i, shade)))
			);
	const tops = [...median, ...(shades[0] ?? []).map((spread) => spread?.[1] ?? null)];
	return {
		edges: pointEdges(data.xs, step),
		median,
		steps,
		shades,
		highest: tops.reduce<number>((most, v) => Math.max(most, v ?? 0), 0)
	};
}

/**
 * Find the stretches of points that touch each other and all have a value.
 *
 * @param smoke - The drawing.
 * @param has - Tells whether a point has a value.
 * @returns The first and the last index of each stretch.
 */
export function stretches(smoke: Smoke, has: (i: number) => boolean): [number, number][] {
	const found: [number, number][] = [];
	smoke.edges.forEach(([start], i) => {
		if (!has(i)) return;
		const last = found.at(-1);
		// Half a second is the rounding of a middle between two times.
		const touches = last?.[1] === i - 1 && start - (smoke.edges[i - 1]?.[1] ?? 0) < 0.5;
		if (last && touches) last[1] = i;
		else found.push([i, i]);
	});
	return found;
}

/**
 * The corners of a line through a stretch of points, from the start of the first to the end of the last.
 *
 * @param smoke - The drawing.
 * @param stretch - The first and the last index.
 * @param value - The value at a point.
 * @returns Times and values, in time order.
 */
export function lineThrough(
	smoke: Smoke,
	stretch: readonly [number, number],
	value: (i: number) => number
): Spread[] {
	const [from, to] = stretch;
	const points = smoke.edges
		.slice(from, to + 1)
		.map(([start, end], k): Spread => [(start + end) / 2, value(from + k)]);
	return [
		[smoke.edges[from]?.[0] ?? 0, value(from)],
		...points,
		[smoke.edges[to]?.[1] ?? 0, value(to)]
	];
}
