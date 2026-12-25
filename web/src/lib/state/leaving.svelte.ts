/**
 * The one way to leave a page that holds something unsaved (UI-011, DB-003; Appendix E.58 #18, E.62 #24,
 * E.63 #30).
 *
 * Two kinds of things hold a page. A form, such as the page editor or the state of a device, asks a question.
 * A box that is changed in place saves first. Both are asked here, at one place, so a page with both asks once.
 *
 * A value that is changed in place is saved when its box is left. The way that a person takes then, such as
 * a link or another device in a list, must not take the box away before vakr has answered. So a way that
 * would take a box away is held: each box saves first, and the way is taken once nothing would be lost.
 * Where a text is not saved, the page stays, the box says why, and the person may leave all the same.
 *
 * The browser's Back does not leave the box by itself, so nothing is saved for it: the page stays and asks.
 * A reload and a closed tab ask in the browser's own words. The way to the sign-in page is never held: the
 * session has ended by then, and nothing could be saved.
 *
 * @example
 * ```ts
 * void leaveFor(() => goto(href)); // at once, or when the open box is saved
 * ```
 *
 * @packageDocumentation
 */
import { beforeNavigate, goto } from '$app/navigation';
import { SvelteSet } from 'svelte/reactivity';

/** A box that is asked before it is taken away. */
export interface OpenBox {
	/** The UUID of the record that it was opened on. */
	record: () => string | null;
	/** Save what it holds; true when nothing of it would be lost. */
	settle: () => Promise<boolean>;
	/** Whether it holds a text that vakr has not confirmed. */
	unsaved: () => boolean;
	/** Whether a save is on its way. */
	busy: () => boolean;
	/** The person gave the text up: it is not sent any more. */
	drop: () => void;
}

/** What SvelteKit tells of a navigation before it starts. */
export type Going = Parameters<Parameters<typeof beforeNavigate>[0]>[0];

/** A form that asks before it is taken away. Nothing of it is saved by leaving. */
export interface OpenForm {
	/** Whether it holds something that is not saved. */
	unsaved: () => boolean;
	/** A navigation is the form's own, such as the one after a save. */
	expected: (going: Going) => boolean;
	/** The form is still there at another address of the same page. */
	stays: (to: URL, from: URL) => boolean;
}

/** The question of a form. */
export const LEAVE = 'Leave this page? What you typed is not saved.';

/** Whether a way is held: no; while the boxes save; or because a text is not saved. */
export type Held = 'no' | 'asking' | 'stayed';

const boxes = new SvelteSet<OpenBox>();
const forms = new SvelteSet<OpenForm>();
const state = $state<{ held: Held }>({ held: 'no' });
let way: (() => void) | null = null;

/** What the boxes and the lists around them need to know. */
export const leaving = {
	/**
	 * Whether a way is held.
	 *
	 * @returns The step that it is at.
	 */
	get held(): Held {
		return state.held;
	},
	/**
	 * Whether a box is open anywhere on the page.
	 *
	 * @returns True until the last one is closed.
	 */
	get open(): boolean {
		return boxes.size > 0;
	},
	/**
	 * The records that have an open box.
	 *
	 * @returns Their UUIDs.
	 */
	get records(): (string | null)[] {
		return [...boxes].map((box) => box.record());
	}
};

/**
 * Hold every way that would take a box away.
 *
 * @param box - The box that opened.
 * @returns A function that ends it, once the box is closed.
 */
export function holdFor(box: OpenBox): () => void {
	boxes.add(box);
	return () => {
		boxes.delete(box);
		if (boxes.size === 0 && state.held === 'stayed') stay(null, 'no');
	};
}

/**
 * Ask before a form is taken away.
 *
 * @param form - The form.
 * @returns A function that ends it, once the form is gone.
 */
export function askFor(form: OpenForm): () => void {
	forms.add(form);
	return () => void forms.delete(form);
}

