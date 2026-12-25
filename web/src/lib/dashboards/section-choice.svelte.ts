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

	/**
	 * Follow a section of the page's answer.
	 *
	 * @param first - Returns the section as the page's answer has it.
	 * @param number - Returns its place on the page, from 0.
	 */
	constructor(first: () => SectionView, number: () => number) {
		this.#first = first;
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
		const { collectors } = this.#page();
		const giving = collectors.filter((c) => c.gives_data).map((c) => c.collector_id);
		const mine = giving.filter((id) => this.#who.value?.includes(id));
		return mine.length > 0 ? mine : this.view.collectors;
	}

	/**
	 * Whether the reader looks at other collectors than the section names.
	 *
	 * @returns True after such a choice.
	 */
	get changed(): boolean {
		return this.who.some((id) => !this.view.collectors.includes(id));
	}

	/**
	 * Draw other collectors.
	 *
	 * @param who - Their UUIDs.
	 */
	choose = (who: string[]): void => {
		this.#who.value = who;
	};
}
