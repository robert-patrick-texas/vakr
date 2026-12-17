/**
 * A WAN circuit's type and rates in words (META-007, E.41 #12).
 *
 * Rates are as the interface sees them: traffic is downloaded into an
 * interface and uploaded out of it. A blank rate takes the circuit's port
 * speed; the API leaves it blank.
 *
 * @example
 * ```ts
 * circuitRates(500, 50, null); // '500 Mb/s down (in), 50 Mb/s up (out)'
 * circuitRates(null, 40, 1000); // '1,000 Mb/s down (in), 40 Mb/s up (out)'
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
 * Say what a circuit carries in each direction: a blank rate takes the port speed (E.41 #12).
 *
 * @param down - Download rate in Mb/s, into the interface.
 * @param up - Upload rate in Mb/s, out of the interface.
 * @param port - The circuit's port speed in Mb/s.
 * @returns Both rates with their directions, one for both directions, or `—`.
 */
export function circuitRates(down: number | null, up: number | null, port: number | null): string {
	const into = down ?? port;
	const out = up ?? port;
	if (into === null && out === null) return megabits(null);
	if (into === out) return `${megabits(into)} in both directions`;
	return `${megabits(into)} down (in), ${megabits(out)} up (out)`;
}
