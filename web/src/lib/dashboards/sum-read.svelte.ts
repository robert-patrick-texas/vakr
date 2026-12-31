/**
 * One kind of graph of every interface of a sum, read together (RATE-004, UI-013; Appendix E.80 #1).
 *
 * A sum needs every answer: without one of them it would be too small, and nothing would say so. So the
 * graphs are there all at once or not at all, and the last ones of this range stay until all the new ones
 * are there.
 *
 * @packageDocumentation
 */
import { createQueries, type CreateQueryResult } from '@tanstack/svelte-query';
import type { GraphView } from '#lib/api/types.ts';
import { keepEach } from '#lib/query/keep.ts';
import { perRequest, portsQuery, trafficsQuery } from '#lib/query/reads-sections.ts';
import { groupsOf } from '#lib/query/recent-graphs.svelte.ts';
import { completenessNotes, pageState, type PageState } from '#lib/state/page-state.ts';
import { frameOf, type PageFrame } from './page-frame.ts';
import { inWindow, rangeName } from './window.ts';

/** What is read. */
export interface Wanted {
	kind: 'traffic' | 'packets' | 'errors';
	/** Every interface of the section, also one whose tick is off: a tick costs no request. */
	ids: readonly string[];
	points: number;
	collector: string | null;
	/** Whether the section draws this kind. */
	drawn: boolean;
}

/** The graphs of one kind. Make it while the component initialises. */
export class SumRead {
	readonly #queries: CreateQueryResult<GraphView[]>[];
	readonly #wanted: () => Wanted;
	readonly #page: () => PageFrame;
	readonly #keep = keepEach<GraphView>((view) => view.subject_id);
	readonly #state = $derived.by(() => this.#stateNow());

	/**
	 * Read the graphs of a section.
	 *
	 * @param wanted - Returns what is read now.
	 */
	constructor(wanted: () => Wanted) {
		this.#wanted = wanted;
		this.#page = frameOf();
		this.#queries = createQueries(() => {
			const { kind, points, collector, drawn } = wanted();
			const { window } = this.#page();
			const read = (ids: string[]) =>
				kind === 'traffic'
					? trafficsQuery(ids, window, points, collector)
					: portsQuery(kind, ids, window, points, collector);
			return { queries: drawn ? this.groups.map(read) : [] };
		});
	}

	/**
	 * The interfaces that one request reads.
	 *
	 * @returns The groups, in the order of the section.
	 */
	get groups(): string[][] {
		return groupsOf(this.#wanted().ids, perRequest(this.#page().window));
	}

	/**
	 * What the page shows of these graphs.
	 *
	 * @returns All of them, or why they are not there.
	 */
	get state(): PageState<GraphView[]> {
		return this.#state;
	}

	/**
	 * The graphs, on the window of the page.
	 *
	 * @returns One for each interface that the API has; none until all are there.
	 */
	get views(): GraphView[] {
		return this.#state.kind === 'ready' ? this.#state.data : [];
	}

	/**
	 * Put the answers together.
	 *
	 * @returns The state.
	 */
	#stateNow(): PageState<GraphView[]> {
		const { ids, collector } = this.#wanted();
		const page = this.#page();
		const waiting = this.#queries.some((q) => q.data === undefined);
		const now = waiting ? [] : this.#queries.flatMap((q) => q.data ?? []);
		const views = this.#keep([rangeName(page), collector, ...ids].join(), ids, now, waiting);
		// Of the graphs that are drawn: the query of a new window has no time until its answer is there.
		const times = views.map((v) => Date.parse(v.generated_at));
		return pageState(
			{
				data: waiting && views.length === 0 ? undefined : views.map((v) => inWindow(v, page)),
				error: this.#queries.find((q) => q.error)?.error ?? null,
				isPending: waiting,
				dataUpdatedAt: times.length > 0 ? Math.min(...times) : 0
			},
			{ partial: (all) => all.flatMap((v) => completenessNotes(v, 'graph')) }
		);
	}
}
