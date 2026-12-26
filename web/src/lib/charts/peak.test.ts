/**
 * The peaks of a graph, and when they were (E.58 #12, E.72; RET-004, UI-010, WEB-T04, WEB-T09).
 *
 * @packageDocumentation
 */
import { describe, expect, it, vi } from 'vitest';
import type uPlot from 'uplot';
import type { GraphView, Series } from '#lib/api/types.ts';
import {
	bothText,
	extreme,
	hasPeaks,
	newestBoth,
	pairText,
	peakColumn,
	peakUse,
	whenText,
	type Peak
} from './peak.ts';
import type { Palette } from './palette.ts';
import { peakBands, peakStyle, peakToggle, seriesStyle } from './uplot-options.ts';

const T = (second: number) => new Date(second * 1000).toISOString();
const HOUR = 3600;
const MBIT = { base: 'bit/s', display: 'Mbit/s', divisor: 1e6 };

/** A point: its time, its average, and its highest value. */
type Row = [at: number, value: number | null, high?: number | null];

/**
 * Build a series.
 *
 * @param rows - Its points.
 * @param bucket - Seconds of a step; null for single polls.
 * @param metric - What it measures.
 * @returns The series, over a window of 10 hours.
 */
function series(rows: Row[], bucket: number | null, metric = 'in_bps'): Series {
	return {
		...{ metric, label: metric, position: 'east', interval_seconds: 60 },
		resolutions: [{ source: 'native', start: T(0), end: T(10 * HOUR), bucket_seconds: bucket }],
		points: rows.map(([at, value, high = null]) => ({ t: T(at), value, high, low: value }))
	} as unknown as Series;
}

const viewOf = (...all: Series[]) => ({ available: true, series: all }) as unknown as GraphView;
const seconds = (iso: string) => `${Date.parse(iso) / 1000} s`;

describe('E.72: when a graph draws peaks', () => {
	it('needs steps longer than one poll', () => {
		expect(hasPeaks(series([[0, 5, 9]], 120))).toBe(true);
		expect(hasPeaks(series([[0, 5, 5]], 60))).toBe(false);
		expect(hasPeaks(series([[0, 5]], null))).toBe(false);
		expect(hasPeaks(series([[0, null]], 120))).toBe(false);
	});

	it('leaves the lines of the Health page alone: they have no direction', () => {
		expect(hasPeaks(series([[0, 5, 9]], 120, 'cpu'))).toBe(false);
	});

	it('has a gap where a step has no peak, and never the average or 0 (invariant 1)', () => {
		const s = series([[0, 5e6, 9e6], [120, null], [240, 7e6, null]], 120); // prettier-ignore
		expect(peakColumn(s, 1e6, [0, 60, 120, 240])).toEqual([9, undefined, null, null]);
		expect(extreme(s, 'high')).toEqual({ value: 9e6, at: T(0), step: 120 });
	});
});

describe('E.58 #12, E.72: the largest use is the real peak, with the time that vakr knows', () => {
	it('takes the highest value of a step and not its average, in either direction', () => {
		const use = viewOf(
			series([[0, 60, 70], [7200, 10, 95]], 7200, 'in_bps'), // prettier-ignore
			series([[0, 80, 82]], 7200, 'out_bps')
		);
		expect(peakUse(use)).toEqual({ value: 95, at: T(7200), direction: 'in', step: 7200 });
	});

	it('names the step, cut where the window cuts it, and never a minute that vakr does not know', () => {
		const say = (s: Series) => whenText(extreme(s, 'high') as Peak, seconds);
		expect(say(series([[7200, 1, 2]], 7200))).toBe('in the 2 h from 7200 s');
		expect(say(series([[7140, 1, 2]], 7200))).toBe('in the 1 min from 7140 s');
		expect(say(series([[9 * HOUR, 1, 2]], 3 * HOUR))).toBe('in the 1 h from 32400 s');
		expect(say(series([[600, 1, 2]], 600))).toBe('in the 10 min from 600 s');
		expect(say(series([[61, 1]], null))).toBe('61 s');
	});

	it('knows the step of each part of a window that has two sources', () => {
		const s = series([[0, 3, 4], [HOUR + 60, 8]], null); // prettier-ignore
		s.resolutions = [
			{ source: 'rollup', start: T(0), end: T(HOUR), bucket_seconds: 900 },
			{ source: 'native', start: T(HOUR), end: T(2 * HOUR), bucket_seconds: null }
		];
		expect(extreme(s, 'high')).toEqual({ value: 8, at: T(HOUR + 60), step: null });
		expect(extreme(s, 'low')).toEqual({ value: 3, at: T(0), step: 900 });
	});

	it('is nothing without a value, and not 0', () => {
		expect(peakUse(viewOf(series([[0, null]], 120)))).toBeNull();
		expect(peakUse(undefined)).toBeNull();
		expect(extreme(series([[0, 0, 0]], 120), 'high')?.value).toBe(0);
	});
});

describe('E.72: the words of a key and of the slider', () => {
	it('say both values, with the unit once', () => {
		expect(bothText(255.4, 412, 'Mbit/s')).toBe('average 255, peak 412 Mbit/s');
		expect(bothText(0, 0, '')).toBe('average 0, peak 0');
		expect(bothText(12, null, 'Mbit/s')).toBe('average 12.0 Mbit/s, no peak');
		expect(bothText(null, null, 'Mbit/s')).toBe('—');
	});

	it('are two numbers in a key, whose first words say which is which', () => {
		expect([pairText(255.4, 412), pairText(12, null), pairText(null, null)]).toEqual([
			...['255 / 412', '12.0 / —', '— / —']
		]);
	});

	it('take the newest step that was measured', () => {
		const s = series([[0, 1e6, 2e6], [120, 3e6, 4e6], [240, null]], 120); // prettier-ignore
		expect(newestBoth(s, MBIT)).toBe('average 3.00, peak 4.00 Mbit/s');
		expect(newestBoth(series([[0, null]], 120), MBIT)).toBeNull();
	});
});

describe('E.72, WEB-T09: average and peak read apart without colour', () => {
	const palette = { inbound: '#0f7a3d', outbound: '#1f63d6' } as Palette;
	const both = [series([], 120), series([], 120, 'out_bps')];

	it('has a thin line without a dash over a thick one, and the fill between them', () => {
		const [average, peak] = [
			seriesStyle(both[1] as Series, 1, ['east'], palette, true),
			peakStyle(both[1] as Series, 1, palette)
		];
		expect([average.width, average.dash, average.fill]).toEqual([2, [7, 4], undefined]);
		expect([peak.width, peak.dash, peak.fill]).toEqual([1, undefined, undefined]);
		expect(peak.stroke).toBe('rgba(31, 99, 214, 0.9)');
		expect(seriesStyle(both[0] as Series, 0, ['east'], palette, true).fill).toBeUndefined();
		expect(seriesStyle(both[0] as Series, 0, ['east'], palette).fill).toBeDefined();
		expect(peakBands(both, palette).map((b) => b.series)).toEqual([
			[1, 3],
			[2, 4]
		]);
	});

	it('goes with its average when a person switches that off in the key', () => {
		const setSeries = vi.fn();
		const shown = [{}, { show: true }, { show: true }, { show: true }, { show: false }];
		const chart = { series: shown, setSeries } as unknown as uPlot;
		const hook = peakToggle(2);
		hook(chart, 4);
		expect(setSeries.mock.calls).toEqual([[2, { show: false }]]);
		for (const index of [null, 0, 1, 2, 3]) hook(chart, index);
		expect(setSeries).toHaveBeenCalledTimes(1);
	});
});
