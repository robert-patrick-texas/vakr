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

import { measured, type Measure } from './letters.ts';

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
	anchor: 'start' | 'end' | 'middle';
	/** The mark's own x: the name may then stand at its other side, over it or under it. */
	at?: number;
	/** The whole name, where the text is a part of it. */
	whole?: string;
	/** Not in bold letters. */
	quiet?: boolean;
}

const LINE = 13;
/** Half the width of a mark. */
const MARK = 6;
/** How far over and under its mark's side a name stands, in the middle of it. */
const OVER = -14;
const UNDER = 14;
/** The left, the right, the top and the bottom of a name. */
type Box = [number, number, number, number];

/**
 * Work out the room that a name takes.
 *
 * @param label - The name.
 * @param wide - Measures it.
 * @returns Its box.
 */
function boxOf(label: Label, wide: Measure): Box {
	const { x, y, text, anchor, quiet } = label;
	const long = wide(text, !quiet);
	const left = x - (anchor === 'start' ? 0 : anchor === 'end' ? long : long / 2);
	return [left, left + long, y - LINE, y];
}

/**
 * List the places that a name may take, the best first.
 *
 * @param label - The name beside its mark.
 * @param width - The width of the drawing.
 * @param wide - Measures the name.
 * @returns Beside the mark; then at its other side, over it and under it.
 */
function placesOf(label: Label, width: number, wide: Measure): Label[] {
	const { x, y, anchor, at } = label;
	if (at === undefined) return [label];
	const half = wide(label.text, !label.quiet) / 2;
	// At an edge of the drawing the name moves inside it, and still stands over or under its mark.
	const middle = Math.max(half, Math.min(width - half, at));
	return [
		label,
		{ ...label, x: 2 * at - x, anchor: anchor === 'start' ? 'end' : 'start' },
		{ ...label, x: middle, y: y + OVER, anchor: 'middle' },
		{ ...label, x: middle, y: y + UNDER, anchor: 'middle' }
	];
}

/**
 * Keep the names that have room, in the order given, so the first ones win.
 *
 * A name that would cover a mark goes to the other side of its own, over it or under it. Where each place
 * covers one, it stays: a name counts more than a mark under it.
 *
 * @param labels - The names, the most important first.
 * @param width - The width of the drawing; a name that would leave it is left out.
 * @param marks - The marks of the drawing.
 * @param fixed - Words that stand there already, such as the names of the regions.
 * @param wide - Measures a name.
 * @returns Those that cover no other name.
 */
export function placeLabels(
	labels: readonly Label[],
	width: number,
	marks: readonly Spot[] = [],
	fixed: readonly Label[] = [],
	wide: Measure = measured
): Label[] {
	const box = (label: Label) => boxOf(label, wide);
	const taken: Box[] = fixed.map(box);
	const free = ([left, right, top, foot]: Box) =>
		left >= 0 &&
		right <= width &&
		!taken.some(([a, b, c, d]) => a < right && b > left && c < foot && d > top);
	const covers = ([left, right, top, foot]: Box) =>
		marks.some(
			([x, y]) => x + MARK > left && x - MARK < right && y + MARK > top && y - MARK < foot
		);
	return labels.flatMap((label): Label[] => {
		const fits = placesOf(label, width, wide).filter((l) => free(box(l)));
		const best = fits.find((l) => !covers(box(l))) ?? fits[0];
		if (!best) return [];
		taken.push(box(best));
		return [best];
	});
}
