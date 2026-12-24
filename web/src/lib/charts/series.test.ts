/**
 * Graph data never invents values: gaps stay gaps, alignment holes stay holes (UI-010, WEB-T04).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { GraphView, Series, Unit } from '#lib/api/types.ts';
import {
	alignSeries,
	formatValue,
	markerBands,
	resolutionText,
	shadedBands,
	splitDrops,
	summarize,
	unitOf
} from './series.ts';

const MBIT: Unit = { base: 'bit/s', display: 'Mbit/s', divisor: 1e6 };

/**
 * Build a series from (minute, value) pairs.
 *
 * @param metric - Metric name.
 * @param points - Minutes after 12:00 UTC and values; `null` is a gap point.
 * @param position - Collector position.
 * @returns The series.
 */
function series(metric: string, points: [number, number | null][], position = 'east'): Series {
	return {
		metric,
		label: `${metric} (${position})`,
		collector_id: `c-${position}`,
		position,
		gaps: points.filter(([, v]) => v === null).length,
		truncated: false,
		resolutions: [{ source: 'native', start: '', end: '', bucket_seconds: null }],
		markers: [],
		points: points.map(([m, value]) => ({
			t: new Date(Date.UTC(2026, 9, 20, 12, m)).toISOString(),
			value,
			low: null,
			high: null,
			flags: []
		}))
	};
}

describe('WEB-T04, UI-010: alignSeries', () => {
	it('keeps an API null as null (a gap), never 0', () => {
		const { xs, ys } = alignSeries(
			[
				series('in_bps', [
					[0, 2e6],
					[1, null],
					[2, 4e6]
				])
			],
			MBIT
		);
		expect(xs).toHaveLength(3);
		expect(ys[0]).toEqual([2, null, 4]);
		expect(ys[0]).not.toContain(0);
	});

	it('leaves alignment holes undefined so positions polled seconds apart stay continuous', () => {
		const east = series(
			'in_bps',
			[
				[0, 1e6],
				[2, 1e6]
			],
			'east'
		);
		const west = series('in_bps', [[1, 3e6]], 'west');
		const { xs, ys } = alignSeries([east, west], MBIT);
		expect(xs).toHaveLength(3);
		expect(ys[0]).toEqual([1, undefined, 1]);
		expect(ys[1]).toEqual([undefined, 3, undefined]);
	});

	it('keeps a real measured zero as 0', () => {
		const { ys } = alignSeries([series('in_bps', [[0, 0]])], MBIT);
		expect(ys[0]).toEqual([0]);
	});
});

const ERRORS = series('in_errors', [
	[0, 0.05],
	[1, 0]
]);
const DROPS: Series = {
	...series('out_discards', [
		[0, 2000],
		[2, 0]
	]),
	unit: 'drop/s'
};
const VIEW = {
	kind: 'errors',
	unit: { base: 'err/s', display: 'err/s', divisor: 1 },
	series: [ERRORS, DROPS]
} as GraphView;

describe('E.57: dropped packets have a graph of their own under the errors', () => {
	it('gives the drops their own unit, whatever the divisor of the errors', () => {
		const kilo: Unit = { base: 'err/s', display: 'kerr/s', divisor: 1000 };
		expect(unitOf(DROPS, kilo)).toEqual({ base: 'drop/s', display: 'drop/s', divisor: 1 });
		expect(unitOf(ERRORS, kilo)).toBe(kilo);
		expect(alignSeries([DROPS], kilo).ys[0]?.[0]).toBe(2000);
	});

	it('takes the drops out of the errors graph', () => {
		const parts = splitDrops(VIEW);
		expect(parts.errors.series.map((s) => s.metric)).toEqual(['in_errors']);
		expect(parts.drops?.series.map((s) => s.metric)).toEqual(['out_discards']);
		expect(parts.drops?.unit.display).toBe('drop/s');
		expect(parts.noDrops).toBeNull();
		expect(splitDrops({ ...VIEW, series: [ERRORS] }).drops).toBeNull();
	});

	it('covers the same times in both graphs, so that they line up', () => {
		const { errors: top, drops: under } = splitDrops(VIEW);
		const xs = [top, under].map((v) => alignSeries(v?.series ?? [], VIEW.unit, VIEW.series).xs);
		expect(xs[0]).toHaveLength(3);
		expect(xs[1]).toEqual(xs[0]);
	});
});

