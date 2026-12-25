/**
 * The page that a person edits: its fields, and its sections with keys of their own (UI-004;
 * Appendix E.63 #11).
 *
 * A section keeps its key when it moves, so what is typed in it, and what the preview has of it, go
 * with it. A section that is taken off leaves its place behind until the page is saved, so `undo` puts it
 * back where it was.
 *
 * @example
 * ```ts
 * const page = new PageDraft(newDraft('device'));
 * page.add('ping_graph');
 * page.draft; // the body to save
 * ```
 *
 * @packageDocumentation
 */
import type { WidgetIn } from '#lib/api/types.ts';
import { move, problems, type Draft } from './editor.ts';
import type { Kind } from './kinds.ts';
import { emptySection, sectionProblem } from './sections.ts';

/** A section in the editor. */
export interface Entry {
	key: string;
	widget: WidgetIn;
	/** Taken off the page, and not yet saved. */
	gone: boolean;
}

/** The page that is being edited. */
export class PageDraft {
	name = $state('');
	description = $state('');
	refresh = $state(60);
	entries = $state<Entry[]>([]);
	readonly about: Draft['about'];
	#made = 0;

	/** The sections that are on the page. */
	readonly shown = $derived(this.entries.filter((e) => !e.gone));
	/** The page as the API takes it. */
	readonly draft = $derived.by((): Draft => ({
		name: this.name,
		description: this.description,
		refresh_s: this.refresh,
		about: this.about,
		widgets: this.shown.map((e) => e.widget)
	}));
	/** What must change before the page can be saved. */
	readonly problems = $derived(problems(this.draft));
	/** The sections that a preview can show: the others lack something. */
	readonly ready = $derived(this.shown.filter((e) => sectionProblem(e.widget) === null));

	/**
	 * Start from a page.
	 *
	 * @param from - The stored page, a copy of one, or an empty one.
	 */
	constructor(from: Draft) {
		this.name = from.name;
		this.description = from.description;
		this.refresh = from.refresh_s;
		this.about = from.about;
		this.entries = from.widgets.map((widget) => this.#entry(widget));
	}

	/**
	 * Give a section a key.
	 *
	 * @param widget - The section; the editor gets a copy of its own.
	 * @returns The entry.
	 */
	#entry(widget: WidgetIn): Entry {
		this.#made += 1;
		return { key: `s${this.#made}`, widget: JSON.parse(JSON.stringify(widget)), gone: false };
	}

	/**
	 * Add a new section at the end.
	 *
	 * @param kind - Its kind.
	 * @returns Its key.
	 */
	add(kind: Kind): string {
		const entry = this.#entry(emptySection(kind));
		this.entries.push(entry);
		return entry.key;
	}

	/**
	 * Put a copy of a section right after it.
	 *
	 * @param key - The section.
	 * @returns The copy's key; null when there is no such section.
	 */
	copy(key: string): string | null {
		const at = this.entries.findIndex((e) => e.key === key);
		const from = this.entries[at];
		if (!from) return null;
		const entry = this.#entry($state.snapshot(from.widget) as WidgetIn);
		this.entries.splice(at + 1, 0, entry);
		return entry.key;
	}

	/**
	 * Take a section off the page, or put it back in its place.
	 *
	 * @param key - The section.
	 * @param gone - True takes it off.
	 */
	setGone(key: string, gone: boolean): void {
		const entry = this.entries.find((e) => e.key === key);
		if (entry) entry.gone = gone;
	}

	/**
	 * Move a section to another place among those on the page.
	 *
	 * @param key - The section.
	 * @param to - Its new place, from 0; a place past an end means that end.
	 * @returns Its place then, from 0.
	 */
	moveTo(key: string, to: number): number {
		const from = this.shown.findIndex((e) => e.key === key);
		const place = Math.max(0, Math.min(this.shown.length - 1, to));
		if (from < 0 || place === from) return from;
		const target = this.shown[place];
		const [a, b] = [key, target?.key].map((k) => this.entries.findIndex((e) => e.key === k));
		if (a === undefined || b === undefined || b < 0) return from;
		this.entries = move(this.entries, a, b - a);
		return place;
	}

	/**
	 * Tell which place among those on the page a drop means.
	 *
	 * @param key - The section that was dragged.
	 * @param gap - Its new index among all entries, those taken off too.
	 * @returns Its place, from 0.
	 */
	dropAt(key: string, gap: number): number {
		const others = this.entries.filter((e) => e.key !== key);
		return others.slice(0, gap).filter((e) => !e.gone).length;
	}

	/**
	 * The place of a section among those on the page.
	 *
	 * @param key - The section.
	 * @returns From 0; -1 when it is not on the page.
	 */
	placeOf(key: string): number {
		return this.shown.findIndex((e) => e.key === key);
	}
}
