/**
 * The number boxes of a device's interface tables: read what was typed and build one change (E.49).
 *
 * A person types a number from 0 to 1,000,000 in a box, or empties it to clear the number. A lower
 * number comes first inside the interface's tier, after sticky and WAN circuits (E.42 #4). The page
 * sends only the numbers that differ from the ones it showed, in one request, all or nothing
 * (E.49 #12), and with them every number that it showed when the typing began (E.56 #18, E.59 #14):
 * a number says where an interface stands among the others, so another person's change to any of
 * them makes the typed one mean something else. The API checks every number again.
 *
 * @example
 * ```ts
 * orderChange({ a: '10', b: '' }, { a: null, b: null }); // { body: { a: 10 }, invalid: [] }
 * ```
 *
 * @packageDocumentation
 */
import type { InterfaceListRow } from '#lib/api/types.ts';

/** The range of a number on every way in (E.49 #13). */
export const ORDER_RANGE = { min: 0, max: 1_000_000 } as const;

/**
 * Read a typed number.
 *
 * @param text - What the box holds.
 * @returns The number, `null` for an empty box, or `undefined` when it is not a whole number in range.
 */
export function readNumber(text: string): number | null | undefined {
	const t = text.trim();
	if (t === '') return null;
	if (!/^[0-9]+$/.test(t)) return undefined;
	const n = Number(t);
	return n <= ORDER_RANGE.max ? n : undefined;
}

/**
 * Note the numbers that the page shows, and keep those noted before.
 *
 * The first number noted for an interface stays, so a refresh of the page in the meantime
 * does not hide that somebody else changed it.
 *
 * @param rows - The rows that the tables show now.
 * @param before - What was noted since the typing began.
 * @returns Interface UUID to its number.
 */
export function numbersSeen(
	rows: readonly Pick<InterfaceListRow, 'ref' | 'display_rank'>[],
	before: Record<string, number | null> = {}
): Record<string, number | null> {
	const now = Object.fromEntries(rows.map((r) => [r.ref.interface_id, r.display_rank ?? null]));
	return { ...now, ...before };
}

/**
 * Build the change of the numbers typed so far.
 *
 * @param typed - Interface UUID to what its box holds, for each box a person changed.
 * @param seen - Interface UUID to the number the page showed when the typing began.
 * @returns The body's `interfaces` (only what differs), and the UUIDs whose box is not valid.
 */
export function orderChange(
	typed: Record<string, string>,
	seen: Record<string, number | null>
): { body: Record<string, number | null>; invalid: string[] } {
	const body: Record<string, number | null> = {};
	const invalid: string[] = [];
	for (const [id, text] of Object.entries(typed)) {
		const n = readNumber(text);
		if (n === undefined) invalid.push(id);
		else if (n !== (seen[id] ?? null)) body[id] = n;
	}
	return { body, invalid };
}

/**
 * Count the numbers that would be lost with the page: those that differ from what it showed, and
 * those that are not valid.
 *
 * @param typed - Interface UUID to what its box holds, for each box a person changed.
 * @param seen - Interface UUID to the number the page showed when the typing began.
 * @returns How many; 0 when each box holds its old number again.
 */
export function unsavedNumbers(
	typed: Record<string, string>,
	seen: Record<string, number | null>
): number {
	const { body, invalid } = orderChange(typed, seen);
	return Object.keys(body).length + invalid.length;
}
