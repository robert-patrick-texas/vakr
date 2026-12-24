/**
 * The dropped packets of a row in the ranking of errors, in a few words (E.57 #15, DASH-004).
 *
 * A count that is missing never reads as 0, and says why: the device has no such counter, or
 * nobody measured it. The two directions stand for themselves, because a device may have one
 * counter of the two.
 *
 * @example
 * ```ts
 * dropsText({ in_discards: 0, out_discards: 90, discards_reason: null }); // 'drops 0 / 90'
 * ```
 *
 * @packageDocumentation
 */
import type { ErrorRanking } from '#lib/api/types.ts';
import { count } from './units.ts';

/** What a row says of its drops. */
type Drops = Pick<ErrorRanking['rows'][number], 'in_discards' | 'out_discards' | 'discards_reason'>;

/**
 * Word a row's drops, inbound and outbound.
 *
 * @param row - The row.
 * @returns Such as `drops 0 / 90`, `drops not supported`, or `drops 5 / — not supported`.
 */
export function dropsText(row: Drops): string {
	const counts = [row.in_discards ?? null, row.out_discards ?? null];
	const words = ['drops'];
	if (counts.some((n) => n !== null))
		words.push(counts.map((n) => (n === null ? '—' : count(n))).join(' / '));
	if (counts.includes(null)) words.push(row.discards_reason ?? 'unavailable');
	return words.join(' ');
}
