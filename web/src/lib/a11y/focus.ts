/**
 * Keeping the keyboard's place when the element that has it goes away (UI-011, WEB-T08).
 *
 * @packageDocumentation
 */
import { tick } from 'svelte';

/**
 * Move the focus to an element that the last change put on the page.
 *
 * @param id - Its ID.
 */
export async function focusOn(id: string): Promise<void> {
	await tick();
	document.getElementById(id)?.focus();
}
