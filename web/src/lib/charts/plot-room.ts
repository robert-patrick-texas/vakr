/**
 * The room at the right of every plot of a page (Appendix E.63 #7).
 *
 * A graph with the loss axis needs more room there than one without. On a page that has both, all
 * graphs leave the same room, so a moment stands at one place in each. A page that says nothing has
 * the usual room.
 *
 * @packageDocumentation
 */
import { getContext, setContext } from 'svelte';
import { PLOT_RIGHT } from './plot-area.ts';

const KEY = Symbol('vakr.plot-room');

/**
 * Set the room for every graph inside the calling component.
 *
 * @param read - Returns the room of now, in CSS pixels.
 */
export function setPlotRoom(read: () => number): void {
	setContext(KEY, read);
}

/**
 * The room at the right of a plot, where the calling component stands.
 *
 * @returns A function that returns the room of now, in CSS pixels.
 */
export function plotRoom(): () => number {
	return getContext<(() => number) | undefined>(KEY) ?? (() => PLOT_RIGHT);
}
