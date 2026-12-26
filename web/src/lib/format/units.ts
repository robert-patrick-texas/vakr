/**
 * Network units with SI prefixes (decimal, 1000): `kb/s`, `Mb/s`, `Gb/s`, as in the API's texts.
 * Graphs show the unit their answer names, such as `Mbit/s` (12.6, E.31 #10).
 *
 * Rates in API answers are bits per second (rankings) or arrive with the
 * API's own display text (`Reading.text`). Where the page formats a number
 * itself, these functions do it, and a missing value stays `—`, never 0
 * (invariant 1).
 *
 * @example
 * ```ts
 * bitRate(1_250_000); // '1.25 Mb/s'
 * ```
 *
 * @packageDocumentation
 */

const DASH = '—';
/** `under 0.1%`, with a space that does not break: a narrow column keeps it on one line. */
const UNDER_A_TENTH = 'under\xa00.1%';
const PREFIXES = [
	[1e12, 'Tb/s'],
	[1e9, 'Gb/s'],
	[1e6, 'Mb/s'],
	[1e3, 'kb/s']
] as const;

/**
 * Format a number with three significant digits.
 *
 * @param value - The number.
 * @returns Such as `1.25`, `12.5`, `125`.
 */
export function threeDigits(value: number): string {
	const abs = Math.abs(value);
	// By what the number reads once it is rounded: 99.97 reads "100", as in the API's texts.
	if (abs >= 99.95) return value.toFixed(0);
	if (abs >= 9.995) return value.toFixed(1);
	return value.toFixed(2);
}

/**
 * Format bits per second with an SI prefix.
 *
 * @param bps - Bits per second, or `null` when unknown.
 * @returns Such as `950 b/s`, `1.25 Mb/s`, or `—`.
 */
export function bitRate(bps: number | null | undefined): string {
	if (bps === null || bps === undefined || !Number.isFinite(bps)) return DASH;
	for (const [scale, unit] of PREFIXES) {
		// 999.97 Mb/s reads "1.00 Gb/s", as in the API's texts.
		if (Math.abs(bps) >= scale * 0.9995) return `${threeDigits(bps / scale)} ${unit}`;
	}
	return `${threeDigits(bps)} b/s`;
}

/**
 * Format a percentage. A share above 0 and below a tenth of a percent reads `under 0.1%`, as in the
 * API's texts, so that it never reads as none (E.73 #1).
 *
 * @param pct - Percent (0–100, may exceed 100), or `null`.
 * @param digits - How the number is written: three digits, or as the caller says.
 * @returns Such as `42.1%`, or `—`.
 */
export function percent(
	pct: number | null | undefined,
	digits: (value: number) => string = threeDigits
): string {
	if (pct === null || pct === undefined || !Number.isFinite(pct)) return DASH;
	return pct > 0 && pct < 0.1 ? UNDER_A_TENTH : `${digits(pct)}%`;
}

/**
 * Format the use of a capacity with one decimal, as the API writes it.
 *
 * @param pct - Percent of the capacity, or `null`.
 * @returns Such as `5.3%`, `100.4%`, `under 0.1%`, or `—`.
 */
export const usePercent = (pct: number | null | undefined): string =>
	percent(pct, (value) => value.toFixed(1));

/**
 * Tell whether any use is over its capacity (E.54 #4).
 *
 * @param use - Percent of the capacity in each direction; anything but a number is not known.
 * @returns True when a known one is over 100%.
 */
export function overCapacity(use: readonly unknown[]): boolean {
	return use.some((pct) => typeof pct === 'number' && pct > 100);
}

/** From this share of the capacity a use is marked ▲, and from the next one ■ (E.59). */
export const HIGH_USE_PCT = 80;
export const FULL_USE_PCT = 95;

/**
 * How near a use is to the capacity (RATE-008, E.59 #3).
 *
 * @param pct - Percent of the capacity; anything but a number is not known, and has no level.
 * @returns `high` from 80%, `full` from 95%, `over` above 100%, else `null`.
 */
export function useLevel(pct: unknown): 'high' | 'full' | 'over' | null {
	if (typeof pct !== 'number' || !Number.isFinite(pct)) return null;
	if (pct > 100) return 'over';
	// As the text rounds it, so that "95.0%" never has the mark of less.
	const shown = Math.round(pct * 10) / 10;
	return shown >= FULL_USE_PCT ? 'full' : shown >= HIGH_USE_PCT ? 'high' : null;
}

/**
 * Format how many in a million: with its decimals while it is small, so that a few never read
 * as none (E.54 #5).
 *
 * @param n - The rate, or `null` when unknown.
 * @returns Such as `0.25`, `12.3`, `12,346`, `under 0.01`, `0` for none, or `—`.
 */
export function perMillion(n: number | null | undefined): string {
	if (n === null || n === undefined || !Number.isFinite(n) || n === 0 || n >= 100) return count(n);
	return n < 0.005 ? 'under 0.01' : threeDigits(n);
}

/**
 * Format an integer count with thousands separators.
 *
 * @param n - The count, or `null`.
 * @returns Such as `12,345`, or `—`.
 */
export function count(n: number | null | undefined): string {
	if (n === null || n === undefined || !Number.isFinite(n)) return DASH;
	return Math.round(n).toLocaleString('en-US');
}
