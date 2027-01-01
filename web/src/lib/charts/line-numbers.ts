/**
 * A number on each line of a graph with many lines, the same as before its name in the key (UI-011, 12.6;
 * Appendix E.79 #13).
 *
 * Nobody can point at a name on a wall display or on paper, and without colour two solid lines look the same.
 * The numbers stand one after the other across the graph, each on a point of its own line, so that they don't
 * cover each other where the lines run close together.
 *
 * @example
 * ```ts
 * hooks: { draw: [numberHook([{ series: 1, number: 1 }, { series: 2, number: 2 }], palette)] }
 * ```
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';
import type { Palette } from './palette.ts';
import { backgroundOf, BEHIND_WORDS } from './picture-menu.ts';

/** A line and its number. */
export interface NumberedLine {
	/** Its index in the chart. */
	series: number;
	number: number;
}

/** A place on the canvas. */
export interface Spot {
	x: number;
	y: number;
}

/** How far apart two numbers stand, across or up, in sizes of their letters. */
const APART = 1.5;

/**
 * Choose the place of each number: the point of its line that is nearest to its share of the width and clear
 * of the numbers before it.
 *
 * @param lines - The points of each line, without its gaps.
 * @param plot - The left edge and the width of the drawing.
 * @param size - The size of the letters.
 * @returns A point of each line; null for a line without any.
 */
export function numberSpots(
	lines: readonly Spot[][],
	plot: Pick<uPlot.BBox, 'left' | 'width'>,
	size: number
): (Spot | null)[] {
	const taken: Spot[] = [];
	const clear = (a: Spot) =>
		taken.every((b) => Math.max(Math.abs(a.x - b.x), Math.abs(a.y - b.y)) >= APART * size);
	return lines.map((points, k) => {
		const wanted = plot.left + ((k + 0.5) / lines.length) * plot.width;
		const near = points.toSorted((a, b) => Math.abs(a.x - wanted) - Math.abs(b.x - wanted));
		const spot = near.find(clear) ?? near[0] ?? null;
		if (spot) taken.push(spot);
		return spot;
	});
}

/**
 * Find the points of a line on the canvas.
 *
 * @param u - The chart.
 * @param series - The line's index in the chart.
 * @returns The points that have a value and stand in the drawing.
 */
function pointsOf(u: uPlot, series: number): Spot[] {
	const { left, width } = u.bbox;
	const values = u.data[series] ?? [];
	return Array.from(u.data[0]).flatMap((t, i) => {
		const value = values[i];
		const x = u.valToPos(t, 'x', true);
		if (value == null || x < left || x > left + width) return [];
		return [{ x, y: u.valToPos(value, 'y', true) }];
	});
}

/**
 * Build the draw hook for the numbers. They have the size of the letters in the key, which a wall display has
 * larger, and get faint with their line (`key-point.ts`). A line that is switched off has none.
 *
 * @param lines - The lines; a single one needs no number.
 * @param palette - Colours.
 * @returns A `draw` hook.
 */
export function numberHook(lines: readonly NumberedLine[], palette: Palette): (u: uPlot) => void {
	return (u) => {
		if (lines.length < 2) return;
		const { ctx, bbox } = u;
		const key = getComputedStyle(u.root.querySelector('.u-legend') ?? u.root);
		const size = Math.round((parseFloat(key.fontSize) || 12) * devicePixelRatio);
		const spots = numberSpots(lines.map((l) => pointsOf(u, l.series)), bbox, size); // prettier-ignore
		ctx.save();
		ctx.font = `600 ${size}px ${key.fontFamily}`;
		ctx.textAlign = 'center';
		ctx.textBaseline = 'middle';
		lines.forEach(({ series, number }, k) => {
			const spot = spots[k];
			const line = u.series[series];
			if (!spot || !line || line.show === false) return;
			const wide = ctx.measureText(String(number)).width + size / 3;
			ctx.globalAlpha = BEHIND_WORDS * (line.alpha ?? 1);
			ctx.fillStyle = backgroundOf(u.root);
			// As high as a figure, so that it hides little of a line beside it.
			ctx.fillRect(spot.x - wide / 2, spot.y - size * 0.45, wide, size * 0.9);
			ctx.globalAlpha = line.alpha ?? 1;
			ctx.fillStyle = palette.words;
			ctx.fillText(String(number), spot.x, spot.y + size / 16); // figures stand above the middle
		});
		ctx.restore();
	};
}
