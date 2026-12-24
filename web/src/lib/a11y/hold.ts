/**
 * Keep what the reader works on in its place while the page above it changes (UI-011, E.59 #11).
 *
 * The first tick in a list opens the panel that changes the ticked rows, above the
 * list. Without this the rows would move down under the pointer.
 *
 * @example
 * ```ts
 * void holdInPlace(document.activeElement, () => (used = true));
 * ```
 *
 * @packageDocumentation
 */
import { tick } from 'svelte';

/**
 * Make a change, then scroll so that an element stands where it stood, as far as the page scrolls.
 *
 * @param element - What stays in place; with none, only the change is made.
 * @param change - The change.
 */
export async function holdInPlace(element: Element | null, change: () => void): Promise<void> {
	const before = element?.getBoundingClientRect().top;
	change();
	if (element === null || before === undefined) return;
	await tick();
	window.scrollBy(0, element.getBoundingClientRect().top - before);
}
