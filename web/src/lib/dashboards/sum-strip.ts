/**
 * The strip of figures over the graphs of a sum (UI-011, RATE-004, RATE-008; Appendix E.80 #2).
 *
 * It has the figures of the graphs that the section draws, and no others: a section with the errors alone
 * does not read the traffic for its strip.
 *
 * @packageDocumentation
 */
import type { GraphView } from '#lib/api/types.ts';
import { newestFigure, noFigure, type Fullest, type SumFigure } from '#lib/charts/sum-figures.ts';
import type { SummedUse } from '#lib/charts/sum-use.ts';
import type { SummedGraph } from '#lib/charts/sums.ts';
import type { Figure } from '#lib/components/FigureStrip.svelte';
import { usePercent } from '#lib/format/units.ts';
import { noteOf, type PageState } from '#lib/state/page-state.ts';

/** One sum, for the strip. */
export interface Summed {
	/** Null until every answer is there. */
	sum: SummedGraph | null;
	state: PageState<GraphView[]>;
}

/** The sum of the traffic, with what comes from it. */
export interface Traffic extends Summed {
	use: SummedUse | null;
	fullest: Fullest | null;
}

/**
 * Say a figure, or why there is none.
 *
 * @param of - The sum.
 * @param name - Names the figure.
 * @param metrics - Such as `['in_bps']`.
 * @param zone - The display zone.
 * @returns The figure.
 */
function say(of: Summed, name: string, metrics: string[], zone: string): Figure {
	const { sum, state } = of;
	const why = noteOf(state, () => (sum ? (sum.reason ?? 'not measured') : 'nothing is ticked'));
	return { name, ...(sum?.available ? newestFigure(sum, metrics, zone) : noFigure(why)) };
}

/**
 * The figures of the traffic: each direction, the use, and the fullest interface.
 *
 * @param traffic - The sum of the traffic.
 * @param nameOf - Names an interface.
 * @param zone - The display zone.
 * @returns Four figures.
 */
export function trafficFigures(
	traffic: Traffic,
	nameOf: (id: string) => string,
	zone: string
): Figure[] {
	const { use, fullest, state } = traffic;
	const both = say({ sum: use, state }, 'Use in / out', ['in_bps', 'out_bps'], zone);
	const one: SumFigure = fullest
		? {
				reading: { text: usePercent(fullest.percent), value: fullest.percent, reason: null, stale: false },
				note: `${nameOf(fullest.id)}, ${fullest.metric === 'in_bps' ? 'inbound' : 'outbound'}`
			}
		: noFigure(both.reading.reason ?? 'no capacity is known'); // prettier-ignore
	return [
		say(traffic, 'In', ['in_bps'], zone),
		say(traffic, 'Out', ['out_bps'], zone),
		both,
		{ name: 'Fullest', ...one }
	];
}

/**
 * The figures of the errors, with the dropped packets.
 *
 * @param errors - The sum of the errors.
 * @param zone - The display zone.
 * @returns Two figures.
 */
export function errorFigures(errors: Summed, zone: string): Figure[] {
	return [
		say(errors, 'Errors in / out', ['in_errors', 'out_errors'], zone),
		say(errors, 'Drops in / out', ['in_discards', 'out_discards'], zone)
	];
}

/**
 * The figure of the packets.
 *
 * @param packets - The sum of the packets.
 * @param zone - The display zone.
 * @returns One figure.
 */
export function packetFigures(packets: Summed, zone: string): Figure[] {
	return [say(packets, 'Packets in / out', ['in_pps', 'out_pps'], zone)];
}

/**
 * Find the interfaces whose device has no count of dropped packets, though their errors were read.
 *
 * @param errors - The sum of the errors; null until it is there.
 * @returns Their UUIDs: they are not in the sum of the drops.
 */
export function uncounted(errors: SummedGraph | null): string[] {
	const lacks = (drops: boolean) => {
		const series = errors?.series.filter((s) => s.metric.endsWith('_discards') === drops) ?? [];
		const [first, ...rest] = series.map((s) => s.sum.never);
		return (first ?? []).filter((id) => rest.every((never) => never.includes(id)));
	};
	const absent = lacks(false);
	return lacks(true).filter((id) => !absent.includes(id));
}
