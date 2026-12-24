/**
 * The scale of a plot of latency, and where a mark stands on it (Appendix E.63 #15).
 *
 * Distance is latency, on a logarithmic scale from 1 ms: a line of 2 ms and one of 200 ms both have
 * room. The scale ends at 300 ms, and goes on to 1,000 or 3,000 ms only while a delay needs it.
 *
 * @example
 * ```ts
 * const scale = delayScale([2, 40]);
 * scale.share(300); // 1: the edge
 * ```
 *
 * @packageDocumentation
 */

const ENDS = [300, 1000, 3000] as const;
const LINES = [2, 5, 20, 80, 300, 1000, 3000] as const;

/** A scale of delays. */
export interface DelayScale {
	/** The delay at the edge, in milliseconds. */
	end: number;
	/** The delays that have a line of their own. */
	lines: number[];
	/** From 0 at 1 ms or less to 1 at the edge. */
	share: (ms: number) => number;
}

/**
 * Choose the scale for some delays.
 *
 * @param delays - Every delay that the plot draws, in milliseconds.
 * @returns The scale.
 */
export function delayScale(delays: readonly number[]): DelayScale {
	const highest = Math.max(0, ...delays);
	const end = ENDS.find((e) => highest <= e) ?? 3000;
	const share = (ms: number) => Math.log(Math.min(end, Math.max(1, ms))) / Math.log(end);
	return { end, lines: LINES.filter((l) => l <= end), share };
}

/** A point of a drawing. */
export type Spot = readonly [x: number, y: number];

/**
 * A point at a distance and an angle from a centre.
 *
 * @param centre - The centre, both ways.
 * @param distance - From the centre.
 * @param angle - Radians, clockwise from the top.
 * @param aside - Moved sideways by this much.
 * @returns The point.
 */
export function polar(centre: number, distance: number, angle: number, aside = 0): Spot {
	return [
		centre + distance * Math.sin(angle) + aside * Math.cos(angle),
		centre - distance * Math.cos(angle) + aside * Math.sin(angle)
	];
}

/**
 * Write a number for an SVG attribute.
 *
 * @param points - Points of a line.
 * @returns Such as `10.0,20.5 30.0,40.0`.
 */
export function pointsText(points: readonly Spot[]): string {
	return points.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' ');
}

/** A name beside a mark. */
export interface Label {
	/** The mark's own key. */
	key: string;
	x: number;
	y: number;
	text: string;
	/** Which end of the text stands at the mark. */
	anchor: 'start' | 'end';
}

const LETTER = 6.6;
const LINE = 13;

/**
 * Keep the names that have room, in the order given, so the first ones win.
 *
 * @param labels - The names, the most important first.
 * @param width - The width of the drawing; a name that would leave it is left out.
 * @returns Those that cover no other one.
 */
export function placeLabels(labels: readonly Label[], width: number): Label[] {
	const taken: [number, number, number, number][] = [];
	return labels.filter(({ x, y, text, anchor }) => {
		const long = text.length * LETTER;
		const left = anchor === 'start' ? x : x - long;
		if (left < 0 || left + long > width) return false;
		const box = [left, left + long, y - LINE, y] as [number, number, number, number];
		if (taken.some(([a, b, c, d]) => a < box[1] && b > box[0] && c < box[3] && d > box[2]))
			return false;
		taken.push(box);
		return true;
	});
}
