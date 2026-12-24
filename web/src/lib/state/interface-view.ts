/**
 * The view of the interface list: two lines to a cell, or one line to a row (E.59 #2).
 *
 * The browser keeps the choice, as it keeps the theme, and the address holds it too. An
 * address wins, so a shared link shows what its sender saw; it does not change what this
 * browser keeps. A browser that blocks its storage starts with two lines each time.
 *
 * @example
 * ```ts
 * interfaceView(new URLSearchParams('view=one')); // 'one'
 * ```
 *
 * @packageDocumentation
 */
import type { Params } from './filters.ts';

export type InterfaceView = 'two' | 'one';

/** The views in the order of the switch, with their words. */
export const INTERFACE_VIEWS = [
	['two', 'Two lines'],
	['one', 'One line']
] as const satisfies readonly (readonly [InterfaceView, string])[];

const KEY = 'vakr.interface-view';

/**
 * Read a view's name.
 *
 * @param value - Text from the address or the browser.
 * @returns The view, or `null` for anything else.
 */
function viewOf(value: string | null): InterfaceView | null {
	return INTERFACE_VIEWS.find(([view]) => view === value)?.[0] ?? null;
}

/**
 * The view to show.
 *
 * @param params - The page's query string.
 * @returns The address's view, else the one this browser kept, else two lines.
 */
export function interfaceView(params: Pick<Params, 'get'>): InterfaceView {
	const asked = viewOf(params.get('view'));
	if (asked) return asked;
	try {
		return viewOf(localStorage.getItem(KEY)) ?? 'two';
	} catch {
		return 'two';
	}
}

/**
 * Keep a choice in this browser.
 *
 * @param view - The view chosen.
 */
export function keepInterfaceView(view: InterfaceView): void {
	try {
		localStorage.setItem(KEY, view);
	} catch {
		// Storage is blocked: the address still holds the choice.
	}
}
