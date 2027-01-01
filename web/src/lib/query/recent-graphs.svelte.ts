/**
 * The compact recent graphs of a list's rows, read lazily, a group of rows at a time
 * (DASH-001, Appendix E.52).
 *
 * A list page of up to 500 rows must never ask for a graph per row at once. The rows are cut,
 * in page order, into groups of `GRAPHS_PER_REQUEST`. A group is read in one request, and
 * only once one of its rows has been on screen; then it refreshes at the graph interval
 * (E.31). A row learns from `of` what to show: nothing yet, loading, its graph, or why there
 * is none: the load failed, the interface is gone, its telemetry can't be read, or every
 * point is a gap. A failed refresh keeps the graph and says it is stale (UI-015).
 *
 * @example
 * ```ts
 * const graphs = new RecentGraphs(() => rows.map((r) => r.ref.interface_id));
 * graphs.show(id); // its row is on screen
 * graphs.of(id); // { kind: 'ready', view, stale: false }
 * ```
 *
 * @packageDocumentation
 */
import { createQueries } from '@tanstack/svelte-query';
import { SvelteSet } from 'svelte/reactivity';
import { describeFailure } from '#lib/api/errors.ts';
import type { GraphBatchView, GraphView } from '#lib/api/types.ts';
import { GRAPHS_PER_REQUEST, RECENT, trafficGraphsQuery } from './reads-history.ts';

/** What one row's graph cell shows; `empty` is a graph with no value to draw. */
export type RecentGraph =
	| { kind: 'deferred' | 'loading' | 'missing' | 'empty' }
	| { kind: 'failed' | 'unavailable'; text: string }
	| { kind: 'ready'; view: GraphView; stale: boolean };

/** The parts of a group's query result that a row reads. */
export interface GroupResult {
	data: GraphBatchView | undefined;
	error: unknown;
}

/**
 * Cut IDs into groups, in order.
 *
 * @param ids - The rows' interface UUIDs.
 * @param size - Most IDs in a group.
 * @returns The groups; the last one may be smaller.
 */
export function groupsOf(ids: readonly string[], size = GRAPHS_PER_REQUEST): string[][] {
	const groups: string[][] = [];
	for (let i = 0; i < ids.length; i += size) groups.push(ids.slice(i, i + size));
	return groups;
}

/**
 * Decide what one row shows.
 *
 * @param id - The row's interface UUID.
 * @param wanted - True once a row of its group has been on screen.
 * @param result - Its group's query result.
 * @returns The row's state.
 */
export function rowGraph(
	id: string,
	wanted: boolean,
	result: GroupResult | undefined
): RecentGraph {
	if (!wanted) return { kind: 'deferred' };
	const error = result?.error ?? null;
	if (result?.data === undefined) {
		return error === null
			? { kind: 'loading' }
			: { kind: 'failed', text: describeFailure(error).title };
	}
	const view = result.data.graphs.find((g) => g.subject_id === id);
	if (view === undefined) return { kind: 'missing' };
	if (!view.available) return { kind: 'unavailable', text: view.reason ?? 'no telemetry' };
	const drawn = view.series.some((s) => s.points.some((p) => p.value !== null));
	return drawn ? { kind: 'ready', view, stale: error !== null } : { kind: 'empty' };
}

/** The recent graphs of one list page. */
export class RecentGraphs {
	/** The rows' interface UUIDs; the constructor sets where they come from. */
	#ids: () => readonly string[] = () => [];
	/** Rows that have been on screen; a regrouped row keeps its place in the queue. */
	readonly #seen = new SvelteSet<string>();
	readonly #order = $derived(this.#ids());
	readonly #groups = $derived(groupsOf(this.#order));
	readonly #results: GroupResult[];

	/**
	 * Read the graphs of the rows a page shows.
	 *
	 * @param ids - Returns the rows' interface UUIDs, in page order.
	 * @param collector - Returns the collector that the reader chose for the page: its graphs are then from it,
	 * as its values are.
	 */
	constructor(
		ids: () => readonly string[],
		collector: () => string | null | undefined = () => null
	) {
		this.#ids = ids;
		this.#results = createQueries(() => {
			const from = collector();
			const query = from ? { ...RECENT, collector: from } : RECENT;
			return { queries: this.#groups.map((g) => trafficGraphsQuery(g, query, this.#wanted(g))) };
		});
	}

	/**
	 * Whether a group is read.
	 *
	 * @param group - Its IDs.
	 * @returns True once one of its rows has been on screen.
	 */
	#wanted(group: readonly string[]): boolean {
		return group.some((id) => this.#seen.has(id));
	}

	/**
	 * Note that a row is on screen, so its group is read.
	 *
	 * @param id - The row's interface UUID.
	 */
	show(id: string): void {
		this.#seen.add(id);
	}

	/**
	 * What a row shows now.
	 *
	 * @param id - The row's interface UUID.
	 * @returns Its state.
	 */
	of(id: string): RecentGraph {
		const i = Math.floor(this.#order.indexOf(id) / GRAPHS_PER_REQUEST);
		const group = this.#groups[i];
		if (group === undefined) return { kind: 'deferred' };
		return rowGraph(id, this.#wanted(group), this.#results[i]);
	}
}
