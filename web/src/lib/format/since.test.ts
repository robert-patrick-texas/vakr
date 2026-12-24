/**
 * Since when, and the last answer: a time that is not known is said to be not known (UI-015;
 * Appendix E.58 #7).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { LatencyView } from '#lib/api/types.ts';
import { downWords, lastAnswer, portTimes, sinceWords } from './since.ts';

const NOW = new Date('2026-12-24T16:00:00Z');
const ZONE = 'America/Chicago';

/**
 * A reachability answer with a loss series for each collector.
 *
 * @param rows - Loss in percent by time, for each collector.
 * @param bucket - Seconds of a bucket, or null for single polls.
 * @returns The answer.
 */
function view(rows: [string, number | null][][], bucket: number | null): LatencyView {
	return {
		positions: rows.map((points) => ({
			loss: {
				points: points.map(([t, value]) => ({ t, value })),
				resolutions: [{ bucket_seconds: bucket }]
			}
		}))
	} as unknown as LatencyView;
}

describe('E.58 #7: since when', () => {
	it('gives the clock and the length, with the date on another day', () => {
		expect(sinceWords('2026-12-24T15:18:00Z', ZONE, NOW)).toBe('since 09:18, 42 min');
		expect(sinceWords('2026-12-23T15:18:00Z', ZONE, NOW)).toBe('since 2026-12-23 09:18, 25 h');
		expect(sinceWords(null, ZONE, NOW)).toBeNull();
	});

	it('takes the newest answer of any collector', () => {
		const answer = view(
			[
				[
					['2026-12-24T15:10:00Z', 0],
					['2026-12-24T15:17:00Z', 100]
				],
				[
					['2026-12-24T15:16:00Z', 60],
					['2026-12-24T15:18:00Z', null]
				]
			],
			null
		);
		expect(lastAnswer(answer)).toEqual({ at: '2026-12-24T15:16:00Z', exact: true });
		expect(lastAnswer(view([[['2026-12-24T15:10:00Z', 100]]], null))).toBeNull();
		expect(lastAnswer(undefined)).toBeNull();
	});

	it('says what is known, and only that', () => {
		const last = { at: '2026-12-24T15:16:00Z', exact: true };
		expect(downWords('2026-12-24T15:18:00Z', last, ZONE, NOW)).toBe(
			'since 09:18, 42 min; last answer 09:16'
		);
		expect(downWords(null, { ...last, exact: false }, ZONE, NOW)).toBe(
			'since when is not known; last answer about 09:16'
		);
		expect(downWords(null, undefined, ZONE, NOW)).toBe('since when is not known');
		expect(downWords(null, null, ZONE, NOW)).toBe(
			'since when is not known; no answer in the window shown'
		);
	});
});

describe('E.58 #16: what is known of a port that is not up', () => {
	const down = {
		word: 'Down',
		level: 'error',
		since: '2026-12-24T15:18:00Z',
		last_traffic_at: '2026-12-24T15:17:00Z',
		reason: null
	} as const;

	it('says since when and the last traffic, or the reason why one is not known', () => {
		expect(portTimes(down, ZONE, NOW)).toBe('since 09:18, 42 min; last traffic 09:17');
		const quiet = { ...down, since: null, last_traffic_at: null, reason: 'last traffic not known' };
		expect(portTimes(quiet, ZONE, NOW)).toBe('last traffic not known');
		expect(portTimes({ ...down, word: 'Up', level: 'good' }, ZONE, NOW)).toBeNull();
	});
});
