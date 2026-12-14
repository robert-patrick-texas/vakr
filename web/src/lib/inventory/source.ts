/**
 * The inventory source, such as hirdir: who adds vakr's records, and where each one is changed
 * (META-020, E.43 #16, #20, #23).
 *
 * The session answer names the source and the address of its page for each
 * kind of record. With a source, the pages leave out what the API would
 * refuse, and link to the record there instead.
 *
 * @example
 * ```ts
 * sourceHref('site', site.hid); // 'https://hirdir.example.net/geography/site/…', or null
 * ```
 *
 * @packageDocumentation
 */
import { session } from '#lib/api/session.svelte.ts';
import type { InventorySourceOut } from '#lib/api/types.ts';

/**
 * The source that adds the records.
 *
 * @returns It, or `null` when vakr works alone and admins add them.
 */
export function inventorySource(): InventorySourceOut | null {
	return session.info?.inventory_source ?? null;
}

/**
 * The page of a record in the source.
 *
 * @param kind - `region`, `site`, `circuit`, or the form of a device; a device without one is
 *   `single`.
 * @param hid - The record's key there.
 * @returns The address, or `null` without a source, its address, or a key.
 */
export function sourceHref(
	kind: string | null | undefined,
	hid: string | null | undefined
): string | null {
	const start = inventorySource()?.pages[kind ?? 'single'];
	return start && hid ? `${start}${encodeURIComponent(hid)}` : null;
}

/**
 * Write names as one list for a sentence.
 *
 * @param names - Such as `['Name', 'Site']`.
 * @returns Such as `name and site`; a name in capitals stays so.
 */
export function listed(names: string[]): string {
	const plain = names.map((n) =>
		/^[A-Z][a-z]/.test(n) ? n.charAt(0).toLowerCase() + n.slice(1) : n
	);
	return new Intl.ListFormat('en').format(plain);
}
