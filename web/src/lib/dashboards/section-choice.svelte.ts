/**
 * What a reader changes on one section for themselves: which part of it, and which collectors
 * (Appendix E.61 #13, E.63 #14).
 *
 * The page keeps the choice of its maker, and the reader's stays while the page is open. The next part of a section is read by its place and the
 * version of the page, so it can never be another section's.
 *
 * @example
 * ```ts
 * const choice = new SectionChoice(() => view, () => number);
 * choice.view; // the part that is shown
 * ```
 *
 * @packageDocumentation
 */
import { createQuery, type CreateQueryResult } from '@tanstack/svelte-query';
import type { SectionView } from '#lib/api/types.ts';
import { sectionQuery } from '#lib/query/reads-page.ts';
import { frameOf, type PageFrame } from './page-frame.ts';
import { remembered, type Remembered } from './page-memory.ts';

/** One reader's view of one section. Make it while the section initialises. */
export class SectionChoice {
	readonly #part: Remembered<number>;
	readonly #who: Remembered<string[] | null>;
	readonly #first: () => SectionView;
	readonly #page: () => PageFrame;
	readonly #next: CreateQueryResult<SectionView>;
	readonly #traffic: boolean;

	/**
	 * Follow a section of the page's answer.
	 *
	 * @param first - Returns the section as the page's answer has it.
	 * @param number - Returns its place on the page, from 0.
	 * @param traffic - It draws interfaces alone, each from the collector that reads it.
	 */
	constructor(first: () => SectionView, number: () => number, traffic = false) {
		this.#first = first;
		this.#traffic = traffic;
		this.#page = frameOf();
		this.#part = remembered('part', 0, () => this.#page().device?.device_id ?? '');
		this.#who = remembered<string[] | null>('collectors', null);
		this.#next = createQuery(() => {
			const { board, device, moment } = this.#page();
			const part = {
				board: board ?? { id: '', version: 1 },
				number: number(),
				offset: this.offset,
				device: device?.device_id ?? null,
				moment
			};
			return { ...sectionQuery(part), enabled: board !== null && this.offset > 0 };
		});
	}

	/**
	 * Items that the part shown passes over.
	 *
	 * @returns 0 for the page's own part.
	 */
	get offset(): number {
		return this.#part.value;
	}

	set offset(next: number) {
		this.#part.value = next;
	}

	/**
	 * The part that is shown: the page's own until another one is there.
	 *
	 * @returns The section.
	 */
	get view(): SectionView {
		return this.offset > 0 ? (this.#next.data ?? this.#first()) : this.#first();
	}

	/**
	 * Why the part asked for is not shown.
	 *
	 * @returns The error of its request, or null.
	 */
	get error(): unknown {
		return this.offset > 0 ? this.#next.error : null;
	}

	/**
	 * Whether another part can be read: a page that is not saved has no parts.
	 *
	 * @returns True for a stored page.
	 */
	get pages(): boolean {
		return this.#page().board !== null;
	}

	/**
	 * The collectors to draw: the reader's choice, while they give data; else the section's.
	 *
	 * @returns Collector UUIDs, in the order of the page.
	 */
	get who(): string[] {
		const mine = this.#mine;
		return mine.length > 0 ? mine : this.own;
	}

	/**
	 * The collectors that the section has when its reader chose none. Traffic comes from the one that
	 * reads the device, so a section of it can have some from each (Appendix E.87 #6).
	 *
	 * @returns Collector UUIDs, in the order of the page.
	 */
	get own(): string[] {
		const { collectors, interfaces } = this.view;
		const marks = interfaces.map((r) => r.position ?? null);
		if (!this.#traffic || marks.every((mark) => mark === null)) return collectors;
		const reads = (c: PageFrame['collectors'][number]) =>
			marks.includes(c.position) || (marks.includes(null) && collectors.includes(c.collector_id));
		const found = this.#page().collectors.filter(reads);
		// An empty mark is an interface that nobody reads: it adds no collector (E.87 #6).
		return found.length > 0 ? found.map((c) => c.collector_id) : collectors;
	}

	/**
	 * The reader's own choice, as far as it gives data.
	 *
	 * @returns Collector UUIDs; none when the reader chose nothing.
	 */
	get #mine(): string[] {
		const giving = this.#page().collectors.filter((c) => c.gives_data);
		return giving.map((c) => c.collector_id).filter((id) => this.#who.value?.includes(id));
	}

	/**
	 * The one collector to ask for traffic: the one that the reader or the section chose.
	 *
	 * Nobody's choice stays null, and the API then reads each interface from the collector that reads its device
	 * (Appendix E.87 #6).
	 *
	 * @returns Its UUID, or null.
	 */
	get collector(): string | null {
		const mine = this.#mine;
		if (mine.length === 0) return this.view.collector_id ?? null;
		return mine.length === 1 ? (mine[0] ?? null) : null;
	}

	/**
	 * Whether the reader looks at other collectors than the section names.
	 *
	 * @returns True after such a choice.
	 */
	get changed(): boolean {
		return this.who.some((id) => !this.own.includes(id));
	}

	/**
	 * Draw other collectors. Those of the section are no choice of the reader's: the way back to what the page
	 * had first.
	 *
	 * @param who - Their UUIDs.
	 */
	choose = (who: string[]): void => {
		const own = this.own;
		const back = who.length === own.length && who.every((id) => own.includes(id));
		this.#who.value = back ? null : who;
	};
}
