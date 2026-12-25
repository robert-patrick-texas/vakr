/**
 * Stacked bands: what one to four circuits carry together (Appendix E.63 #23; RATE-004, UI-010).
 *
 * The first circuit is at the bottom. At a moment when one of them was not measured there is no sum,
 * so the whole stack has a gap: a sum without it would read as less traffic. A circuit without any
 * reading in the window is left out, and the page says so.
 *
 * @packageDocumentation
 */
import type { GraphView } from '#lib/api/types.ts';
import { oldTime, sharedTime } from './newest.ts';
import { clock } from './ping.ts';
import { epoch } from './series.ts';

/** Which traffic a stack counts. */
export type Flow = 'in' | 'out' | 'both';

/** The words of each flow. */
export const FLOW_WORDS: Record<Flow, string> = {
	in: 'Inbound',
	out: 'Outbound',
	both: 'Inbound and outbound'
};

/** One circuit of a stack. */
export interface Circuit {
	id: string;
	name: string;
	view: GraphView | undefined;
}

/** The columns of a stack, in bits per second. */
export interface Stack {
	xs: number[];
	/** The circuits in the stack, from the bottom up. */
	circuits: Circuit[];
	/** What each one carried. */
	own: (number | null)[][];
	/** The upper edge of each one: its own and all below it. */
	tops: (number | null)[][];
	/** The highest sum. */
	highest: number;
	/** Stretches without a sum, because one of them was not measured, in Unix seconds. */
	gaps: [number, number][];
}

/**
 * What a circuit carried at each time of its graph.
 *
 * @param view - Its traffic.
 * @param flow - The direction, or both.
 * @returns Unix seconds to bits per second; null where a direction that counts was not measured.
 */
function carried(view: GraphView | undefined, flow: Flow): Map<number, number | null> {
	const metrics = flow === 'both' ? ['in_bps', 'out_bps'] : [`${flow}_bps`];
	const sides = metrics.map((metric) => {
		const series = view?.series.find((s) => s.metric === metric);
		return new Map((series?.points ?? []).map((p) => [epoch(p.t), p.value]));
	});
	const [first = new Map<number, number | null>(), second] = sides;
	if (!second) return first;
	const sum = new Map<number, number | null>();
	for (const [t, a] of first) {
		const b = second.get(t);
		if (b === undefined) continue;
		sum.set(t, a === null || b === null ? null : a + b);
	}
	return sum;
}

/**
 * Tell whether a circuit has a reading in the window.
 *
 * @param view - Its traffic.
 * @returns False when nothing was measured, in either direction.
 */
export function isMeasured(view: GraphView | undefined): boolean {
	return (view?.series ?? []).some((s) => s.points.some((p) => p.value !== null));
}

/**
 * Put circuits on each other.
 *
 * Only the times at which each circuit has a poll count: two that are polled at different
 * intervals share those of the longer one.
 *
 * @param circuits - The circuits, the lowest first.
 * @param flow - Which traffic.
 * @param span - The window, in Unix seconds.
 * @returns The stack; circuits without any reading are left out.
 */
export function stackOf(
	circuits: readonly Circuit[],
	flow: Flow,
	span: readonly [number, number]
): Stack {
	const inside = circuits.filter(({ view }) => isMeasured(view));
	const values = inside.map(({ view }) => carried(view, flow));
	const xs = [...(values[0]?.keys() ?? [])]
		.filter((t) => values.every((v) => v.has(t)))
		.sort((a, b) => a - b);
	const own = values.map((v) => xs.map((t) => v.get(t) ?? null));
	const whole = xs.map((_, i) => own.every((column) => column[i] !== null));
	const below = new Array<number>(xs.length).fill(0);
	const tops = own.map((column) =>
		column.map((value, i) => {
			if (!whole[i] || value === null) return null;
			below[i] = (below[i] ?? 0) + value;
			return below[i] ?? null;
		})
	);
	const gaps = gapsOf(xs, whole, span);
	return { xs, circuits: inside, own, tops, highest: Math.max(0, ...below), gaps };
}

/**
 * Find the stretches of the window that have no sum.
 *
 * @param xs - The times at which each circuit has a poll.
 * @param whole - Whether each of them was measured there.
 * @param span - The window.
 * @returns Stretches; a step at an edge of the window, where no poll was due yet, is none.
 */
function gapsOf(
	xs: readonly number[],
	whole: readonly boolean[],
	span: readonly [number, number]
): [number, number][] {
	const steps = xs.slice(1).map((x, i) => x - (xs[i] ?? x));
	const step = [...steps].sort((a, b) => a - b)[steps.length >> 1] ?? 0;
	const known = xs.filter((_, i) => whole[i]);
	const edges = [span[0], ...known, span[1]];
	return edges
		.slice(1)
		.map((x, i): [number, number] => [edges[i] ?? x, x])
		.filter(([from, to]) => to - from > step * 2.5);
}

/**
 * The time of the newest sum, when it is not the current one (E.58 #19).
 *
 * @param stack - The stack.
 * @param now - When the answer was made (UTC ISO 8601).
 * @param zone - The display zone.
 * @returns Such as `17:14`; nothing while each circuit has a value of its last poll.
 */
export function stackTime(stack: Stack, now: string, zone: string): string {
	const series = stack.circuits.flatMap(({ view }) => view?.series ?? []);
	if (series.every((s) => oldTime(s, now, zone) === '')) return '';
	const last = stack.xs[newestSum(stack)];
	return sharedTime(series, now, zone) || (last === undefined ? '' : clock(last, zone, epoch(now)));
}

/**
 * Find the newest sum.
 *
 * @param stack - The stack.
 * @returns Its index on the time axis; -1 without any.
 */
export function newestSum(stack: Stack): number {
	return (stack.tops.at(-1) ?? []).findLastIndex((v) => v !== null);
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
	if (highest >= 1e9) return { display: 'Gbit/s', divisor: 1e9 };
	if (highest >= 1e6) return { display: 'Mbit/s', divisor: 1e6 };
	if (highest >= 1e3) return { display: 'kbit/s', divisor: 1e3 };
	return { display: 'bit/s', divisor: 1 };
}
