/**
 * The view of the interface list: two lines to a cell, or one line to a row (E.59 #2).
 *
 * The browser keeps the choice, as it keeps the theme, and the address holds it too. An
 * address wins, so a shared link shows what its sender saw; it does not change what this
 * browser keeps. The page of one interface has views of its own, and keeps them under another name.
 *
 * @example
 * ```ts
 * interfaceView(new URLSearchParams('view=one')); // 'one'
 * ```
 *
 * @packageDocumentation
 */
import { asChoice, keepChoice, keptChoice } from './choice.ts';
import type { Params } from './filters.ts';

export type InterfaceView = 'two' | 'one';

/** The views in the order of the switch, with their words. */
export const INTERFACE_VIEWS = [
	['two', 'Two lines'],
	['one', 'One line']
] as const satisfies readonly (readonly [InterfaceView, string])[];

const KEY = 'vakr.interface-list';
const VIEWS = INTERFACE_VIEWS.map(([view]) => view);

/**
 * The view to show.
 *
 * @param params - The page's query string.
 * @returns The address's view, else the one this browser kept, else two lines.
 */
export function interfaceView(params: Pick<Params, 'get'>): InterfaceView {
	return asChoice(params.get('view'), VIEWS) ?? keptChoice(KEY, VIEWS, 'two');
}

/**
 * Keep a choice in this browser.
 *
 * @param view - The view chosen.
 */
export function keepInterfaceView(view: InterfaceView): void {
	keepChoice(KEY, view);
}