describe('E.57: a window or a stretch with no count of drops', () => {
	it('has the reason in words when the window has no count', () => {
		const text = 'the device does not report dropped packets';
		const gap = { kind: 'gap' as const, start: '', end: '', text };
		const none = { ...series('out_discards', [[0, null]]), unit: 'drop/s', markers: [gap] };
		expect(splitDrops({ ...VIEW, series: [ERRORS, none] }).noDrops).toBe(text);
	});

	it('shades no plain gap of the drops, and keeps it in the list of markers', () => {
		const at = { start: '2026-10-20T12:00:00Z', end: '2026-10-20T12:05:00Z', text: 't' };
		const both = [ERRORS, DROPS].map((s) => ({
			...s,
			markers: [
				{ ...at, kind: 'gap' as const },
				{ ...at, kind: 'restart' as const }
			]
		}));
		expect(shadedBands(both).map((b) => [b.series, b.kind])).toEqual([
			['in_errors (east)', 'gap'],
			['in_errors (east)', 'restart'],
			['out_discards (east)', 'restart']
		]);
		expect(markerBands(both)).toHaveLength(4);
	});

	it('never writes a value above 0 as 0', () => {
		expect(formatValue(0.0002, 'err/s')).toBe('under 0.001 err/s');
		expect(formatValue(0, 'err/s')).toBe('0 err/s'); // measured, and none
		expect(formatValue(0.05, 'err/s')).toBe('0.050 err/s');
	});
});

describe('UI-010: markers, summaries, resolution', () => {
	it('turns markers into bands in seconds, earliest first', () => {
		const s = series('in_bps', [[0, 1]]);
		s.markers = [
			{ kind: 'restart', start: '2026-10-20T12:10:00Z', end: '2026-10-20T12:11:00Z', text: 'r' },
			{ kind: 'gap', start: '2026-10-20T12:00:00Z', end: '2026-10-20T12:05:00Z', text: 'g' }
		];
		const bands = markerBands([s]);
		expect(bands.map((b) => b.kind)).toEqual(['gap', 'restart']);
		const first = bands[0];
		expect(first ? first.end - first.start : null).toBe(300);
	});

	it('counts missing points instead of averaging them as zero', () => {
		const sum = summarize(
			series('in_bps', [
				[0, 2e6],
				[1, null],
				[2, 4e6]
			]),
			MBIT
		);
		expect(sum).toMatchObject({ points: 3, missing: 1, min: 2, max: 4, mean: 3, last: 4 });
	});

	it('has no statistics when every point is missing', () => {
		const sum = summarize(series('in_bps', [[0, null]]), MBIT);
		expect(sum.mean).toBeNull();
		expect(formatValue(sum.mean, 'Mbit/s')).toBe('—');
	});

	it('names native samples and rollup buckets', () => {
		expect(resolutionText([{ source: 'native', start: '', end: '', bucket_seconds: null }])).toBe(
			'native samples'
		);
		expect(
			resolutionText([
				{ source: 'native', start: '', end: '', bucket_seconds: 300 },
				{ source: 'rollup', start: '', end: '', bucket_seconds: 900 }
			])
		).toBe('native, 5 min buckets, then 15 min rollup buckets');
		expect(resolutionText([])).toBe('no data in this window');
	});

	it('formats values with sensible precision', () => {
		expect(formatValue(123.4, 'Mbit/s')).toBe('123 Mbit/s');
		expect(formatValue(1.234, 'ms')).toBe('1.23 ms');
		expect(formatValue(undefined, 'ms')).toBe('—');
	});
});
