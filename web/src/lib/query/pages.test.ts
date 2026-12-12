/**
 * Reading every page of a short list (E.19, E.26).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { MAX_PAGES, everyPage } from './pages.ts';

describe('E.19, E.26: every page of a list', () => {
	const page = (ids: number[], next_cursor: string | null) => ({
		items: ids.map((n) => ({ id: String(n) })),
		page: { next_cursor }
	});

	it('joins the pages in order, with one row for each record', async () => {
		// A record renamed between two reads can stand on both pages.
		const pages: Record<string, ReturnType<typeof page>> = {
			first: page([1, 2], 'b'),
			b: page([2, 3], null)
		};
		const all = await everyPage(async (cursor) => pages[cursor ?? 'first'] ?? page([], null));
		expect(all.items.map((r) => r.id)).toEqual(['1', '2', '3']);
	});

	it('stops at its bound', async () => {
		let reads = 0;
		const all = await everyPage(async () => page([reads++], 'more'));
		expect([reads, all.items.length]).toEqual([MAX_PAGES, MAX_PAGES]);
	});
});
