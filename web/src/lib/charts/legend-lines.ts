/**
 * The lines that the keys of some graphs take beyond the first (UI-011; Appendix E.58 #1, #15).
 *
 * A key stands beside its heading, in one line. An old value has its time beside it, and then a key in a narrow
 * place takes a second line. Graphs that share one height give that line up from their drawings, so what
 * stands under them never moves, and the last one still ends in the first window of a laptop.
 *
 * @example
 * ```svelte
 * <div {@attach legendLines((px) => (extra = px))}>…</div>
 * ```
 *
 * @packageDocumentation
 */

/** A key of one line, in CSS pixels (`UPlotCanvas`). */
const LINE = 24;

/**
 * Hear how much the keys inside an element are higher than one line each.
 *
 * @param onExtra - Called with the pixels of all of them, when they change.
 * @returns An attachment.
 */
export function legendLines(onExtra: (px: number) => void): (node: HTMLElement) => () => void {
	return (node) => {
		const legends = () => [...node.querySelectorAll<HTMLElement>('.u-legend')];
		const measure = () =>
			onExtra(legends().reduce((sum, l) => sum + Math.max(0, l.offsetHeight - LINE), 0));
		const sizes = new ResizeObserver(measure);
		// A graph makes its key itself, and makes it again with other series.
		const made = new MutationObserver(() => legends().forEach((l) => sizes.observe(l)));
		made.observe(node, { childList: true, subtree: true });
		legends().forEach((l) => sizes.observe(l));
		return () => {
			made.disconnect();
			sizes.disconnect();
		};
	};
}
