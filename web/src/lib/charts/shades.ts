/**
 * The delay as steps of colour: one row of cells for each collector (Appendix E.58 #6).
 *
 * The scale runs from the lowest to the highest median in the window, over all collectors, so
 * two rows compare. It is a way to draw and no judgement: it does not say what is usual.
 *
 * @packageDocumentation
 */
import { stepOf } from './ping.ts';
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
	/** Polls were made here and none was answered. With no value and false, nothing was measured. */
	unanswered: boolean;
}

/** One poll, or one bucket of polls. */
interface Sample {
	at: number;
	/** Probes were sent. */
	polled: boolean;
	/** In the display unit; null when nothing answered or nothing was measured. */
	median: number | null;
}

/**
 * What the samples of one cell come to.
 *
 * @param samples - The samples; none for a cell that nothing speaks for.
 * @returns The mean of the medians, and whether there were polls that nobody answered.
 */
function summed(samples: readonly Sample[]): Pick<Cell, 'value' | 'unanswered'> {
	const medians = samples.flatMap((s) => (s.median === null ? [] : [s.median]));
	if (medians.length > 0)
		return { value: medians.reduce((a, b) => a + b, 0) / medians.length, unanswered: false };
	// The loss tells a poll that nothing answered from a poll that was never made.
	return { value: null, unanswered: samples.some((s) => s.polled) };
}

/**
 * Divide the window into cells and give each the mean of its medians.
 *
 * A cell and a poll seldom start together, so a cell may hold no sample though none is missing.
 * The sample before it speaks for it then, as it does on the ping strip, until the next one is
 * overdue.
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
	const medians = new Map(position.median.points.map((p) => [epoch(p.t), p.value]));
	const samples = position.loss.points.map((p): Sample => {
		const at = epoch(p.t);
		const median = medians.get(at) ?? null;
		return { at, polled: p.value !== null, median: median === null ? null : median / rtt.divisor };
	});
	const overdue = stepOf(position.loss) * 1.5;
	const count = Math.max(1, Math.min(MAX_CELLS, samples.length));
	const width = (span[1] - span[0]) / count;
	return Array.from({ length: count }, (_, i): Cell => {
		const [start, end] = [span[0] + i * width, span[0] + (i + 1) * width];
		const inside = samples.filter((s) => s.at >= start && s.at < end);
		const before = samples.findLast((s) => s.at < start && start - s.at < overdue);
		// The window starts between two polls, so the first one speaks for the moments before it.
		const first = samples.find((s) => s.at >= end && s.at - span[0] < overdue);
		const near = before ?? first;
		return { start, end, ...summed(inside.length > 0 || !near ? inside : [near]) };
	});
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
