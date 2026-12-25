/**
 * The names that a page shows now, so that each one is cut only where it reads like another one (UI-011;
 * Appendix E.62 #14).
 *
 * Every name in a narrow place notes itself while it is on the page. What the names share can go, and what
 * tells them apart stays (`format/name-parts.ts`).
 *
 * @packageDocumentation
 */
import { untrack } from 'svelte';
import { SvelteMap } from 'svelte/reactivity';
import { nameParts, type NameParts } from '#lib/format/name-parts.ts';

/** What a name is the name of: only names of one kind are compared. */
export type NameKind = 'device' | 'circuit' | 'site';

/** The names of one kind on the page. */
class Shown {
	/** How many places show each name. */
	readonly #places = new SvelteMap<string, number>();
	readonly #parts = $derived(nameParts(this.#places.keys()));

	/**
	 * Note a name while a component shows it.
	 *
	 * @param name - The name.
	 * @returns A function that ends it.
	 */
	note(name: string): () => void {
		const add = (n: number) =>
			untrack(() => {
				const places = (this.#places.get(name) ?? 0) + n;
				if (places > 0) this.#places.set(name, places);
				else this.#places.delete(name);
			});
		add(1);
		return () => add(-1);
	}

	/**
	 * The parts of a name, beside the others on the page.
	 *
	 * @param name - The name.
	 * @returns Its parts; as if it stood alone until it is noted.
	 */
	partsOf(name: string): NameParts {
		return (this.#parts.get(name) ?? nameParts([name]).get(name)) as NameParts;
	}
}

/** The names on the page by their kind. */
export const shownNames: Record<NameKind, Shown> = {
	device: new Shown(),
	circuit: new Shown(),
	site: new Shown()
};
