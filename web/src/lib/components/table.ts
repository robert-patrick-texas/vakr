/**
 * Column definitions for `DataTable` (12.3, 12.5, 12.8, E.59).
 *
 * A column names its header, renders each cell with a Svelte snippet, and,
 * when the API can order by it, names the server's `sort` key and what that
 * order means (`ascending` or `descending`, and words for the announcement).
 * A column that holds two values names the second one in `under`, and lists an
 * order for each in `sorts`; its head then has a button for each (E.59 #9).
 *
 * @example
 * ```ts
 * const name: Column<DeviceRow> = { id: 'name', header: 'Name', cell: nameCell, sortKey: 'name',
 *   sortDirection: 'ascending', sortWords: 'A to Z' };
 * ```
 *
 * @packageDocumentation
 */
import type { Snippet } from 'svelte';

type Direction = 'ascending' | 'descending';

/** One order that a column's head offers. */
export interface Sort {
	/** The server's `sort` value. */
	key: string;
	/** The button's text; the column's header, or a part of it such as `in`. */
	label: string;
	/** What a screen reader hears, where the label alone does not say it. */
	name?: string;
	direction?: Direction;
	words?: string;
}

/** One column of a `DataTable`. */
export interface Column<R> {
	id: string;
	header: string;
	/** The second value of each cell, named under the header. */
	under?: string;
	cell: Snippet<[R]>;
	/** Drawn in the head in place of the header's text, such as a box that ticks every row. */
	head?: Snippet;
	sortKey?: string;
	sortDirection?: Direction;
	sortWords?: string;
	/** Every order of a column with more than one; `sortKey` is for a column with one. */
	sorts?: readonly Sort[];
	numeric?: boolean;
	/** The cell names its row, for a screen reader. */
	rowHeader?: boolean;
}

/**
 * The orders that a column's head offers.
 *
 * @param column - The column.
 * @returns Its orders; empty when the API can't order by it.
 */
export function sortsOf<R>(column: Column<R> | undefined): readonly Sort[] {
	if (column?.sorts) return column.sorts;
	if (column?.sortKey === undefined) return [];
	const { header: label, sortKey: key, sortDirection: direction, sortWords: words } = column;
	return [{ key, label, direction, words }];
}

/**
 * The `aria-sort` value of a column's header.
 *
 * @param column - The column.
 * @param sort - The active server sort key.
 * @returns `ascending`, `descending`, or `none` for a sortable column; `undefined` otherwise.
 */
export function ariaSort<R>(
	column: Column<R> | undefined,
	sort: string | null
): Direction | 'none' | undefined {
	const sorts = sortsOf(column);
	if (sorts.length === 0) return undefined;
	const active = sorts.find((s) => s.key === sort);
	return active ? (active.direction ?? 'ascending') : 'none';
}

/**
 * What the announcement of a new order says.
 *
 * @param sort - The order.
 * @returns Such as `Sorted by Name, A to Z`.
 */
export function sortedBy(sort: Sort): string {
	return `Sorted by ${sort.name ?? sort.label}${sort.words ? `, ${sort.words}` : ''}`;
}
