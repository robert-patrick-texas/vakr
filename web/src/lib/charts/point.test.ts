/**
 * A card's numbers at the pointed moment are the graph's own, and a gap is never 0 (UI-016, UI-010).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { GraphView, Series } from '#lib/api/types.ts';
import { errorsAt, ratesAt, valueAt } from './point.ts';
import { epoch } from './series.ts';

const T = (m: number, s = 0) => new Date(Date.UTC(2026, 9, 20, 12, m, s)).toISOString();

/**
 * A series of one metric.
 *
 * @param metric - Metric name.
 * @param points - Times and values.
 * @param position - Collector position.
 * @returns The series.
 */
function series(metric: string, points: [string, number | null][], position = 'east'): Series {
	return {
		metric,
		label: metric,
		collector_id: position,
		position,
		gaps: 0,
		truncated: false,
		resolutions: [],
		markers: [],
		points: points.map(([t, value]) => ({ t, value, low: null, high: null, flags: [] }))
	};
}

/**
 * An error graph.
 *
 * @param inbound - Inbound errors per second at 12:00.
 * @param outbound - Outbound errors per second at 12:00.
 * @returns The answer, as far as a card reads it.
 */
function errors(inbound: number | null, outbound: number | null): GraphView {
	const pair = [series('in_errors', [[T(0), inbound]]), series('out_errors', [[T(0), outbound]])];
	return { available: true, reason: null, series: pair } as unknown as GraphView;
}

describe('UI-016: the rates at one moment', () => {
	const graph = [
		series('in_bps', [
			[T(0), 12_340_000],
			[T(1), null],
			[T(2), 0]
		]),
		series('out_bps', [
			[T(0), 950],
			[T(1), null],
			[T(2), 2e9]
		])
	];

	it('reads each direction at that moment, in the words of the latest reading', () => {
		const { in: inbound, out } = ratesAt(graph, epoch(T(0)));
		expect([inbound.text, out.text]).toEqual(['12.3 Mb/s', '950 b/s']);
		expect(ratesAt(graph, epoch(T(2))).in.text).toBe('0 b/s');
		expect(ratesAt(graph, epoch(T(2))).out.text).toBe('2.00 Gb/s');
	});

	it('shows a gap as a dash with the reason, never 0', () => {
		const { in: inbound } = ratesAt(graph, epoch(T(1)));
		expect(inbound).toEqual({
			text: '—',
			value: null,
			reason: 'no data at this time',
			stale: false
		});
	});

	it('takes the position that has a point at that moment', () => {
		const two = [
			series('in_bps', [[T(0), 1e6]], 'east'),
			series('in_bps', [[T(0, 7), 3e6]], 'west')
		];
		expect(valueAt(two, 'in_bps', epoch(T(0, 7)))).toBe(3e6);
		expect(valueAt(two, 'in_bps', epoch(T(5)))).toBeNull();
	});
});

describe('UI-016: the errors at one moment', () => {
	it('gives inbound/outbound per second, with no false precision', () => {
		expect(errorsAt(errors(2 / 60, 0), epoch(T(0))).text).toBe('0.033/0');
		expect(errorsAt(errors(0, 0), epoch(T(0)))).toMatchObject({ text: '0/0', value: 0 });
	});

	it('never turns a missing value into 0', () => {
		expect(errorsAt(errors(null, null), epoch(T(0))).text).toBe('—');
		expect(errorsAt(errors(null, 0), epoch(T(0)))).toMatchObject({ text: '—/0', value: null });
		expect(errorsAt(errors(1, 1), epoch(T(9))).text).toBe('—');
	});

	it('says that it is loading, or why there is none', () => {
		expect(errorsAt(undefined, 0)).toMatchObject({ text: '…', reason: 'loading' });
		const none = { available: false, reason: 'no telemetry', series: [] } as unknown as GraphView;
		expect(errorsAt(none, 0)).toMatchObject({ text: '—', reason: 'no telemetry' });
	});
});
