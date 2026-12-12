/**
 * Every page of a list that a page shows as a whole, such as the region tree (E.19, E.26).
 *
 * @packageDocumentation
 */

/** Pages of 500 rows in 10,000, the most regions or sites that a list reads (E.26). */
export const MAX_PAGES = 20;

/** The parts of a page answer that `everyPage` reads. */
interface PageOf<T> {
	items: T[];
	page: { next_cursor: string | null };
}

/**
 * Read a list page by page. A record that changes its place between two reads can come twice;
 * only the first is kept.
 *
 * @param read - Reads the page at a cursor; `null` is the first.
 * @returns Every row, in the API's order.
 */
export async function everyPage<T extends { id: string }>(
	read: (cursor: string | null) => Promise<PageOf<T>>
): Promise<{ items: T[] }> {
	const rows = new Map<string, T>();
	let cursor: string | null = null;
	for (let n = 0; n < MAX_PAGES; n++) {
		const answer: PageOf<T> = await read(cursor);
		for (const row of answer.items) if (!rows.has(row.id)) rows.set(row.id, row);
		cursor = answer.page.next_cursor;
		if (cursor === null) break;
	}
	return { items: [...rows.values()] };
}
