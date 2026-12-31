/**
 * The newest values of a sum, for the strip of figures over its graphs (RATE-004, UI-010; Appendix
 * E.80 #2).
 *
 * They come from the graphs' own answers, so they follow the ticks, the collector and the range, and ask
 * for nothing. A sum that lacks an interface says "at least", and how many it has.
 *
 * @packageDocumentation
 */
import type { Reading } from '#lib/api/types.ts';
import { oldTime } from './newest.ts';
import { epoch, formatValue, unitOf } from './series.ts';
import { stepsOf, type Part } from './sum-steps.ts';
import { sumText } from './sum-words.ts';
import { unitFor, type SummedGraph } from './sums.ts';
import { capacityOf } from './use-graph.ts';

/** A value, and the line under it. */
export interface SumFigure {
	reading: Pick<Reading, 'text' | 'value' | 'reason' | 'stale'>;
	note: string;
}

/**
 * A figure without a value.
 *
 * @param reason - Why there is none.
 * @returns The figure.
 */
export function noFigure(reason: string): SumFigure {
	return { reading: { text: '—', value: null, reason, stale: false }, note: '' };
}

/**
 * Say the newest values of one or two series: inbound first, then outbound.
 *
 * @param view - The graph of the sum, or of its use.
 * @param metrics - Such as `['in_errors', 'out_errors']`.
 * @param zone - The display zone.
 * @returns Such as `at least 3.20 Gbit/s (3 of 4)`, with the time of an old value under it. The use of a
 * sum is never "at least": it is that of the interfaces that were measured.
 */
export function newestFigure(
	view: SummedGraph,
	metrics: readonly string[],
	zone: string
): SumFigure {
	const found = metrics.flatMap((metric) => view.series.find((s) => s.metric === metric) ?? []);
	const each = found.map((s) => {
		const at = s.points.findLastIndex((p) => p.value !== null);
		return { s, at, value: s.points[at]?.value ?? null };
	});
	const known = each.filter((e) => e.value !== null);
	const [first] = known;
	if (!first) return noFigure('no value in this window');
	// The unit of these values, not that of the highest one in the window: "70.0 Mbit/s", not "0.070 Gbit/s".
	const highest = Math.max(...known.map(({ value }) => value ?? 0));
	const unit = first.s.unit ? unitOf(first.s, view.unit) : unitFor(view.unit.base, highest);
	const numbers = each.map(({ value }) =>
		formatValue(value === null ? null : value / unit.divisor, '').trim()
	);
	// Both directions have one set of words: those of the one that lacks more.
	const whole = ({ s, at }: (typeof known)[0]) => s.sum.measured[at] ?? 0;
	const { s, at } = known.reduce((a, b) => (whole(b) < whole(a) ? b : a), first);
	const time = epoch(s.points[at]?.t ?? view.generated_at);
	const times = known.map(({ s }) => oldTime(s, view.generated_at, zone)).filter(Boolean);
	return {
		reading: {
			text: sumText(s.sum, time, `${numbers.join(' / ')} ${unit.display}`),
			value: first.value,
			reason: null,
			stale: false
		},
		note: times.length > 0 ? `at ${[...new Set(times)].join(' and ')}` : ''
	};
}

/** The fullest interface of a sum. */
export interface Fullest {
	id: string;
	/** The fuller direction, such as `in_bps`. */
	metric: string;
	/** Percent of its own capacity. */
	percent: number;
	/** When it was measured, such as `10:09`; empty for a current value (`oldTime`). */
	time: string;
}

/**
 * Find the interface that is nearest to its own capacity, in the newest step with a reading. One that was
 * measured for a part of that step counts with its mean there, as its own graph has it.
 *
 * @param parts - The interfaces with their traffic.
 * @param zone - The display zone.
 * @returns The interface; null where no capacity is known, or nothing was measured.
 */
export function fullestOf(parts: readonly Part[], zone: string): Fullest | null {
	const all = ['in_bps', 'out_bps'].flatMap((metric) => {
		const { xs, ids, own, share } = stepsOf(parts, [metric]);
		const last = xs.findLastIndex((_, i) => own.some((column) => column[i] != null));
		return ids.flatMap((id, k): Fullest[] => {
			const value = own[k]?.[last] ?? null;
			const part = share[k]?.[last] ?? 0;
			const view = parts.find((p) => p.id === id)?.view;
			const series = view?.series.find((s) => s.metric === metric);
			const capacity = capacityOf(view, metric);
			if (value === null || part === 0 || capacity === null || !view || !series) return [];
			const time = oldTime(series, view.generated_at, zone);
			return [{ id, metric, percent: (100 * value) / part / capacity, time }];
		});
	});
	return all.sort((a, b) => b.percent - a.percent)[0] ?? null;
}
