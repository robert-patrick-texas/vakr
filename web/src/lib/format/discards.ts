/**
 * The dropped packets of an interface row, where the API gives them (E.57, E.58 #15).
 *
 * An API without them leaves the field out, and the pages then show no figure for drops. That is
 * not the same as none: the errors graph says that vakr does not count them there.
 *
 * @packageDocumentation
 */
import type { InterfaceRow, Reading } from '#lib/api/types.ts';

/**
 * Read a row's dropped packets.
 *
 * @param current - The row's current values.
 * @returns Such as `0/12` (in/out since the sample before); null where the API has no such field.
 */
export function discardsOf(current: InterfaceRow & { discards?: Reading | null }): Reading | null {
	return current.discards ?? null;
}
