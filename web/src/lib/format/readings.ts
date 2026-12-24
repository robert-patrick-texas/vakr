/**
 * The parts of a value's text in a table cell (12.5, RATE-008, E.59 #1).
 *
 * The API adds what a reader must know about a value in brackets after it:
 * `500 Mb/s (circuit rate)`, `12.3 Mb/s (stale)`. A narrow cell may break
 * before the brackets, and never between a number and its unit.
 *
 * @example
 * ```ts
 * parted('500 Mb/s (circuit rate)'); // ['500 Mb/s', '(circuit rate)']
 * ```
 *
 * @packageDocumentation
 */

/**
 * Part a value from what the API says of it in brackets.
 *
 * @param text - A reading's text.
 * @returns The value, and the brackets with what is in them, or `null`.
 */
export function parted(text: string): [value: string, note: string | null] {
	const at = text.indexOf(' (');
	return at < 1 ? [text, null] : [text.slice(0, at), text.slice(at + 1)];
}