/**
 * Tell whether an address shows the same thing: the same page, and on a page for any device the same device.
 *
 * @param to - The address that is next.
 * @param from - The address of now.
 * @returns True for another range, view or order.
 */
export const sameThing = (to: URL, from: URL): boolean =>
	to.pathname === from.pathname &&
	to.searchParams.get('device') === from.searchParams.get('device');

/**
 * Note the way that waits.
 *
 * @param next - The way; null for none.
 * @param held - The step that it is at.
 */
function stay(next: (() => void) | null, held: Held): void {
	way = next;
	state.held = held;
}

const some = (what: (box: OpenBox) => boolean): boolean => [...boxes].some(what);

/** Take the way that waits, whatever is not saved. */
export function leaveNow(): void {
	const next = way;
	stay(null, 'no');
	for (const box of [...boxes]) {
		box.drop();
		boxes.delete(box);
	}
	next?.();
}

/**
 * Take a way that takes a box away, once every box is saved. The newest way chosen is the one taken.
 *
 * @param next - Takes the way.
 */
export async function leaveFor(next: () => void): Promise<void> {
	if (!some((box) => box.unsaved())) {
		next();
		return;
	}
	const asked = state.held === 'asking';
	stay(next, 'asking');
	if (asked) return;
	const saved = await Promise.all([...boxes].map((box) => box.settle()));
	// The person took the way in the meantime, without the answer.
	if (way === null) return;
	if (saved.every(Boolean)) leaveNow();
	else state.held = 'stayed';
}

/**
 * Leave every page, as **Sign out** does: a form asks, and an open box is saved first. Nothing can be saved
 * once the session has ended.
 *
 * @param next - Ends the session.
 */
export function leaveAll(next: () => void): void {
	if (![...forms].some((form) => form.unsaved())) {
		void leaveFor(next);
	} else if (confirm(LEAVE)) {
		stay(next, 'asking');
		leaveNow();
	}
}

/**
 * Find the forms that a navigation would take away with something unsaved.
 *
 * @param going - The navigation.
 * @returns The forms.
 */
function lost(going: Going): OpenForm[] {
	const [from, to] = [going.from?.url, going.to?.url];
	return [...forms].filter((form) => {
		const here = from && to && from.pathname === to.pathname && form.stays(to, from);
		return !here && form.unsaved() && !form.expected(going);
	});
}

/**
 * Hold a navigation for the boxes, and take it once they are saved.
 *
 * @param going - The navigation.
 */
function wait(going: Going): void {
	const { from, to } = going;
	going.cancel();
	const again = () => {
		if (going.type === 'popstate') history.go(going.delta);
		else if (going.willUnload && to) location.assign(to.url);
		// The page of another device is the same page: the keyboard and the place stay (E.63 #14).
		else if (to) void goto(to.url, { reset: from?.url.pathname !== to.url.pathname });
	};
	// Nobody left the box for Back: half a sentence is not saved without a word.
	if (going.type === 'popstate' && !some((box) => box.busy())) stay(again, 'stayed');
	else void leaveFor(again);
}

/** Hold every navigation that would take something unsaved away. The app's shell calls it once, as it starts. */
export function holdNavigations(): void {
	beforeNavigate((going) => {
		const { from, to } = going;
		if (to?.url.pathname === '/login') return;
		const typed = lost(going).length > 0;
		const boxed = some((box) => box.unsaved());
		if (!typed && !boxed) return;
		if (going.type === 'leave') {
			going.cancel(); // the browser asks
			return;
		}
		if (typed) {
			if (!confirm(LEAVE)) going.cancel();
			// The answer is for the whole page: a box beside the form does not ask again.
			else if (boxed) leaveNow();
			return;
		}
		// Another range keeps the box. A choice that takes it away asks for itself, through `leaveFor`.
		if (going.type !== 'popstate' && from && to && sameThing(to.url, from.url)) return;
		wait(going);
	});
}
