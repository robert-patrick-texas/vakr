/**
 * The use of the capacity of several interfaces together (Appendix E.80 #3; RATE-008, 12.6).
 *
 * At each step it is the measured traffic over the capacity of the same interfaces. With one circuit down
 * that is the use of what is left, so it is never "at least". An interface without a capacity counts on
 * neither side, and `noCapacity` names it.
 *
 * @packageDocumentation
 */
import { stepsOf, type Part } from './sum-steps.ts';
import { sumOf, type SummedGraph, type SummedSeries } from './sums.ts';
import { USE_FRAME, capacityOf } from './use-graph.ts';

/** The use of several interfaces. */
export interface SummedUse extends SummedGraph {
	/** The interfaces that were measured, but have no capacity in a direction. */
	noCapacity: string[];
}

/**
 * Work out the use of several interfaces together from their traffic.
 *
 * @param parts - The interfaces with their traffic graphs, as `sumOf` takes them.
 * @returns The use in percent, with a line at 100 percent; not available, with the reason, where no
 * capacity is known; null while no interface has an answer.
 */
export function useOfSum(parts: readonly Part[]): SummedUse | null {
	const traffic = sumOf(parts);
	if (!traffic) return null;
	const lacking = (metric: string) =>
		parts.filter(({ view }) => capacityOf(view, metric) === null).map(({ id }) => id);
	const series = traffic.series.flatMap(({ metric }): SummedSeries[] => {
		const without = lacking(metric);
		const known = parts.filter(({ id }) => !without.includes(id));
		const sum = sumOf(known)?.series.find((s) => s.metric === metric);
		if (!sum) return [];
		const steps = stepsOf(known, [metric]);
		const views = new Map(known.map(({ id, view }) => [id, view]));
		const room = steps.ids.map((id) => capacityOf(views.get(id), metric) ?? 0);
		const points = sum.points.map((p, i) => {
			const able = room.reduce((n, c, k) => (steps.own[k]?.[i] == null ? n : n + c), 0);
			return { ...p, value: p.value === null ? null : (100 * p.value) / able };
		});
		const never = [...sum.sum.never, ...without];
		return [{ ...sum, points, sum: { ...sum.sum, of: parts.length, never } }];
	});
	const never = new Set(traffic.series.flatMap((s) => s.sum.never));
	const without = new Set(traffic.series.flatMap((s) => lacking(s.metric)));
	const noCapacity = [...without].filter((id) => !never.has(id));
	if (traffic.available && series.length === 0) {
		const reason = 'none of these interfaces has a known capacity';
		return {
			...traffic,
			...USE_FRAME,
			available: false,
			reason,
			series,
			references: [],
			noCapacity
		};
	}
	return { ...traffic, ...USE_FRAME, series, noCapacity };
}
