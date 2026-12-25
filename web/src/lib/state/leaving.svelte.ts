/**
 * A page waits for the box that a person types in (UI-011, DB-003; Appendix E.62 #24).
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

/** Whether a way is held: no; while the boxes save; or because a text is not saved. */
export type Held = 'no' | 'asking' | 'stayed';

const boxes = new SvelteSet<OpenBox>();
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

/** Hold every navigation that would take a box away. The app's shell calls it once, as it starts. */
export function holdNavigations(): void {
	beforeNavigate((going) => {
		const { from, to } = going;
		if (!some((box) => box.unsaved()) || to?.url.pathname === '/login') return;
		if (going.type === 'leave') {
			going.cancel(); // the browser asks
			return;
		}
		const back = going.type === 'popstate';
		// Another range keeps the box. A choice that takes it away asks for itself, through `leaveFor`.
		if (!back && to?.url.pathname === from?.url.pathname) return;
		going.cancel();
		const again = () => {
			if (going.type === 'popstate') history.go(going.delta);
			else if (going.willUnload && to) location.assign(to.url);
			else if (to) void goto(to.url);
		};
		// Nobody left the box for Back: half a sentence is not saved without a word.
		if (back && !some((box) => box.busy())) stay(again, 'stayed');
		else void leaveFor(again);
	});
}
