/**
 * What a page that is not saved would show, a moment after the last key (Appendix E.61 #20,
 * E.63 #10).
 *
 * Only the complete sections are asked for; the others say what they lack. The answer belongs to the
 * sections it was asked for, by their keys, so a section that moves takes its drawing along. When
 * the API refuses a draft, the last good answer stays, with the reason.
 *
 * @example
 * ```ts
 * const preview = new Preview(() => page, () => deviceId);
 * preview.of(entry.key); // the section's view, or null
 * ```
 *
 * @packageDocumentation
 */
import { createQuery, type CreateQueryResult } from '@tanstack/svelte-query';
import { api, unwrap } from '#lib/api/client.ts';
import type { DashboardCreate, DashboardView, WidgetView } from '#lib/api/types.ts';
import { toCreate } from './editor.ts';
import type { PageDraft } from './page-draft.svelte.ts';
import { sectionProblem } from './sections.ts';

/** Pause after the last change, in milliseconds (E.63). */
const PAUSE = 400;
/** The preview's own name: the draft's may be empty, or too long yet. */
const NAME = 'preview';

/** What is asked for. */
interface Asked {
	body: DashboardCreate;
	/** The key of each section of the body. */
	keys: string[];
}

/** An answer with what it was asked for. */
interface Answer extends Asked {
	view: DashboardView;
}

/** The preview of a page. Make it while the editor initialises. */
export class Preview {
	#asked = $state.raw<Asked | null>(null);
	#good = $state.raw<Answer | null>(null);
	readonly #query: CreateQueryResult<Answer>;

	/**
	 * Follow a draft.
	 *
	 * @param page - Returns the draft.
	 * @param device - Returns the device that a page for any device is previewed for.
	 */
	constructor(page: () => PageDraft, device: () => string | null) {
		this.#query = createQuery(() => {
			const asked = this.#asked;
			const params = { query: { device: device() } };
			return {
				queryKey: ['preview', device(), asked] as const,
				queryFn: async ({ signal }: { signal: AbortSignal }): Promise<Answer> => {
					const { body, keys } = asked as Asked;
					const ask = api.POST('/api/v1/dashboards/preview', { params, body, signal });
					return { body, keys, view: await unwrap(ask) };
				},
				enabled: asked !== null,
				gcTime: 0,
				staleTime: Infinity,
				refetchOnWindowFocus: false
			};
		});
		$effect(() => {
			const { ready, draft } = page();
			const complete = { ...draft, widgets: ready.map((e) => e.widget) };
			const { widgets, about } = toCreate($state.snapshot(complete) as typeof complete);
			const body = { name: NAME, description: '', refresh_s: 60, widgets, about };
			const next = { body, keys: ready.map((e) => e.key) };
			if (JSON.stringify(next) === JSON.stringify(this.#asked)) return undefined;
			const timer = setTimeout(() => (this.#asked = next), this.#asked === null ? 0 : PAUSE);
			return () => clearTimeout(timer);
		});
		$effect(() => {
			if (this.#query.data) this.#good = this.#query.data;
		});
	}

	/**
	 * The last answer that was good.
	 *
	 * @returns The page as it would look; null before the first one.
	 */
	get view(): DashboardView | null {
		return this.#good?.view ?? null;
	}

	/**
	 * Why the newest draft has no preview.
	 *
	 * @returns The error, or null.
	 */
	get error(): unknown {
		return this.#query.error ?? null;
	}

	/**
	 * Whether an answer is on its way.
	 *
	 * @returns True while the sections still show the draft of before.
	 */
	get waiting(): boolean {
		return this.#query.isFetching;
	}

	/**
	 * What a section shows.
	 *
	 * @param key - The section.
	 * @returns Its place in the answer and its view; null while there is none.
	 */
	of(key: string): { number: number; view: WidgetView } | null {
		const number = this.#good?.keys.indexOf(key) ?? -1;
		const view = this.#good?.view.widgets[number];
		return view ? { number, view } : null;
	}

	/**
	 * The words of each device term that the answers named, by the term.
	 *
	 * @returns Such as `site 0190…` to `site Mesa DC1`.
	 */
	get terms(): Record<string, string> {
		const words: Record<string, string> = {};
		this.#good?.body.widgets?.forEach((w, n) => {
			const view = this.#good?.view.widgets[n];
			const said = view && 'selection' in view ? (view.selection?.terms ?? []) : [];
			if ('devices' in w)
				w.devices?.forEach((t, i) => {
					if (said[i]) words[termKey(t)] = said[i];
				});
		});
		return words;
	}

	/**
	 * The names of the interfaces that the answers have, by their UUID.
	 *
	 * @returns Such as `0190…` to `core1 Gi0/0/1`.
	 */
	get interfaces(): Record<string, string> {
		const names: Record<string, string> = {};
		for (const w of this.#good?.view.widgets ?? []) {
			if (w.kind === 'pinned_interfaces')
				for (const e of w.entries) {
					const ref = e.row?.ref ?? e.ref;
					names[e.interface_id] = ref
						? `${ref.device} ${ref.name}`
						: 'Interface (no longer exists)';
				}
			else if ('interfaces' in w)
				for (const { ref } of w.interfaces ?? [])
					names[ref.interface_id] = `${ref.device} ${ref.name}`;
		}
		return names;
	}

	/**
	 * Say why a section shows nothing yet.
	 *
	 * @param widget - The section.
	 * @returns What it lacks, or that its preview is on its way.
	 */
	waitWords(widget: Parameters<typeof sectionProblem>[0]): string {
		const problem = sectionProblem(widget);
		if (problem) return `${problem.charAt(0).toUpperCase()}${problem.slice(1)}`;
		return this.error ? 'No preview of this section yet.' : 'Loading the preview…';
	}
}

/** A device term of a section, or a choice of the editor's search. */
interface Term {
	by: string;
	id?: string | null;
	text?: string | null;
}

/**
 * Name a device term for a table of words.
 *
 * @param term - The term.
 * @returns Such as `site 0190…`.
 */
export function termKey(term: Term): string {
	return `${term.by} ${term.id ?? term.text ?? ''}`;
}
