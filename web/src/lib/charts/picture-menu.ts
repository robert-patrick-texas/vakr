/**
 * Let the browser's own "Save image as" and "Copy image" work on a graph (UI-016).
 *
 * uPlot lays a transparent layer over its drawing, to follow the pointer.
 * Chromium and Edge look through that layer when they build the right-click
 * menu, so they offer both entries. When one is chosen they look again, and
 * then only at what is on top: they find the layer, no picture, and do
 * nothing. So the layer steps aside once the menu opens, and comes back when
 * the pointer moves over the page again.
 *
 * The drawing is also transparent, so a saved picture would show its text on
 * whatever colour the viewer has. `paintBackground` gives it the page's own.
 *
 * Only `src/lib/charts/` imports uPlot (ADR-035 #10).
 *
 * @example
 * ```ts
 * openPictureMenu(plot.over, signal);
 * ```
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';

/** How long the layer stays away after the pointer is back, for the browser to look again. */
const BACK_MS = 500;

/**
 * Step aside while the right-click menu is open over a graph.
 *
 * @param over - uPlot's layer over the drawing.
 * @param signal - Ends the listening when the chart is destroyed.
 */
export function openPictureMenu(over: HTMLElement, signal: AbortSignal): void {
	const back = () => setTimeout(() => (over.style.pointerEvents = ''), BACK_MS);
	over.addEventListener(
		'contextmenu',
		() => {
			over.style.pointerEvents = 'none';
			// The page hears no pointer while the menu is open, so this is after a choice.
			addEventListener('pointermove', back, { once: true, signal });
		},
		{ signal }
	);
}

/** How much of the page's colour stands behind words on a drawing: lines pass faintly under them. */
export const BEHIND_WORDS = 0.8;

/**
 * Find the colour that a person sees behind an element.
 *
 * @param element - The element.
 * @returns The nearest background that is not transparent; white when there is none.
 */
export function backgroundOf(element: Element): string {
	for (let e: Element | null = element; e; e = e.parentElement) {
		const colour = getComputedStyle(e).backgroundColor;
		if (colour && colour !== 'transparent' && colour !== 'rgba(0, 0, 0, 0)') return colour;
	}
	return 'white';
}

/**
 * Fill the drawing with the colour behind it, before anything else is drawn.
 *
 * @param u - The chart.
 */
export function paintBackground(u: uPlot): void {
	const { ctx } = u;
	ctx.save();
	ctx.fillStyle = backgroundOf(u.root);
	ctx.fillRect(0, 0, ctx.canvas.width, ctx.canvas.height);
	ctx.restore();
}
