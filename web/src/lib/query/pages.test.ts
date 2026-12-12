/**
 * Reading every page of a short list (E.19, E.26).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { MAX_PAGES, everyPage } from './pages.ts';

describe('E.19, E.26: every page of a list', () => {
	it('joins the pages in order', async () => {
		const pages: Record<string, { items: number[]; page: { next_cursor: string | null } }> = {
			first: { items: [1, 2], page: { next_cursor: 'b' } },
			b: { items: [3], page: { next_cursor: null } }
		};
		const all = await everyPage(
			async (cursor) => pages[cursor ?? 'first'] ?? { items: [], page: { next_cursor: null } }
		);
		expect(all).toEqual({ items: [1, 2, 3] });
	});

	it('stops at its bound', async () => {
		let reads = 0;
		const all = await everyPage(async () => ({ items: [reads++], page: { next_cursor: 'more' } }));
		expect([reads, all.items.length]).toEqual([MAX_PAGES, MAX_PAGES]);
	});
});
