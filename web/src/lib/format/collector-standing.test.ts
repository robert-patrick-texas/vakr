/**
 * Tests of the words for what a collector does now (MPOS-012; Appendix E.89).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { standingText } from './collector-standing.ts';
import { formatZoned } from './time.ts';

const since = '2027-01-01T14:12:00Z';
const when = formatZoned(since, 'America/New_York');

describe('standingText', () => {
	it.each([
		[{ standing: 'polls', since, reports: true }, 'Polls'],
		[{ standing: 'silent', since, reports: false }, `Silent since ${when}`],
		[{ standing: 'silent', since: null, reports: false }, 'Silent. Its last report is not kept'],
		[{ standing: 'waits', since, reports: false }, 'Waits for its first report'],
		[{ standing: 'late', since, reports: false }, `Added ${when}. It has not reported yet`],
		[{ standing: 'unknown', since: null, reports: false }, 'Unknown: no telemetry'],
		[{ standing: 'retired', since, reports: false }, `Retired since ${when}`],
		[{ standing: 'retired', since, reports: true }, `Retired since ${when}. It still runs: stop it`]
	] as const)('MPOS-012: says it for %j', (row, text) => {
		expect(standingText(row, 'America/New_York')).toBe(text);
	});
});
