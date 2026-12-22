/**
 * The cursors a list page came through, so Previous and First work (API-005).
 *
 * API v1 pages forward only: each answer names `page.next_cursor`. A
 * `CursorTrail` remembers the cursors behind the current one. Changing a
 * filter or the sort starts again at the first page (`reset`). A page that has
 * lost its last row gives way to the page before it (`leaveEmpty`).
 *
 * @example
 * ```ts
 * const trail = new CursorTrail();
 * trail.next('opaque-cursor');
 * trail.number; // 2
 * ```
 *
 * @packageDocumentation
 */
import { untrack } from 'svelte';

/** The parts of a list's query that `leaveEmpty` reads. */
export interface ListQuery<T> {
	data: T | undefined;
	/** True while `data` is the answer kept from another page. */
	isPlaceholderData: boolean;
	/** True while a newer answer is on its way. */
	isFetching: boolean;
}

/** Cursor history of one list. */
export class CursorTrail {
	/** The cursor of the page shown; `null` for the first page. */
	cursor = $state<string | null>(null);
	#behind = $state<(string | null)[]>([]);

	/**
	 * The page number shown.
	 *
	 * @returns 1 for the first page.
	 */
	get number(): number {
		return this.#behind.length + 1;
	}

	/**
	 * Go to the page after the current one.
	 *
	 * @param cursor - `page.next_cursor` of the current answer.
	 */
	next = (cursor: string): void => {
		this.#behind = [...this.#behind, this.cursor];
		this.cursor = cursor;
	};

	/** Go back one page. */
	previous = (): void => {
		const behind = [...this.#behind];
		this.cursor = behind.pop() ?? null;
		this.#behind = behind;
	};

	/**
	 * Go back one page when the page shown has lost its last row, such as after a change to it.
	 * An empty list has no pager, and says that nothing matches at all (E.55 #16). It waits for
	 * the newest answer: a page left while empty can have rows again when the reader returns.
	 *
	 * Call it in an `$effect`: it follows the answer, not the trail.
	 *
	 * @param query - The list's query.
	 * @param isEmpty - Whether an answer has no row.
	 */
	leaveEmpty = <T>(query: ListQuery<T>, isEmpty: (data: T) => boolean): void => {
		if (query.isFetching || query.isPlaceholderData) return;
		if (query.data === undefined || !isEmpty(query.data)) return;
		untrack(() => {
			if (this.number > 1) this.previous();
		});
	};

	/** Go to the first page (also after a filter or sort change). */
	reset = (): void => {
		this.#behind = [];
		this.cursor = null;
	};
}
