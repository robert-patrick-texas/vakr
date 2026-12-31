/**
 * The one cursor of a page's graphs (12.6, UI-010, UI-011; Appendix E.58 #13).
 *
 * A page with several full graphs makes one `PageCursor`. Each graph, ping strip and state
 * timeline on it follows the same moment. The pointer moves the cursor while it is over any of
 * them, and the slider pins it. Each graph also registers its words, so the slider can say what
 * all of them show at that moment. The box of a range that is picked on one of them belongs to the
 * cursor too, so that every graph shows it (`range-pick.svelte.ts`, E.77).
 *
 * Times are Unix seconds. A component that finds no cursor, such as a graph card or a list row's
 * graph, keeps its own.
 *
 * @example
 * ```ts
 * const cursor = setPageCursor(); // in the page
 * pageCursor()?.point(1797000000); // in a graph
 * ```
 *
 * @packageDocumentation
 */
import { getContext, setContext, untrack } from 'svelte';
import { SvelteMap } from 'svelte/reactivity';
import { RangePick } from './range-pick.svelte.ts';

const KEY = Symbol('vakr.page-cursor');

/** Graphs whose values the slider says: nobody follows more by ear (Appendix E.63 #6). */
const SAID = 6;

/** Says what one graph shows at a moment; null asks for its newest measured values. */
export type Teller = (at: number | null) => string;

/** The moment that every graph of a page marks. */
export class PageCursor {
	/** The range that is being picked on the graphs (E.77). */
	readonly pick = new RangePick();
	#pointed = $state<number | null>(null);
	#pinned = $state<number | null>(null);
	/** By the graph and not by its name: two sections may have graphs of one name. */
	#tellers = new SvelteMap<symbol, Told>();

	/**
	 * The moment marked now: the pointer's, else the slider's.
	 *
	 * @returns Unix seconds; null when nothing is marked.
	 */
	get at(): number | null {
		return this.#pointed ?? this.#pinned;
	}

	/**
	 * The moment that the slider holds.
	 *
	 * @returns Unix seconds; null when the slider is at the newest values.
	 */
	get pinned(): number | null {
		return this.#pinned;
	}

	/**
	 * Follow the pointer.
	 *
	 * @param at - Unix seconds; null once the pointer has left.
	 */
	point = (at: number | null): void => {
		this.#pointed = at;
	};

	/**
	 * Hold a moment, or let it go.
	 *
	 * @param at - Unix seconds; null goes back to the newest values.
	 */
	pin = (at: number | null): void => {
		this.#pinned = at;
	};

	/**
	 * Register the words of one graph. Call it in an `$effect` and return its answer.
	 *
	 * @param name - The graph's name, such as `Traffic`.
	 * @param teller - Says what the graph shows at a moment.
	 * @param where - Returns the drawing, by whose place the graphs take turns.
	 * @returns A function that takes the graph away again.
	 */
	tell = (name: string, teller: Teller, where: () => Element | null = () => null): (() => void) => {
		const graph = Symbol(name);
		untrack(() => this.#tellers.set(graph, { name, teller, where }));
		return () => untrack(() => this.#tellers.delete(graph));
	};

	/**
	 * Say what the graphs show at a moment: the first six in sight, and how many more there are. A graph that
	 * went away and came back keeps its turn, which is its place on the page.
	 *
	 * @param at - Unix seconds; null for the newest measured values.
	 * @returns Such as `Traffic: Inbound (east) 131 Mbit/s. Errors: none`.
	 */
	words(at: number | null): string {
		const said = inTurn([...this.#tellers.values()])
			.slice(0, SAID)
			.map(({ name, teller }) => `${name}: ${teller(at)}`);
		const more = this.#tellers.size - said.length;
		return [...said, ...(more > 0 ? [`and ${more} more graphs`] : [])].join('. ');
	}
}

/** A graph with its name, its words and its drawing. */
interface Told {
	name: string;
	teller: Teller;
	where: () => Element | null;
}

/**
 * Put the graphs in the order in which a person meets them: those in the window, then the others, each from
 * the top of the page.
 *
 * @param told - The graphs, in the order in which they were drawn.
 * @returns The same graphs; those without a drawing keep their order.
 */
function inTurn(told: Told[]): Told[] {
	const placed = told.map((one) => {
		const box = one.where()?.getBoundingClientRect();
		const away = box !== undefined && (box.bottom < 0 || box.top > innerHeight);
		return { one, away, top: box?.top ?? 0, left: box?.left ?? 0 };
	});
	placed.sort((a, b) => Number(a.away) - Number(b.away) || a.top - b.top || a.left - b.left);
	return placed.map(({ one }) => one);
}

/**
 * Give the calling page one cursor for all its graphs.
 *
 * @returns The cursor.
 */
export function setPageCursor(): PageCursor {
	return setContext(KEY, new PageCursor());
}

/**
 * The cursor of the page around the calling component.
 *
 * @returns The cursor; undefined where the page has none.
 */
export function pageCursor(): PageCursor | undefined {
	return getContext<PageCursor | undefined>(KEY);
}

/**
 * Find the point nearest to a moment.
 *
 * @param times - Unix seconds, ascending.
 * @param at - The moment.
 * @returns Its index; -1 with no point.
 */
export function nearest(times: ArrayLike<number>, at: number): number {
	let low = 0;
	let high = times.length - 1;
	if (high < 0) return -1;
	while (low < high) {
		const middle = (low + high) >> 1;
		if ((times[middle] ?? 0) < at) low = middle + 1;
		else high = middle;
	}
	const before = low - 1;
	return before >= 0 && at - (times[before] ?? 0) <= (times[low] ?? 0) - at ? before : low;
}
