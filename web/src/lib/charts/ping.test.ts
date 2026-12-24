/**
 * A ping strip tells no answer from nothing measured, and a mark of maintenance from both
 * (ICMP-009, UI-010, UI-015; Appendix E.58 #4).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { Series, WindowView } from '#lib/api/types.ts';
import { pingState, pingStretches, pingWords, stepOf } from './ping.ts';

const T = (minute: number) => new Date(Date.UTC(2026, 9, 20, 12, minute)).toISOString();
const S = (minute: number) => Date.parse(T(minute)) / 1000;
const HOUR: WindowView = {
	start: T(0),
	end: T(10),
	preset: null,
	timezone: 'UTC',
	site_time_zone: null
};

/**
 * A loss series with a poll each minute.
 *
 * @param values - Loss in percent from minute `from` on; `'m'` is a poll in maintenance.
 * @param from - The first minute.
 * @param bucket - Seconds of a bucket, or null for single polls.
 * @returns The series.
 */
function loss(values: (number | null | 'm')[], from = 0, bucket: number | null = null): Series {
	return {
		metric: 'loss_pct',
		label: 'Loss (east)',
		collector_id: 'c',
		position: 'east',
		gaps: 0,
		truncated: false,
		markers: [],
		resolutions: [{ source: 'native', start: T(0), end: T(10), bucket_seconds: bucket }],
		points: values.map((v, i) => ({
			t: T(from + i),
			value: v === 'm' ? 100 : v,
			low: null,
			high: null,
			flags: v === 'm' ? ['maintenance'] : []
		}))
	};
}

describe('E.58 #4: the states of a ping strip', () => {
	it('gives each poll one state, and maintenance wins over what was measured', () => {
		const of = (value: number | null, flags: string[] = []) => pingState({ value, flags });
		expect([of(0), of(20), of(100), of(null)]).toEqual(['answered', 'some', 'none', 'unmeasured']);
		expect([of(100, ['maintenance']), of(null, ['maintenance'])]).toEqual([
			'maintenance',
			'maintenance'
		]);
	});

	it('joins polls of one state and covers the window to its end', () => {
		const found = pingStretches(loss([0, 0, 0, 40, 100, 100, 'm', 0, 0, 0]), HOUR);
		expect(found).toEqual([
			{ state: 'answered', start: S(0), end: S(3) },
			{ state: 'some', start: S(3), end: S(4) },
			{ state: 'none', start: S(4), end: S(6) },
			{ state: 'maintenance', start: S(6), end: S(7) },
			{ state: 'answered', start: S(7), end: S(10) }
		]);
	});

	it('never lets the last poll stand for the time after it (invariant 2)', () => {
		const found = pingStretches(loss([100, 100]), HOUR);
		expect(found).toEqual([
			{ state: 'none', start: S(0), end: S(2) },
			{ state: 'unmeasured', start: S(2), end: S(10) }
		]);
	});

	it('leaves out a sliver at an edge, because the window starts between two polls', () => {
		expect(pingStretches(loss([0, 0, 0, 0, 0, 0, 0, 0], 1), HOUR)).toEqual([
			{ state: 'answered', start: S(1), end: S(9) }
		]);
	});

	it('takes the step from the bucket, else from the distance of two polls', () => {
		expect(stepOf(loss([0, 0], 0, 120))).toBe(120);
		expect(stepOf(loss([0, 0, 0]))).toBe(60);
		expect(stepOf(loss([]))).toBe(60);
	});
});

describe('E.58 #4: the words of a ping strip', () => {
	const words = (values: (number | null | 'm')[], most = 1) =>
		pingWords(pingStretches(loss(values), HOUR), 'UTC', S(10), most);

	it('names the newest stretch that was not answered, and counts the earlier ones', () => {
		expect(words([0, 40, 0, 0, 100, 100, 0, 0, 0, 0])).toBe(
			'No answer 12:04 to 12:06; and 1 earlier.'
		);
		expect(words([0, 40, 0, 0, 100, 100, 0, 0, 0, 0], 5)).toBe(
			'Some loss 12:01 to 12:02; No answer 12:04 to 12:06.'
		);
	});

	it('says since when, for a stretch that still lasts', () => {
		const values = [0, 0, 0, 0, 0, 0, 100, 100, 100, 100];
		expect(words(values)).toBe('No answer since 12:06.');
		const past = pingWords(pingStretches(loss(values), HOUR), 'UTC', S(10), 1, false);
		expect(past).toBe('No answer 12:06 to 12:10.'); // the window ended long ago
	});

	it('says that all is well, and that nothing is known, in other words', () => {
		expect(words(Array<number>(10).fill(0))).toBe('Every poll answered.');
		expect(words(Array<null>(10).fill(null))).toBe('Not measured in this window.');
	});
});
