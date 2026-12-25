/**
 * Ask before a person leaves a page with text that is not saved (UI-011, DB-003; Appendix E.58
 * #18).
 *
 * A form calls `guardUnsaved` while it initialises. The question comes for a link, the browser's
 * Back, a search from the bar, a reload and a closed tab; the browser words the last two itself.
 * A change of the same page, such as another range, keeps the form and asks nothing. A form that goes
 * with a part of its address, such as a new page that is a copy of another one, says so with `stays`. The
 * way to the sign-in page asks nothing either: the session has ended by then, and nothing could be saved.
 *
 * @example
 * ```ts
 * guardUnsaved(() => JSON.stringify(draft) !== JSON.stringify(before));
 * ```
 *
 * @packageDocumentation
 */
import { beforeNavigate } from '$app/navigation';

/** What SvelteKit tells of a navigation before it starts. */
type Going = Parameters<Parameters<typeof beforeNavigate>[0]>[0];

/** The question. */
export const LEAVE = 'Leave this page? What you typed is not saved.';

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
 * Ask before the calling component's page is left with unsaved text.
 *
 * @param unsaved - Tells whether there is any.
 * @param expected - Tells that a navigation is the form's own, such as the one after a retirement.
 * @param stays - Tells whether the form is still there at another address of the same page.
 */
export function guardUnsaved(
	unsaved: () => boolean,
	expected: (going: Going) => boolean = () => false,
	stays: (to: URL, from: URL) => boolean = () => true
): void {
	beforeNavigate((going) => {
		const { from, to } = going;
		const same =
			to !== null &&
			from !== null &&
			to.url.pathname === from.url.pathname &&
			stays(to.url, from.url);
		if (same || to?.url.pathname === '/login' || !unsaved() || expected(going)) return;
		// The page itself goes: a cancel makes the browser ask in its own words.
		if (going.type === 'leave') going.cancel();
		else if (!confirm(LEAVE)) going.cancel();
	});
}
