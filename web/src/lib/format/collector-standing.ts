/**
 * What a collector does now, in words (MPOS-012; Appendix E.89).
 *
 * @example
 * ```ts
 * standingText(record, 'America/New_York'); // 'Silent since 2027-01-01 09:12 EST'
 * ```
 *
 * @packageDocumentation
 */
import type { CollectorRecord } from '#lib/api/types.ts';
import { formatZoned } from './time.ts';

/**
 * Say what a collector does now.
 *
 * @param c - The collector.
 * @param zone - The master time zone.
 * @returns A short phrase.
 */
export function standingText(
	c: Pick<CollectorRecord, 'standing' | 'since' | 'reports'>,
	zone: string
): string {
	const when = c.since === null ? '' : formatZoned(c.since, zone);
	if (c.standing === 'retired') {
		return `Retired since ${when}${c.reports ? '. It still runs: stop it' : ''}`;
	}
	if (c.standing === 'silent') {
		return when ? `Silent since ${when}` : 'Silent. Its last report is not kept';
	}
	if (c.standing === 'late') return `Added ${when}. It has not reported yet`;
	if (c.standing === 'waits') return 'Waits for its first report';
	return c.standing === 'polls' ? 'Polls' : 'Unknown: no telemetry';
}
