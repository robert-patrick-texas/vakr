/**
 * The words of the delay graph, the same for every way to draw it: what one poll came to, and the
 * newest measured values (UI-010, 12.8; Appendix E.58 #13, #19, E.71).
 *
 * @example
 * ```ts
 * pollWords(part, 12, view.rtt_unit); // 'median 1.22 ms, loss 0 %, probes 1.10 ms, 1.22 ms'
 * ```
 *
 * @packageDocumentation
 */
import type { Unit } from '#lib/api/types.ts';
import type { DelayPart } from './latency.ts';
import { newestText, oldText } from './newest.ts';
import { formatValue } from './series.ts';

const PERCENT: Unit = { base: '%', display: '%', divisor: 1 };

/**
 * The spread around a median: from the fastest to the slowest probe, or in a long window from the
 * lowest to the highest median.
 *
 * @param part - The collector.
 * @param i - Index on its time axis; null for none.
 * @returns Such as `, 1.10 to 1.36`; nothing where there is no spread.
 */
export function spreadWords(part: DelayPart, i: number | null): string {
	if (i === null) return '';
	const { low, high, smoke } = part.data;
	const probes = smoke[i] ?? [];
	const ends = part.envelope ? [low[i], high[i]] : [Math.min(...probes), Math.max(...probes)];
	const [from, to] = ends;
	if (from == null || to == null || (!part.envelope && probes.length < 2)) return '';
	return `, ${formatValue(from, '').trim()} to ${formatValue(to, '').trim()}`;
}

/**
 * Say one collector's median, loss and probes at a point.
 *
 * @param part - The collector.
 * @param i - Index on its time axis.
 * @param rtt - The unit of the delay.
 * @returns Such as `median 1.22 ms, loss 0 %, probes 1.1 ms, …`; a long window has no probes, and
 *   says the lowest and the highest median.
 */
export function pollWords(part: DelayPart, i: number, rtt: Unit): string {
	const { data, envelope } = part;
	if (data.loss[i] == null) return 'not measured';
	const probes = (data.smoke[i] ?? []).map((v) => formatValue(v, rtt.display)).join(', ');
	const median = data.median[i] == null ? 'no reply' : formatValue(data.median[i], rtt.display);
	const spread = envelope && data.median[i] != null ? spreadWords(part, i) : '';
	const seen = envelope ? '' : `, probes ${probes || 'none'}`;
	return `median ${median}${spread}, loss ${formatValue(data.loss[i], '%')}${seen}`;
}

/**
 * Say one collector's newest measured delay and loss, with the time of an old one.
 *
 * @param part - The collector.
 * @param rtt - The unit of the delay.
 * @param now - When the answer was made (UTC ISO 8601).
 * @param zone - The display zone.
 * @returns Such as `median 1.22 ms at 17:14, loss 100 %`.
 */
export function newestPoll(part: DelayPart, rtt: Unit, now: string, zone: string): string {
	const { median, loss, data } = part;
	if (!oldText(median, now, zone) && !oldText(loss, now, zone))
		return pollWords(part, data.loss.findLastIndex((v) => v != null), rtt); // prettier-ignore
	const delay = newestText(median, rtt, now, zone) ?? 'no reply';
	return `median ${delay}, loss ${newestText(loss, PERCENT, now, zone) ?? '—'}`;
}
