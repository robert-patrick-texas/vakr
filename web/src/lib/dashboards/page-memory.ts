/**
 * What a reader chose on a custom page, kept while the page is open (Appendix E.63 #2, #14).
 *
 * A section that is far from the window is taken away, and another device's page is drawn anew. The
 * choices of the reader stay: they are kept for the page, under the key of the section. A section that moves
 * takes its choices along.
 *
 * @example
 * ```ts
 * setPageMemory(); // in the page
 * setSectionKey(() => section.key); // in the frame of a section
 * const normal = remembered('normal', false); // in the section, while it initialises
 * normal.value = true;
 * ```
 *
 * @packageDocumentation
 */
import { getContext, setContext } from 'svelte';
import { SvelteMap } from 'svelte/reactivity';

const PAGE = Symbol('vakr.page-memory');
const SECTION = Symbol('vakr.section-key');

/** One choice of the reader. */
export interface Remembered<T> {
	value: T;
}

/** Start the memory of the calling page. */
export function setPageMemory(): void {
	setContext(PAGE, new SvelteMap<string, unknown>());
}

/**
 * Name the section around the components inside the calling one.
 *
 * @param read - Returns the key of the section, which it keeps when it moves.
 */
export function setSectionKey(read: () => string): void {
	setContext(SECTION, read);
}

/**
 * A choice of the reader on the section around the calling component.
 *
 * @param name - Names the choice in its section.
 * @param first - What holds before the reader chooses.
 * @param about - What the choice belongs to beside the section, such as the device of the page.
 * @returns The choice; setting it keeps it.
 */
export function remembered<T>(
	name: string,
	first: T,
	about: () => string = () => ''
): Remembered<T> {
	const kept =
		getContext<SvelteMap<string, unknown> | undefined>(PAGE) ?? new SvelteMap<string, unknown>();
	const section = getContext<(() => string) | undefined>(SECTION) ?? (() => '');
	const key = () => [section(), name, about()].join('\n');
	return {
		get value() {
			return kept.has(key()) ? (kept.get(key()) as T) : first;
		},
		set value(next: T) {
			kept.set(key(), next);
		}
	};
}
