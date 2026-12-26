/**
 * The peaks of a graph, and when they were (E.58 #12, E.72; RET-004, UI-010, WEB-T04, WEB-T09).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { GraphView, Series } from '#lib/api/types.ts';
import {
	bothText,
	extreme,
	hasPeaks,
	isPoll,
	newestBoth,
	pairText,
	peakColumn,
	peakUse,
	whenText,
	type Peak
} from './peak.ts';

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

describe('E.72: a window that rests on rollups, and on samples after them', () => {
	it('has one step where samples follow the rollups in it, and names all of it', () => {
		const s = series([[2 * HOUR, 5, 9]], 2 * HOUR);
		s.resolutions = [
			{ source: 'rollup', start: T(0), end: T(3 * HOUR), bucket_seconds: 2 * HOUR },
			{ source: 'native', start: T(3 * HOUR), end: T(3.5 * HOUR), bucket_seconds: 2 * HOUR }
		];
		expect(extreme(s, 'high')).toEqual({ value: 9, at: T(2 * HOUR), step: 1.5 * HOUR });
	});

	it('takes a single poll beside such steps as its own peak, and says its value alone', () => {
		const s = series([[0, 3e6, 4e6], [HOUR + 60, 8e6]], null); // prettier-ignore
		s.resolutions = [
			{ source: 'rollup', start: T(0), end: T(HOUR), bucket_seconds: 900 },
			{ source: 'native', start: T(HOUR), end: T(2 * HOUR), bucket_seconds: null }
		];
		expect(hasPeaks(s)).toBe(true);
		expect(peakColumn(s, 1e6, [0, HOUR + 60])).toEqual([4, 8]);
		expect([isPoll(s, 0), isPoll(s, HOUR + 60)]).toEqual([false, true]);
		expect(newestBoth(s, MBIT)).toBe('8.00 Mbit/s');
	});
});
