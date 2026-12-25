/**
 * A ping strip tells no answer from nothing measured, and a mark of maintenance from both
 * (ICMP-009, UI-010, UI-015; Appendix E.58 #4).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { Series, WindowView } from '#lib/api/types.ts';
import { pingState, pingStretches, pingWords, stepOf, stepText, stripWords } from './ping.ts';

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

/**
 * The words of a strip whose points are steps of one minute, each of many polls.
 *
 * @param values - Loss in percent of each step.
 * @param room - Which words: all of them, the line above the strips, or its worst state alone.
 * @param live - The window ends now.
 * @returns The words.
 */
function stepsOf(
	values: (number | null)[],
	room: Parameters<typeof stripWords>[1] = 'line',
	live = true
): string {
	const series = loss(values, 0, 60);
	const stretches = pingStretches(series, HOUR);
	return stripWords({ loss: series, stretches, zone: 'UTC', end: S(10), live }, room);
}

describe('E.58 #4: a step of many polls never says more than it knows', () => {
	it('counts the steps and names their length, and never says "some loss"', () => {
		expect(stepsOf([0, 20, 0, 40, 50, 0, 0, 0, 0, 0])).toBe('Lost probes in 3 steps of 1 min.');
		expect(stepsOf([0, 20, 0, 40, 50, 0, 0, 0, 0, 0], 'whole')).toBe(
			'Lost probes in 3 steps of 1 min, the newest 12:03 to 12:05.'
		);
		expect(stepsOf([0, 0, 0, 0, 50, 0, 0, 0, 0, 0])).toBe('Lost probes in 1 step of 1 min.');
	});

	it('gives an outage that lasts the start time that the page has (E.62 #31)', () => {
		const series = loss([0, 20, 0, 0, 0, 0, 0, 0, 100, 100], 0, 60);
		const stretches = pingStretches(series, HOUR);
		const words = (down: number | null, live = true) =>
			stripWords({ loss: series, stretches, zone: 'UTC', end: S(10), live, down }, 'first');
		expect(words(null)).toBe('No answer since 12:08.');
		expect(words(S(7))).toBe('No answer since 12:07.'); // the poll that found it down
		expect(words(S(2))).toBe('No answer since 12:08.'); // another outage: the strip knows better
		expect(words(S(7), false)).not.toContain('12:07'); // a window that ended says what it saw
	});

	it('puts steps with no answer first, and says since when one lasts', () => {
		expect(stepsOf([0, 20, 0, 100, 0, 50, 0, 0, 0, 0])).toBe(
			'No answer in 1 step of 1 min; lost probes in 2 steps.'
		);
		expect(stepsOf([0, 20, 0, 0, 0, 0, 0, 0, 100, 100])).toBe(
			'No answer since 12:08; lost probes in 1 step of 1 min.'
		);
		expect(stepsOf([0, 20, 0, 0, 0, 0, 0, 0, 100, 100], 'first')).toBe('No answer since 12:08.');
		expect(stepsOf([0, 0, 0, 0, 0, 0, 0, 0, 100, 100], 'line', false)).toBe(
			'No answer in 2 steps of 1 min.' // the window ended long ago
		);
	});

	it('gives a time and no count for what was not measured, and leaves it out of the line', () => {
		const values = [null, null, null, 0, 0, 0, 0, 0, 100, 100];
		expect(stepsOf(values)).toBe('No answer since 12:08.');
		expect(stepsOf(values, 'whole')).toBe('No answer since 12:08; not measured 12:00 to 12:03.');
		expect(stepsOf([0, 0, null, null, 0, 0, 0, 0, 0, 0])).toBe('Not measured 12:02 to 12:04.');
	});

	it('keeps "all well" and "nothing known" as they are', () => {
		expect(stepsOf(Array<number>(10).fill(0))).toBe('Every poll answered.');
		expect(stepsOf(Array<null>(10).fill(null))).toBe('Not measured in this window.');
	});
});

describe('E.58 #4: the length of a step', () => {
	it('is the longest where they differ, and none for single polls', () => {
		const of = (...buckets: (number | null)[]) =>
			stepText({
				...loss([0]),
				resolutions: buckets.map((bucket_seconds) => ({
					source: 'native',
					start: T(0),
					end: T(1),
					bucket_seconds
				}))
			});
		expect([of(null), of(600), of(7200), of(900, null)]).toEqual([
			null,
			'10 min',
			'2 h',
			'up to 15 min'
		]);
	});
});
