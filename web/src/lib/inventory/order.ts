/**
 * The number boxes of a device's interface tables: read what was typed and build one change (E.49).
 *
 * A person types a number from 0 to 1,000,000 in a box, or empties it to clear the number. A lower
 * number comes first inside the interface's tier, after sticky and WAN circuits (E.42 #4). The page
 * sends only the numbers that differ from the stored ones, in one request, all or nothing
 * (E.49 #12). The API checks every number again.
 *
 * @example
 * ```ts
 * orderChange({ a: '10', b: '' }, { a: null, b: null }); // { body: { a: 10 }, invalid: [] }
 * ```
 *
 * @packageDocumentation
 */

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
 * Build the change of the numbers typed so far.
 *
 * @param typed - Interface UUID to what its box holds, for each box a person changed.
 * @param stored - Interface UUID to its stored number, for the same interfaces.
 * @returns The body's `interfaces` (only what differs), and the UUIDs whose box is not valid.
 */
export function orderChange(
	typed: Record<string, string>,
	stored: Record<string, number | null>
): { body: Record<string, number | null>; invalid: string[] } {
	const body: Record<string, number | null> = {};
	const invalid: string[] = [];
	for (const [id, text] of Object.entries(typed)) {
		const n = readNumber(text);
		if (n === undefined) invalid.push(id);
		else if (n !== (stored[id] ?? null)) body[id] = n;
	}
	return { body, invalid };
}
