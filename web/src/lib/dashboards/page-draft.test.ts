/**
 * The sections of a page in the editor: their order, copies, and Undo (UI-004; E.63 #11).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { newDraft } from './editor.ts';
import { PageDraft } from './page-draft.svelte.ts';

/**
 * A page with four sections.
 *
 * @returns The page and the keys of its sections.
 */
function fourSections() {
	const page = new PageDraft(newDraft());
	const keys = (['counts', 'events', 'health', 'browse'] as const).map((kind) => page.add(kind));
	return { page, keys };
}
const kinds = (page: PageDraft) => page.draft.widgets.map((w) => w.kind);

describe('PageDraft (E.63 #11)', () => {
	it('moves a section to a place, and stops at the ends', () => {
		const { page, keys } = fourSections();
		expect(page.moveTo(keys[0] ?? '', 2)).toBe(2);
		expect(kinds(page)).toEqual(['events', 'health', 'counts', 'browse']);
		expect(page.moveTo(keys[0] ?? '', 99)).toBe(3);
		expect(page.moveTo(keys[0] ?? '', -5)).toBe(0);
		expect(kinds(page)).toEqual(['counts', 'events', 'health', 'browse']);
	});

	it('leaves the place of a section that is taken off, and puts it back there', () => {
		const { page, keys } = fourSections();
		page.setGone(keys[1] ?? '', true);
		expect(kinds(page)).toEqual(['counts', 'health', 'browse']);
		expect(page.moveTo(keys[3] ?? '', 0)).toBe(0);
		expect(kinds(page)).toEqual(['browse', 'counts', 'health']);
		page.setGone(keys[1] ?? '', false);
		expect(kinds(page)).toEqual(['browse', 'counts', 'events', 'health']);
	});

	it('counts a drop among the sections that are on the page', () => {
		const { page, keys } = fourSections();
		page.setGone(keys[0] ?? '', true);
		// Dropped after "health", which is the third entry and the second on the page.
		expect(page.dropAt(keys[3] ?? '', 3)).toBe(2);
		expect(page.dropAt(keys[3] ?? '', 1)).toBe(0);
	});

	it('copies a section right after it, as one of its own', () => {
		const { page, keys } = fourSections();
		const copy = page.copy(keys[0] ?? '');
		const made = page.entries.find((e) => e.key === copy);
		if (made) made.widget.title = 'Mine';
		expect(kinds(page)).toEqual(['counts', 'counts', 'events', 'health', 'browse']);
		expect(page.draft.widgets.map((w) => w.title).slice(0, 2)).toEqual(['Counts by state', 'Mine']);
	});

	it('previews the complete sections alone', () => {
		const { page } = fourSections();
		page.add('bands');
		expect(page.shown).toHaveLength(5);
		expect(page.ready).toHaveLength(4);
	});
});
