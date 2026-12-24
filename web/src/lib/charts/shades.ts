/**
 * The delay as steps of colour: one row of cells for each collector (Appendix E.58 #6).
 *
 * The scale runs from the lowest to the highest median in the window, over all collectors, so
 * two rows compare. It is a way to draw and no judgement: it does not say what is usual.
 *
 * @packageDocumentation
 */
import { epoch } from './series.ts';
import type { PositionLatency, Unit } from '#lib/api/types.ts';

/** Steps of colour (Appendix E.58). */
export const SHADES = 5;
/** Most cells in a row: each stays wide enough to see and to point at. */
export const MAX_CELLS = 144;

/** One cell. */
export interface Cell {
	/** Unix seconds. */
	start: number;
	end: number;
	/** The mean of its medians in the display unit; null with none. */
	value: number | null;
}

/**
 * Divide the window into cells and give each the mean of its medians.
 *
 * @param position - The collector's entry.
 * @param rtt - The RTT unit.
 * @param span - The window, in Unix seconds.
 * @returns The cells in time order; at most `MAX_CELLS`, and never more than there are points.
 */
export function delayCells(
	position: PositionLatency,
	rtt: Unit,
	span: readonly [number, number]
): Cell[] {
	const points = position.median.points;
	const count = Math.max(1, Math.min(MAX_CELLS, points.length));
	const width = (span[1] - span[0]) / count;
	const sums = Array.from({ length: count }, () => ({ sum: 0, n: 0 }));
	for (const p of points) {
		const cell = sums[Math.min(count - 1, Math.floor((epoch(p.t) - span[0]) / width))];
		if (p.value === null || !cell) continue;
		cell.sum += p.value / rtt.divisor;
		cell.n += 1;
	}
	return sums.map(({ sum, n }, i) => ({
		start: span[0] + i * width,
		end: span[0] + (i + 1) * width,
		value: n === 0 ? null : sum / n
	}));
}

/**
 * The ends of the scale.
 *
 * @param rows - Every row's cells.
 * @returns Lowest and highest value; null when no cell has one.
 */
export function shadeScale(rows: readonly Cell[][]): [number, number] | null {
	const values = rows.flat().flatMap((c) => (c.value === null ? [] : [c.value]));
	if (values.length === 0) return null;
	return [Math.min(...values), Math.max(...values)];
}

/**
 * The step of a value.
 *
 * @param value - The value.
 * @param scale - The ends of the scale.
 * @returns 1 (lowest) to `SHADES` (highest).
 */
export function shadeOf(value: number, scale: readonly [number, number]): number {
	const width = scale[1] - scale[0];
	if (width <= 0) return 1;
	return Math.min(SHADES, 1 + Math.floor(((value - scale[0]) / width) * SHADES));
}
