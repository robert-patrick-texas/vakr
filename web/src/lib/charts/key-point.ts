/**
 * Pointing at a name in the key of a graph with many lines shows which line it is (12.6, UI-011,
 * WEB-T09; Appendix E.79).
 *
 * The line under the pointer gets thick, and the others get faint. The keyboard does the same: the entry
 * that has the focus ring counts as pointed at. The entry of a line that is switched off shows nothing.
 *
 * @example
 * ```ts
 * hooks: { init: [pointedLine] }
 * ```
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';

/** How much thicker the line gets. */
const THICKER = 2;
/** What is left of the colour of the others. */
const FAINT = 0.25;

/**
 * Listen to the key of a chart. This is an `init` hook.
 *
 * @param u - The chart, just made. What listens goes with its key.
 */
export function pointedLine(u: uPlot): void {
	const widths = u.series.map((s) => s.width ?? 1);
	let pointed: number | null = null;
	let focused: number | null = null;
	const draw = () => {
		const at = pointed ?? focused;
		const one = at !== null && u.series[at]?.show !== false ? at : null;
		u.series.forEach((s, i) => {
			s.width = (widths[i] ?? 1) * (i === one ? THICKER : 1);
			s.alpha = one === null || i === one ? 1 : FAINT;
		});
		// The lines keep their places, so their paths are drawn as they are.
		u.redraw(false);
	};
	u.root.querySelectorAll('.u-legend .u-series').forEach((row, i) => {
		if (i === 0) return;
		const on = (type: string, act: (event: Event) => void) =>
			row.addEventListener(type, (event) => {
				act(event);
				draw();
			});
		on('pointerenter', () => (pointed = i));
		on('pointerleave', () => (pointed = null));
		// A click gives the entry the focus too, but no ring: the line then follows the pointer alone.
		on('focusin', (e) => (focused = (e.target as Element).matches(':focus-visible') ? i : null));
		on('focusout', () => (focused = null));
		// The library has switched the line by now: its own listener is on the name inside the row.
		on('click', () => undefined);
	});
}
