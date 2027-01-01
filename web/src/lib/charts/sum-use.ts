/**
 * The use of the capacity of several interfaces together (Appendix E.78; RATE-008, 12.6).
 *
 * At each step it is the measured traffic over the capacity of the same interfaces, for as long as each was
 * measured. With one circuit down that is the use of what is left. So it is never "at least": the key says "82% (3 of 4)" alone. An
 * interface without a capacity is not in it, and `noCapacity` names it.
 *
 * @packageDocumentation
 */
import { oneEach } from './one-each.ts';
import type { Part } from './sum-steps.ts';
import { totalOf, type SummedGraph, type SummedSeries } from './sums.ts';
import { asUse, capacityOf } from './use-graph.ts';

/** The use of several interfaces. */
export interface SummedUse extends SummedGraph {
	/** The interfaces that were measured, but have no capacity in a direction. */
	noCapacity: string[];
}

/**
 * The use of one direction.
 *
 * @param parts - The interfaces, each with one series of a metric.
 * @param metric - Such as `in_bps`.
 * @returns The series; null when none has a capacity.
 */
function useOf(parts: readonly Part[], metric: string): SummedSeries | null {
	const known = parts.filter(({ view }) => capacityOf(view, metric) !== null);
	const total = totalOf(known, [metric]);
	if (!total) return null;
	const { steps, series } = total;
	const views = new Map(known.map(({ id, view }) => [id, view]));
	const capacities = steps.ids.map((id) => capacityOf(views.get(id), metric) ?? 0);
	const without = parts.filter((part) => !known.includes(part)).map(({ id }) => id);
	const { sum } = series;
	return {
		...series,
		points: series.points.map((p, i) => {
			const capacity = capacities.reduce((n, c, k) => n + c * (steps.share[k]?.[i] ?? 0), 0);
			return { ...p, value: p.value === null ? null : (100 * p.value) / capacity };
		}),
		sum: { ...sum, of: parts.length, never: [...sum.never, ...without], share: true }
	};
}

/**
 * Work out the use of several interfaces together from their traffic.
 *
 * @param parts - The interfaces with their traffic graphs, as `sumOf` takes them.
 * @param traffic - The sum of them, which the page draws too (`sumOf`).
 * @returns The use in percent, with a line at 100 percent; not available, with the reason, where no
 * capacity is known; null while no interface has an answer.
 */
export function useOfSum(parts: readonly Part[], traffic: SummedGraph | null): SummedUse | null {
	if (!traffic) return null;
	const same = oneEach(parts);
	const metrics = traffic.series.map((s) => s.metric);
	const never = new Set(traffic.series.flatMap((s) => s.sum.never));
	const noCapacity = same
		.filter(({ id, view }) => !never.has(id) && metrics.some((m) => capacityOf(view, m) === null))
		.map(({ id }) => id);
	const series = metrics.flatMap((metric) => useOf(same, metric) ?? []);
	return { ...asUse(traffic, 'none of these interfaces has a known capacity', series), noCapacity };
}
