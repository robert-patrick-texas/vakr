/**
 * Stacked bands: what several circuits carry together, one on the other (Appendix E.63 #23, E.78; RATE-004,
 * UI-010). The section of that name has up to four of them, and a sum has up to twelve.
 *
 * The first circuit is at the bottom. The sum is that of `sums.ts`, with its one rule: at a moment when
 * a circuit was not measured, its band goes, those above it move down, and the sum is "at least". The
 * stack has a gap only where none was measured. A circuit without any reading in the window is left
 * out, and the page says so.
 *
 * @packageDocumentation
 */
import { oldTime } from './newest.ts';
import { oneCollector, type Part } from './sum-steps.ts';
import { totalOf, unitFor, type SummedSeries } from './sums.ts';

/** Which traffic a stack counts. */
export type Flow = 'in' | 'out' | 'both';

/** The words of each flow. */
export const FLOW_WORDS: Record<Flow, string> = {
	in: 'Inbound',
	out: 'Outbound',
	both: 'Inbound and outbound'
};

/** The metrics that each flow adds up. */
const METRICS: Record<Flow, string[]> = {
	in: ['in_bps'],
	out: ['out_bps'],
	both: ['in_bps', 'out_bps']
};

/** One circuit of a stack. */
export interface Circuit extends Part {
	name: string;
}

/** The columns of a stack, in bits per second. */
export interface Stack {
	xs: number[];
	/** The circuits in the stack, from the bottom up. */
	circuits: Circuit[];
	/** What each one carried; null where it was not measured. */
	own: (number | null)[][];
	/**
	 * The upper edge of each one: its own and all below it. One that was not measured has the edge of the
	 * one below it, so its band has no height; null where none was measured.
	 */
	tops: (number | null)[][];
	/** The highest sum. */
	highest: number;
	/** The sum, with what it lacks; null when no circuit has a graph. */
	total: SummedSeries | null;
}

/**
 * Put circuits on each other.
 *
 * @param circuits - The circuits, the lowest first.
 * @param flow - Which traffic.
 * @returns The stack; circuits without any reading are left out.
 */
export function stackOf(circuits: readonly Circuit[], flow: Flow): Stack {
	const same = oneCollector(circuits);
	const total = totalOf(same, METRICS[flow]);
	if (!total) return { xs: [], circuits: [], own: [], tops: [], highest: 0, total: null };
	const { steps, series } = total;
	const below = new Array<number>(steps.xs.length).fill(0);
	const tops = steps.own.map((column) =>
		column.map((value, i) => {
			below[i] = (below[i] ?? 0) + (value ?? 0);
			return series.points[i]?.value == null ? null : below[i];
		})
	);
	return {
		...{ xs: steps.xs, own: steps.own, tops, total: series },
		circuits: same.filter(({ id }) => steps.ids.includes(id)),
		highest: Math.max(0, ...below)
	};
}

/**
 * The time of the newest sum, when it is not the current one (E.58 #19).
 *
 * @param stack - The stack.
 * @param now - When the answer was made (UTC ISO 8601).
 * @param zone - The display zone.
 * @returns Such as `17:14`; nothing while a circuit has a value of its last poll.
 */
export function stackTime(stack: Stack, now: string, zone: string): string {
	return stack.total ? oldTime(stack.total, now, zone) : '';
}

/**
 * Find the newest sum.
 *
 * @param stack - The stack.
 * @returns Its index on the time axis; -1 without any.
 */
export function newestSum(stack: Stack): number {
	return stack.total?.points.findLastIndex((p) => p.value !== null) ?? -1;
}

/** A unit for a scale of rates. */
export interface RateUnit {
	display: string;
	divisor: number;
}

/**
 * The unit in which a highest rate reads well.
 *
 * @param highest - Bits per second.
 * @returns Such as `{ display: 'Mbit/s', divisor: 1e6 }`.
 */
export function rateUnit(highest: number): RateUnit {
	return unitFor('bit/s', highest);
}
