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
 * The capacity of one direction, as a traffic answer names it.
 *
 * @param view - The traffic answer.
 * @param metric - Such as `in_bps`.
 * @returns Bits per second; null where none is known.
 */
export function capacityOf(view: GraphView | undefined, metric: string): number | null {
	const own = metric.startsWith('in_') ? 'capacity_in' : 'capacity_out';
	const line = view?.references.find((r) => r.kind === 'capacity' || r.kind === own);
	return line && line.value > 0 ? line.value : null;
}

/** What makes a graph of the use: its kind, its unit, and the line at 100 percent. */
export const USE_FRAME = {
	kind: 'utilization',
	unit: PERCENT,
	references: [{ kind: 'capacity', value: 100, label: '100%' }]
};

/**
 * Turn a traffic graph into a graph of the use.
 *
 * @param view - The traffic answer.
 * @returns The use in percent of each direction's own capacity, with a line at 100 percent; not
 * available, with the reason, where no capacity is known.
 */
export function useGraph(view: GraphView): GraphView {
	if (!view.available) return { ...view, kind: 'utilization' };
	const capacity = (s: Series) => capacityOf(view, s.metric);
	const known = view.series.filter((s) => capacity(s) !== null);
	if (known.length === 0) {
		return {
			...view,
			...USE_FRAME,
			available: false,
			reason: 'no capacity is known for this interface, so its use is not known',
			series: [],
			references: []
		};
	}
	return {
		...view,
		...USE_FRAME,
		series: known.map((s) => {
			const share = 100 / (capacity(s) ?? 1);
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
		})
	};
}
