/**
 * What a plot of latency reads: the devices of its section, or every device of one site (Appendix E.63
 * #3, #8, #15; MPOS-008).
 *
 * Up to 100 devices go in one request. While a new answer is on its way, a device keeps its own last one, so a
 * refresh does not blank the plot, and never shows one device's delay as another's.
 *
 * @packageDocumentation
 */
import { createQueries, createQuery, type CreateQueryResult } from '@tanstack/svelte-query';
import type { DelayRow, LatencyAnswer, Moves } from '#lib/api/types.ts';
import { keepEach } from '#lib/query/keep.ts';
import { DEVICES_PER_REQUEST, latencyQuery, siteLatencyQuery } from '#lib/query/reads-page.ts';
import { groupsOf } from '#lib/query/recent-graphs.svelte.ts';

/** The reads of one plot. Make them while the plot initialises. */
export class LatencyReads {
	readonly #ids: () => readonly string[];
	readonly #site: () => string;
	readonly #parts: readonly Pick<
		CreateQueryResult<LatencyAnswer>,
		'data' | 'error' | 'isPending'
	>[];
	readonly #alone: CreateQueryResult<LatencyAnswer>;
	readonly #keep = keepEach<DelayRow>((row) => row.device_id);

	/**
	 * Follow the devices of a plot.
	 *
	 * @param ids - Returns the devices to read.
	 * @param site - Returns the one site to read instead, or an empty text.
	 * @param moment - Returns when the page's answer was worked out: a new one reads anew.
	 */
	constructor(ids: () => readonly string[], site: () => string, moment: () => string) {
		this.#ids = ids;
		this.#site = site;
		this.#parts = createQueries(() => ({
			queries: groupsOf(ids(), DEVICES_PER_REQUEST).map((g) => latencyQuery(g, moment()))
		}));
		this.#alone = createQuery(() => ({
			...siteLatencyQuery(site(), moment()),
			enabled: site() !== ''
		}));
	}

	readonly #each = $derived.by(() => (this.#site() === '' ? this.#parts : [this.#alone]));
	readonly #answers = $derived(this.#each.flatMap((q) => (q.data ? [q.data] : [])));

	/** An answer is on its way. */
	readonly waiting = $derived(this.#each.some((q) => q.isPending));
	/** Why a request failed, or null. */
	readonly failed = $derived<unknown>(this.#each.find((q) => q.error)?.error ?? null);
	/** Why telemetry could not be read, or null. */
	readonly unread = $derived(this.#answers.find((a) => !a.available)?.reason ?? null);
	/** Which moves count, by the admin's setting. */
	readonly moves = $derived<Moves>(this.#answers[0]?.moves ?? 'large');
	/** The devices that were read, in the order of the section. */
	readonly rows = $derived.by((): DelayRow[] => {
		const now = this.#answers.flatMap((a) => a.rows);
		if (this.#site() !== '') return now;
		return this.#keep('', this.#ids(), now, this.waiting || this.failed !== null);
	});
}
