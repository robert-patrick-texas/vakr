/**
 * The newest measured value of a graph, at a set time after its last sample (UI-010, invariants 1
 * and 2; Appendix E.58 #19).
 *
 * @packageDocumentation
 */
import { describe, expect, it, vi } from 'vitest';
import type uPlot from 'uplot';
import type { Series } from '#lib/api/types.ts';
import { newestText, oldText, sharedTime } from './newest.ts';
import { atNewest, showNewest } from './page-graph.ts';
import { summarize } from './series.ts';

const MBIT = { base: 'bit/s', display: 'Mbit/s', divisor: 1e6 };
/** When the newest sample was taken. */
const SAMPLE = Date.UTC(2026, 11, 24, 17, 14, 35);
const after = (seconds: number) => new Date(SAMPLE + seconds * 1000).toISOString();

/**
 * A series of 2-minute buckets, the last one with the sample of 17:14:35.
 *
 * @param values - The buckets' values, up to and after that bucket.
 * @param more - What differs.
 * @returns The series.
 */
function series(values: (number | null)[], more: Partial<Series> = {}): Series {
	const first = Date.UTC(2026, 11, 24, 17, 12);
	return {
		label: 'Inbound (east)',
		points: values.map((value, i) => ({ t: new Date(first + i * 120_000).toISOString(), value })),
		newest_at: after(0),
		interval_seconds: 60,
		...more
	} as unknown as Series;
}

describe('E.58 #19: the newest measured value, with its time once it is old', () => {
	it.each([5, 35, 59, 60])('stands alone %i s after its sample', (seconds) => {
		const s = series([2e8, 255e6]);
		expect(newestText(s, MBIT, after(seconds), 'UTC')).toBe('255 Mbit/s');
	});

	it('has the time of the sample, not of its bucket, once it is older than one interval', () => {
		const s = series([2e8, 255e6]);
		expect(newestText(s, MBIT, after(61), 'UTC')).toBe('255 Mbit/s at 17:14');
		expect(newestText(s, MBIT, after(61), 'America/Chicago')).toBe('255 Mbit/s at 11:14');
		expect(newestText(s, MBIT, after(86_400), 'UTC')).toBe('255 Mbit/s at 12-24 17:14');
		// A device that is polled every 5 minutes has a current value for 5 minutes.
		const slow = series([2e8, 255e6], { interval_seconds: 300 });
		expect([oldText(slow, after(299), 'UTC'), oldText(slow, after(301), 'UTC')]).toEqual([
			'',
			' at 17:14'
		]);
	});

	it('is the last measured one before a gap, and never 0', () => {
		const stopped = series([2e8, 255e6, null, null]);
		expect(newestText(stopped, MBIT, after(600), 'UTC')).toBe('255 Mbit/s at 17:14');
		expect(newestText(series([null, null]), MBIT, after(5), 'UTC')).toBeNull();
		expect(oldText(series([null]), after(5), 'UTC')).toBe('');
	});

	it('has its time where the answer does not say how often it polls', () => {
		const silent = series([255e6], { newest_at: null, interval_seconds: null });
		expect(oldText(silent, after(5), 'UTC')).toBe(' at 17:12');
	});

	it('gives the table of numbers the same time', () => {
		expect(summarize(series([2e8, 255e6, null]), MBIT).lastAt).toBe(after(0));
		expect(summarize(series([null]), MBIT).lastAt).toBeNull();
	});
});

describe('E.58 #19: the key of a chart', () => {
	it('shows the newest value of each series, and passes over a gap', () => {
		const setLegend = vi.fn();
		const data = [
			[10, 20, 30, 40],
			[1, 2, null, null],
			[5, undefined, 6, undefined],
			[null, null, null, null]
		];
		showNewest({ data, setLegend } as unknown as uPlot);
		expect(setLegend).toHaveBeenCalledWith({ idxs: [3, 1, 2, -1] }, false);
	});

	it('has the time for the newest value alone: a marked moment has its own', () => {
		expect(atNewest({ cursor: { idx: null } } as uPlot)).toBe(true);
		expect(atNewest({ cursor: { idx: 0 } } as uPlot)).toBe(false);
	});

	it('says the time once when all values are from one sample', () => {
		const pair = [series([255e6]), series([1e8]), series([null], { newest_at: null })];
		expect(sharedTime(pair, after(75), 'UTC')).toBe('17:14');
		expect(sharedTime(pair, after(59), 'UTC')).toBe('');
		const earlier = series([1e8], { newest_at: after(-300) });
		expect(sharedTime([...pair, earlier], after(75), 'UTC')).toBe('');
		expect(sharedTime([series([null])], after(75), 'UTC')).toBe('');
	});
});
