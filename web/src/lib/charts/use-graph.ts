/**
 * The use of capacity, worked out from a traffic answer (Appendix E.63 #22; RATE-008, 12.6).
 *
 * The API's own use graph is the rate over today's capacity, for the whole window. The traffic answer
 * names that capacity, and the route for several interfaces gives traffic alone. So one read serves
 * both drawings, and both say the same.
 *
 * @packageDocumentation
 */
import type { GraphView, Series } from '#lib/api/types.ts';
import { threeDigits } from '#lib/format/units.ts';

const PERCENT = { base: '%', display: '%', divisor: 1 } as const;
const percentText = (value: number | null) => (value === null ? null : `${threeDigits(value)}%`);

/**
 * The capacity of an interface in one direction.
 *
 * @param view - Its traffic answer.
 * @param metric - Such as `in_bps`.
 * @returns Bits per second; null where none is known.
 */
export function capacityOf(view: GraphView | undefined, metric: string): number | null {
	const own = metric.startsWith('in_') ? 'capacity_in' : 'capacity_out';
	const found = view?.references.find((r) => r.kind === 'capacity' || r.kind === own)?.value ?? 0;
	return found > 0 ? found : null;
}

/**
 * Make a graph of the use from its series.
 *
 * @param view - The traffic that it comes from.
 * @param reason - Why there is no use, where no series has one.
 * @param series - The use in percent; none where no capacity is known.
 * @returns The graph, with a line at 100 percent.
 */
export function asUse<S extends Series>(
	view: GraphView,
	reason: string,
	series: S[]
): Omit<GraphView, 'series'> & { series: S[] } {
	const base = { ...view, kind: 'utilization', unit: { ...PERCENT }, series };
	if (!view.available) return base;
	if (series.length === 0) return { ...base, available: false, reason, references: [] };
	return { ...base, references: [{ kind: 'capacity', value: 100, label: '100%' }] };
}

/**
 * Turn a traffic graph into a graph of the use.
 *
 * @param view - The traffic answer.
 * @returns The use in percent of each direction's own capacity, with a line at 100 percent; not
 * available, with the reason, where no capacity is known.
 */
export function useGraph(view: GraphView): GraphView {
	if (!view.available) return { ...view, kind: 'utilization' };
	const known = view.series.filter((s) => capacityOf(view, s.metric) !== null);
	const use = known.map((s) => {
		const share = 100 / (capacityOf(view, s.metric) ?? 1);
		const part = (v: number | null | undefined) => (v == null ? null : v * share);
		return {
			...s,
			p95: s.p95
				? { ...s.p95, value: part(s.p95.value), text: percentText(part(s.p95.value)) }
				: null,
			points: s.points.map((p) => ({
				...p,
				value: part(p.value),
				low: part(p.low),
				high: part(p.high)
			}))
		};
	});
	return asUse(view, 'no capacity is known for this interface, so its use is not known', use);
}
