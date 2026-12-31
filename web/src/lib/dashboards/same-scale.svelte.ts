/**
 * One scale for all the delay groups of a custom page, when the reader asks for it (Appendix E.79).
 *
 * "Four east routers, four west routers" are two graphs, each with a scale of its own. The reader's switch
 * puts them on one, so that a line as high means a delay as long. The page keeps the choice while it is
 * open, as it keeps each choice of a reader (`page-memory.ts`).
 *
 * A group tells its highest delay when it is drawn. One that was never near the window has asked for
 * nothing, so it counts from the moment that it comes. One that went out of sight still counts, so
 * the scale does not change on the way back.
 *
 * @example
 * ```ts
 * const scale = setSameScale(() => numbers, () => '24h'); // in the page
 * sameScale()?.note(2, 48.1); // in a group, in an effect
 * ```
 *
 * @packageDocumentation
 */
import { getContext, setContext, untrack } from 'svelte';
import { SvelteMap } from 'svelte/reactivity';
import { announce } from '#lib/a11y/announce.svelte.ts';
import { remembered, type Remembered } from './page-memory.ts';

const KEY = Symbol('vakr.same-scale');

/** The scale that the delay groups of one page may share. */
export class SameScale {
	readonly #groups: () => readonly number[];
	readonly #range: () => string;
	readonly #on: Remembered<boolean>;
	readonly #highest = new SvelteMap<number, { range: string; delay: number }>();

	/**
	 * Follow the groups of a page.
	 *
	 * @param groups - Returns the places of the delay groups on the page.
	 * @param range - Names the range that the page shows: a delay of another range does not count.
	 * @param on - Keeps the reader's choice.
	 */
	constructor(
		groups: () => readonly number[],
		range: () => string,
		on: Remembered<boolean> = { value: false }
	) {
		this.#groups = groups;
		this.#range = range;
		this.#on = on;
	}

	/**
	 * Whether there is something to choose.
	 *
	 * @returns True on a page with two groups or more.
	 */
	get offered(): boolean {
		return this.#groups().length > 1;
	}

	/**
	 * Whether the groups share one scale.
	 *
	 * @returns The reader's choice.
	 */
	get on(): boolean {
		return this.offered && this.#on.value;
	}

	/**
	 * The highest delay of all groups that were drawn.
	 *
	 * @returns In the unit of the graphs; null while each group has its own scale.
	 */
	get top(): number | null {
		if (!this.on) return null;
		const known = this.#groups().flatMap((n) => this.#highest.get(n) ?? []);
		return Math.max(0, ...known.filter((h) => h.range === this.#range()).map((h) => h.delay));
	}

	/** Turn the choice round, and say so. */
	turn = (): void => {
		this.#on.value = !this.#on.value;
		announce(this.#on.value ? 'All delay groups have one scale' : 'Each delay group has its own scale'); // prettier-ignore
	};

	/**
	 * Tell the highest delay of a group. Call it in an effect.
	 *
	 * @param group - Its place on the page.
	 * @param delay - In the unit of the graphs.
	 */
	note(group: number, delay: number): void {
		const range = this.#range();
		untrack(() => this.#highest.set(group, { range, delay }));
	}
}

/**
 * Give the delay groups of the calling page a scale that they can share. Call it while the page
 * initialises.
 *
 * @param groups - Returns the places of the delay groups on the page.
 * @param range - Names the range that the page shows.
 * @returns The scale.
 */
export function setSameScale(groups: () => readonly number[], range: () => string): SameScale {
	return setContext(KEY, new SameScale(groups, range, remembered('same scale', false)));
}

/**
 * The scale of the page around the calling component.
 *
 * @returns The scale; undefined where no page gave one.
 */
export function sameScale(): SameScale | undefined {
	return getContext<SameScale | undefined>(KEY);
}
