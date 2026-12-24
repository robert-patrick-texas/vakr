/**
 * Volumes of traffic in words (RATE-004; Appendix E.60 #13, E.63 #24).
 *
 * Decimal units, as the rates have. A volume that was not measured is `—`, never 0 (invariant 1).
 *
 * @packageDocumentation
 */
import { threeDigits } from './units.ts';

const UNITS = [
	[1e15, 'PB'],
	[1e12, 'TB'],
	[1e9, 'GB'],
	[1e6, 'MB'],
	[1e3, 'kB']
] as const;

/**
 * Format a number of octets.
 *
 * @param octets - The octets, or null when none was measured.
 * @returns Such as `2.38 TB`, `950 bytes` or `—`.
 */
export function byteSize(octets: number | null): string {
	if (octets === null || !Number.isFinite(octets)) return '—';
	for (const [scale, unit] of UNITS)
		if (octets >= scale) return `${threeDigits(octets / scale)} ${unit}`;
	return `${Math.round(octets)} bytes`;
}

/**
 * Say how much of a window was not measured.
 *
 * @param minutes - Minutes without a measurement.
 * @returns Such as `30 min`, `2.5 h` or `3.0 days`; empty for under half a minute.
 */
export function unmeasured(minutes: number): string {
	if (minutes < 0.5) return '';
	if (minutes < 120) return `${Math.round(minutes)} min`;
	if (minutes < 48 * 60) return `${(minutes / 60).toFixed(1)} h`;
	return `${(minutes / 1440).toFixed(1)} days`;
}
