/**
 * The one box of words of a plot, beside the mark under the pointer or the keyboard (UI-011, WEB-T08).
 *
 * @packageDocumentation
 */
import { getContext, setContext } from 'svelte';

const KEY = Symbol('vakr.plot-tip');

/** Where the box stands, and what it says. */
export class PlotTip {
	lines = $state<readonly string[]>([]);
	left = $state(0);
	top = $state(0);

	/**
	 * Show the words of a mark.
	 *
	 * @param mark - The mark.
	 * @param lines - Its words; the first is its name.
	 */
	show = (mark: Element, lines: readonly string[]): void => {
		const { right, bottom } = mark.getBoundingClientRect();
		// The box is at most 22 rem wide: near the right edge it stands more to the left.
		this.left = Math.max(4, Math.min(right + 4, window.innerWidth - 340));
		this.top = Math.min(bottom + 4, window.innerHeight - 24 * (lines.length + 1));
		this.lines = lines;
	};

	/** Take the words away. */
	hide = (): void => {
		this.lines = [];
	};
}

/**
 * Give the marks inside the calling component a box.
 *
 * @returns The box.
 */
export function setPlotTip(): PlotTip {
	return setContext(KEY, new PlotTip());
}

/**
 * The box of the plot around the calling component.
 *
 * @returns The box; undefined for a mark that stands in a key.
 */
export function plotTip(): PlotTip | undefined {
	return getContext<PlotTip | undefined>(KEY);
}
