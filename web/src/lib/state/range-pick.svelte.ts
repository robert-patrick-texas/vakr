/**
 * A range that a person picks on a graph of a page (12.6, UI-010, UI-011; Appendix E.77).
 *
 * The first click on a graph marks one edge, and the box follows the pointer. The second click takes the
 * range. The box belongs to the page's cursor (`PageCursor`), so every graph of the page shows it, and the
 * second click may be on another graph. The bar with the range (`TimeBar`) takes what is picked. Where there
 * is no such bar, as on a wall display, nothing can be picked.
 *
 * The edges are times, so a refresh that moves the window leaves the box as it is. `charts/pick-on.ts` turns
 * the pointer into calls of this class.
 *
 * @example
 * ```ts
 * const pick = new RangePick();
 * pick.serve((range) => navigate(range));
 * pick.start(1797000010, [1796990000, 1797010000]); // the first click
 * pick.finish(1797003600, [1796990000, 1797010000]); // the second one
 * ```
 *
 * @packageDocumentation
 */
import { checkCustom, type GraphRange } from './range.ts';

/** Two moments in Unix seconds, the earlier one first. */
export type Span = readonly [number, number];

/** Hears the range that was picked. */
export type Take = (range: GraphRange) => void;

const MINUTE = 60;
/** Why a box is no range: both edges are on one minute (E.28). */
const TOO_SHORT = 'Too short: a range is at least 1 minute.';

/**
 * Put an edge on a whole minute inside the window.
 *
 * @param at - Unix seconds.
 * @param window - The window of the graph under the pointer.
 * @returns The nearest whole minute that the window holds.
 */
function onMinute(at: number, window: Span): number {
	const first = Math.ceil(window[0] / MINUTE) * MINUTE;
	const last = Math.floor(window[1] / MINUTE) * MINUTE;
	return Math.min(last, Math.max(first, Math.round(at / MINUTE) * MINUTE));
}

/** The box that is open on the graphs of a page, if any. */
export class RangePick {
	/** The edge of the first click, then the one under the pointer. */
	#edges = $state.raw<Span | null>(null);
	#problem = $state<string | null>(null);
	#take: Take | null = null;

	/**
	 * The box.
	 *
	 * @returns Its two edges, the earlier one first; null while nothing is picked.
	 */
	get box(): Span | null {
		if (!this.#edges) return null;
		const [a, b] = this.#edges;
		return a <= b ? [a, b] : [b, a];
	}

	/**
	 * Why the last box changed nothing.
	 *
	 * @returns A sentence; null when there is nothing to say.
	 */
	get problem(): string | null {
		return this.#problem;
	}

	/**
	 * Say who takes a range. The bar of the page calls it as it is made.
	 *
	 * @param take - Hears each range.
	 * @returns A function that ends it. A bar that has taken over already keeps its place.
	 */
	serve(take: Take): () => void {
		this.cancel();
		this.#take = take;
		return () => {
			if (this.#take !== take) return;
			this.cancel();
			this.#take = null;
		};
	}

	/**
	 * Open the box at one edge. Without a bar that takes the range nothing opens.
	 *
	 * @param at - Unix seconds.
	 * @param window - The window of the graph.
	 */
	start(at: number, window: Span): void {
		if (!this.#take) return;
		const edge = onMinute(at, window);
		this.#edges = [edge, edge];
		this.#problem = null;
	}

	/**
	 * Move the other edge, while the box is open.
	 *
	 * @param at - Unix seconds.
	 * @param window - The window of the graph under the pointer.
	 */
	move(at: number, window: Span): void {
		if (this.#edges) this.#edges = [this.#edges[0], onMinute(at, window)];
	}

	/**
	 * Take the range between the two edges, and close the box. A box that is too short changes nothing.
	 *
	 * @param at - Unix seconds of the other edge.
	 * @param window - The window of the graph under the pointer.
	 */
	finish(at: number, window: Span): void {
		this.move(at, window);
		const box = this.box;
		if (!box) return;
		this.cancel();
		const [start, end] = [box[0] * 1000, box[1] * 1000];
		// The server gave the window, so its end stands for now: the browser's clock may be wrong.
		this.#problem = start === end ? TOO_SHORT : checkCustom(start, end, end);
		if (this.#problem) return;
		this.#take?.({
			preset: null,
			start: new Date(start).toISOString(),
			end: new Date(end).toISOString()
		});
	}

	/** Close the box, and say nothing of it. */
	cancel = (): void => {
		this.#edges = null;
		this.#problem = null;
	};
}
