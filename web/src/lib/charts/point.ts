/**
 * What a graph says at one moment, in the words of a graph card (UI-016, UI-010).
 *
 * A card's numbers follow the pointer and the slider. The rates read as the
 * latest reading does (`12.3 Mb/s`), so the two compare at a glance. Errors
 * do not: the latest reading counts them since the sample before, and a
 * graph has errors per second, so the card labels the two apart. A moment
 * with no valid value stays `—` with the reason, never 0 (invariant 1).
 *
 * @example
 * ```ts
 * ratesAt(traffic.series, 1797000000); // { in: { text: '12.3 Mb/s', … }, out: … }
 * ```
 *
 * @packageDocumentation
 */
import type { GraphView, Reading, Series } from '#lib/api/types.ts';
import { bitRate } from '#lib/format/units.ts';
import { epoch } from './series.ts';

const DASH = '—';
const GAP = 'no data at this time';

/**
 * Find a metric's value at one moment of a graph.
 *
 * With two positions, each has points at its own times. The position that has
 * a point at this moment gives the value.
 *
 * @param series - The graph's series.
 * @param metric - Such as `in_bps`.
 * @param at - The moment, in Unix seconds, as a point of the graph has it.
 * @returns The value in the base unit; null where there is none.
 */
export function valueAt(series: readonly Series[], metric: string, at: number): number | null {
	for (const s of series) {
		if (s.metric !== metric) continue;
		const point = s.points.find((p) => epoch(p.t) === at);
		if (point) return point.value;
	}
	return null;
}

/**
 * Word a value that may be missing.
 *
 * @param value - The value.
 * @param text - Words for a value that is there.
 * @returns The reading; `—` and the reason when there is no value.
 */
function reading(value: number | null, text: (v: number) => string): Reading {
	if (value === null) return { text: DASH, value: null, reason: GAP, stale: false };
	return { text: text(value), value, reason: null, stale: false };
}

/**
 * Word the traffic of both directions at one moment.
 *
 * @param series - The series of a traffic graph.
 * @param at - The moment, in Unix seconds.
 * @returns The inbound and the outbound rate.
 */
export function ratesAt(series: readonly Series[], at: number): { in: Reading; out: Reading } {
	const rate = (v: number) => (v === 0 ? '0 b/s' : bitRate(v));
	return {
		in: reading(valueAt(series, 'in_bps', at), rate),
		out: reading(valueAt(series, 'out_bps', at), rate)
	};
}

/**
 * Write errors per second in few characters, for a card.
 *
 * @param rate - Errors per second.
 * @returns Such as `0`, `0.033`, `12`.
 */
function errorRate(rate: number): string {
	return rate === 0 ? '0' : String(Number(rate.toPrecision(2)));
}

/**
 * Word the errors per second at one moment, as inbound/outbound.
 *
 * @param view - The error graph of the same window, or nothing while it loads.
 * @param at - The moment, in Unix seconds.
 * @returns Such as `0.033/0`; `…` until the graph is there.
 */
export function errorsAt(view: GraphView | undefined, at: number): Reading {
	if (!view) return { text: '…', value: null, reason: 'loading', stale: false };
	if (!view.available)
		return { text: DASH, value: null, reason: view.reason ?? 'no telemetry', stale: false };
	const pair = ['in_errors', 'out_errors'].map((metric) => valueAt(view.series, metric, at));
	if (pair.every((v) => v === null)) return reading(null, String);
	const known = pair.every((v) => v !== null);
	return {
		text: pair.map((v) => (v === null ? DASH : errorRate(v))).join('/'),
		value: known ? pair.reduce((a, b) => (a ?? 0) + (b ?? 0), 0) : null,
		reason: known ? null : GAP,
		stale: false
	};
}
