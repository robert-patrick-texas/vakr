/**
 * A WAN circuit's type and rates in words (META-007, E.41 #12).
 *
 * Rates are as the interface sees them: traffic is downloaded into an
 * interface and uploaded out of it. One rate alone counts in both
 * directions; the API leaves the other one blank.
 *
 * @example
 * ```ts
 * circuitRates(500, 50); // '500 Mb/s down (in), 50 Mb/s up (out)'
 * ```
 *
 * @packageDocumentation
 */
import type { AnnotationPatch } from '#lib/api/types.ts';

/** A circuit's type that a person can pick in vakr. */
export type CircuitType = NonNullable<AnnotationPatch['circuit_type']>;

/** Every circuit type (E.41) as a person reads it. */
export const CIRCUIT_TYPES: Record<CircuitType, string> = {
	internet: 'Internet',
	mpls: 'MPLS',
	point_to_point: 'Point to point',
	dark_fiber: 'Dark fiber',
	wavelength: 'Wavelength',
	voice: 'Voice',
	other: 'Other'
};

/**
 * Say what type a circuit is. hirdir's list can be edited, so a type that is not vakr's own
 * is shown as hirdir writes it (E.43, decision 27).
 *
 * @param type - The type, or `null` when not set.
 * @returns Such as `Point to point`, or `—`.
 */
export function circuitType(type: string | null): string {
	if (type === null) return '—';
	return Object.hasOwn(CIRCUIT_TYPES, type) ? CIRCUIT_TYPES[type as CircuitType] : type;
}

/**
 * Format a rate that a person typed, with every digit of it.
 *
 * @param mbps - Megabits per second, or `null` when not set.
 * @returns Such as `155.52 Mb/s`, or `—`.
 */
export function megabits(mbps: number | null): string {
	return mbps === null ? '—' : `${mbps.toLocaleString('en-US')} Mb/s`;
}

/**
 * Say what a circuit is limited to, and in which direction.
 *
 * @param down - Download rate in Mb/s, into the interface.
 * @param up - Upload rate in Mb/s, out of the interface.
 * @returns Both rates with their directions, one for both directions, or `—`.
 */
export function circuitRates(down: number | null, up: number | null): string {
	const one = down ?? up;
	if (one === null) return megabits(null);
	if (down === null || up === null || down === up) return `${megabits(one)} in both directions`;
	return `${megabits(down)} down (in), ${megabits(up)} up (out)`;
}
