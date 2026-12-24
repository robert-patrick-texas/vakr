/**
 * Loss and delay as each collector sees them, for a cell of a list (MPOS-008; Appendix E.62 #3).
 *
 * Two collectors stand beside each other in one order and are never made one number. A value that is
 * missing is "—" with its reason, never 0 (invariant 1).
 *
 * @example
 * ```ts
 * delayWords(row).delay; // '49 / 62 ms'
 * ```
 *
 * @packageDocumentation
 */
import type { DelayRow } from '#lib/api/types.ts';

/** What a cell says. */
export interface DelayWords {
	loss: string;
	delay: string;
	/** The collectors in the order of the values, or why there is no value. */
	from: string;
}

const MISSING = '—';

/**
 * Write a delay with as many digits as tell something.
 *
 * @param ms - Milliseconds; null when nothing came back.
 * @returns Such as `1.4`, `49`, or `—`.
 */
export function delayText(ms: number | null): string {
	if (ms === null) return MISSING;
	return ms < 10 ? ms.toFixed(1) : String(Math.round(ms));
}

/**
 * Join the values of the collectors.
 *
 * @param values - One text for each collector.
 * @param unit - What follows the last value.
 * @returns Such as `49 / 62 ms`; `—` alone where no collector has a value.
 */
const joined = (values: string[], unit: string): string =>
	values.every((v) => v === MISSING) ? MISSING : `${values.join(' / ')}${unit}`;

/**
 * Say what the collectors measured of a device in its newest poll.
 *
 * @param row - The device's row of the latency answer; undefined while there is none.
 * @returns The words of the cell.
 */
export function delayWords(row: DelayRow | undefined): DelayWords {
	// A collector that measured nothing here says nothing of the device: it has no place in the cell.
	const seen = (row?.positions ?? []).filter((p) => p.loss_percent !== null || p.delay_ms !== null);
	if (seen.length === 0)
		return { loss: MISSING, delay: MISSING, from: 'no collector has a fresh reading' };
	const loss = seen.map((p) =>
		p.loss_percent === null ? MISSING : String(Math.round(p.loss_percent))
	);
	const delay = seen.map((p) => delayText(p.delay_ms));
	return {
		loss: joined(loss, '% loss'),
		delay: joined(delay, ' ms'),
		from: `from ${seen.map((p) => p.position).join(' / ')}`
	};
}
