/**
 * A form that asks before a person leaves it with something unsaved (UI-011, DB-003; Appendix E.58
 * #18).
 *
 * A form calls `guardUnsaved` while it initialises. The question comes for a link, the browser's
 * Back, a search from the bar, a reload and a closed tab; the browser words the last two itself.
 * A change of the same page, such as another range, keeps the form and asks nothing; the page of another
 * device does not keep it. A form that goes with another part of its address, such as a new page that is a copy of
 * another one, says so with `stays`. The way to the sign-in page asks nothing either: the session has ended by
 * then, and nothing could be saved. `leaving.svelte.ts` asks, for the forms and for the boxes that are changed in
 * place, so a page with both asks once.
 *
 * @example
 * ```ts
 * guardUnsaved(() => JSON.stringify(draft) !== JSON.stringify(before));
 * ```
 *
 * @packageDocumentation
 */
import { onDestroy } from 'svelte';
import { askFor, sameThing, type OpenForm } from './leaving.svelte.ts';

/**
 * Tell whether two drafts of a form differ.
 *
 * @param now - What the form holds.
 * @param before - What it held when it opened.
 * @returns True once a person has changed something, until it is changed back or saved.
 */
export function changed(now: object, before: object): boolean {
	return JSON.stringify(now) !== JSON.stringify(before);
}

/**
 * Ask before the calling component is taken away with something unsaved.
 *
 * @param unsaved - Tells whether there is any.
 * @param expected - Tells that a navigation is the form's own, such as the one after a retirement.
 * @param stays - Tells whether the form is still there at another address of the same page.
 */
export function guardUnsaved(
	unsaved: OpenForm['unsaved'],
	expected: OpenForm['expected'] = () => false,
	stays: OpenForm['stays'] = sameThing
): void {
	onDestroy(askFor({ unsaved, expected, stays }));
}
