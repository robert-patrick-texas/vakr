/**
 * The strip of figures over the graphs of a sum (UI-011, RATE-004, RATE-008; Appendix E.80 #2).
 *
 * It has the figures of the graphs that the section draws, and no others: a section with the errors alone
 * does not read the traffic for its strip.
 *
 * @packageDocumentation
 */
import type { GraphView } from '#lib/api/types.ts';
import { clock } from '#lib/charts/ping.ts';
import { epoch } from '#lib/charts/series.ts';
import { newestFigure, noFigure, type Fullest, type SumFigure } from '#lib/charts/sum-figures.ts';
import type { SummedUse } from '#lib/charts/sum-use.ts';
import type { SummedGraph, SummedSeries } from '#lib/charts/sums.ts';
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
 * The time of the figures that a failed refresh left on the page. They are current only in their own answer.
 *
 * @param of - The sum.
 * @param zone - The display zone.
 * @returns When the answer was made, such as `14:07`; empty while the refreshes work.
 */
function leftFrom(of: Summed, zone: string): string {
	const { sum, state } = of;
	if (!sum || state.kind !== 'ready' || state.stale === null) return '';
	const made = epoch(sum.generated_at);
	return clock(made, zone, made);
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
	const { reading, note } = sum?.available ? newestFigure(sum, metrics, zone) : noFigure(why);
	const left = leftFrom(of, zone);
	const stale = left !== '';
	return { name, reading: { ...reading, stale }, note: note || (stale ? `at ${left}` : '') };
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
	const { stale } = both.reading;
	const time = fullest?.time || leftFrom(traffic, zone);
	const flow = fullest?.metric === 'in_bps' ? 'inbound' : 'outbound';
	const one: SumFigure = fullest
		? {
				reading: { text: usePercent(fullest.percent), value: fullest.percent, reason: null, stale },
				note: `${nameOf(fullest.id)}, ${flow}${time && ` at ${time}`}`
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

/** What each graph counts, by the end of its metrics, and the words for an interface that it alone lacks. */
const COUNTS = [
	['_bps', 'traffic', 'No traffic was measured, so not in its sum'],
	['_pps', 'packets', 'No count of packets, so not in their sum'],
	['_errors', 'errors', 'No count of errors, so not in their sum'],
	['_discards', 'drops', 'No count of drops, so not in their sum']
] as const;

/** What the lines above the graphs say of the interfaces without a reading. */
export interface Lacking {
	/** The sums for the general lines: they name an interface only where every sum lacks it. */
	told: SummedSeries[];
	/** The interfaces that one graph lacks and another one has, each graph with its words. */
	apart: { words: string; ids: string[] }[];
}

/**
 * Tell an interface that no graph has from one that a graph has not: a port with traffic and no count of
 * packets is in the sum of the traffic. Each direction has a counter of its own, and a device may lack one of
 * the two (E.57 #3): the port is then in the sum of the other direction.
 *
 * @param series - The sums that are drawn.
 * @returns The lines. A graph that has nobody says so itself.
 */
export function lackingIn(series: readonly SummedSeries[]): Lacking {
	const [first, ...rest] = series.map((s) => s.sum.never);
	const never = (first ?? []).filter((id) => rest.every((other) => other.includes(id)));
	const apart = COUNTS.flatMap(([end, what, words]) => {
		const some = series.filter((s) => s.metric.endsWith(end) && s.sum.never.length < s.sum.of);
		const lacks = new Set(some.flatMap((s) => s.sum.never).filter((id) => !never.includes(id)));
		const inAll = (id: string) => some.every((s) => s.sum.never.includes(id));
		return [
			{ words, ids: [...lacks].filter(inAll) },
			{
				words: `No count of ${what} in one direction, so not in that sum`,
				ids: [...lacks].filter((id) => !inAll(id))
			}
		].filter(({ ids }) => ids.length > 0);
	});
	// The drops have a line of their own only: no count of them is no outage. What has a line of its own is no
	// longer asked for (`of`), so a sum that lacks all of the others still reads as one of nobody.
	const told = series
		.filter((s) => !s.metric.endsWith('_discards'))
		.map((s) => ({
			...s,
			sum: { ...s.sum, never, of: s.sum.of - s.sum.never.length + never.length }
		}));
	return { told, apart };
}
