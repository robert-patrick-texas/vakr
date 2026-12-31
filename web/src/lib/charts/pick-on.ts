/**
 * Pick a range with the pointer on a graph, and draw its box there (12.6, UI-010; Appendix E.77).
 *
 * Two clicks of the main button, or press, drag and let go. A finger picks nothing: its tap and its scroll
 * keep their meaning. The right-click menu (`picture-menu.ts`) stays, because only the main button counts.
 *
 * The box is an element over the drawing, not a part of it, so a saved picture does not have it.
 * `range-pick.css` gives it its colour.
 *
 * @example
 * ```svelte
 * <svg {@attach picksRange(cursor?.pick, () => span)}>
 * ```
 *
 * @packageDocumentation
 */
import type { RangePick, Span } from '#lib/state/range-pick.svelte.ts';
import { momentAt, stretchOf } from './plot-area.ts';

/** A press that moves farther than this, in CSS pixels, is a drag and no click. */
const DRAG_PX = 4;

/**
 * Listen for a range on the plot of one graph.
 *
 * @param plot - The element that covers the plot area, from the start of the window to its end.
 * @param signal - Ends the listening when the graph goes.
 * @param pick - The box of the page.
 * @param span - Returns the window that the plot shows; null while it shows none.
 */
export function picksOn(
	plot: HTMLElement | SVGElement,
	signal: AbortSignal,
	pick: RangePick,
	span: () => Span | null
): void {
	/** The press that is held now: where it began, and whether it opened the box. */
	let press: { x: number; opened: boolean } | null = null;
	const listen = (type: string, act: (event: PointerEvent, window: Span) => void) =>
		plot.addEventListener(
			type,
			(event) => {
				const window = span();
				if (window && (event as PointerEvent).pointerType !== 'touch')
					act(event as PointerEvent, window);
			},
			{ signal }
		);
	plot.dataset['pick'] = '';
	listen('pointerdown', (event, window) => {
		// With Ctrl a Mac opens the menu.
		if (event.button !== 0 || event.ctrlKey) return;
		const opened = pick.box === null;
		if (opened) pick.start(momentAt(event, plot, window), window);
		if (pick.box === null) return;
		press = { x: event.clientX, opened };
		// The button may be let go outside the graph.
		plot.setPointerCapture(event.pointerId);
	});
	listen('pointermove', (event, window) => pick.move(momentAt(event, plot, window), window));
	listen('pointerup', (event, window) => {
		const held = press;
		press = null;
		if (!held || (held.opened && Math.abs(event.clientX - held.x) <= DRAG_PX)) return;
		pick.finish(momentAt(event, plot, window), window);
	});
	listen('pointercancel', () => {
		// The browser took the pointer, such as a pen that scrolls: that was no click.
		if (press?.opened) pick.cancel();
		press = null;
	});
}

/**
 * Make an attachment for a plot that Svelte draws.
 *
 * @param pick - The box of the page; undefined where the page has no cursor.
 * @param span - Returns the window that the plot shows.
 * @returns The attachment.
 */
export function picksRange(
	pick: RangePick | undefined,
	span: () => Span
): (plot: SVGElement) => (() => void) | undefined {
	return (plot) => {
		if (!pick) return undefined;
		const listening = new AbortController();
		picksOn(plot, listening.signal, pick, span);
		return () => listening.abort();
	};
}

/**
 * Draw the box over a plot that uPlot made.
 *
 * @param over - uPlot's layer over the drawing.
 * @param box - The edges in Unix seconds; null for no box.
 * @param window - The window that the plot shows; null while it shows none.
 */
export function drawBox(over: HTMLElement, box: Span | null, window: Span | null): void {
	const place = window && stretchOf(box, window);
	let drawn = over.querySelector<HTMLElement>('.picked');
	if (!place) {
		drawn?.remove();
		return;
	}
	if (!drawn) {
		drawn = document.createElement('div');
		drawn.className = 'picked';
		over.append(drawn);
	}
	drawn.style.left = place.x;
	drawn.style.width = place.width;
}
