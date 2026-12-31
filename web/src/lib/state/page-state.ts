/**
 * The state of a page's data, as UI-014 names it: loading, empty, stale, partial,
 * permission denied, or backend unavailable.
 *
 * `pageState` reads one TanStack query (pending, data, error) plus what the
 * answer itself says, and returns exactly one state for the page to show.
 * Data on screen is never discarded because a refresh failed: the page
 * stays `ready` and a stale note says when the shown answer was fetched and
 * why the refresh failed (UI-015: never imply the data is current). Storage
 * or collector trouble arrives as HTTP 200 with `available: false` or an
 * unhealthy component; `healthNotes` turns it into partial notes that say
 * device states are unknown, never down (invariant 2).
 *
 * @example
 * ```ts
 * const state = pageState(query, { isEmpty: (d) => d.rows.length === 0 });
 * if (state.kind === 'ready' && state.stale) showBanner(state.stale);
 * ```
 *
 * @packageDocumentation
 */
import { ApiFailure, describeFailure } from '#lib/api/errors.ts';
import { masterZone } from '#lib/api/session.svelte.ts';
import type { DashboardView, HealthView, Reading } from '#lib/api/types.ts';
import { formatZoned } from '#lib/format/time.ts';

export type Blocking = 'loading' | 'signed-out' | 'denied' | 'not-found' | 'unavailable' | 'failed';

export type PageState<T> =
	| { kind: Blocking; title: string; detail: string }
	| { kind: 'ready'; data: T; empty: boolean; stale: string | null; partial: string[] };

/** The parts of a TanStack query result `pageState` reads. */
export interface QueryLike<T> {
	data: T | undefined;
	error: unknown;
	isPending: boolean;
	dataUpdatedAt: number;
}

/** What the page knows about its own answer. */
export interface StateRules<T> {
	/** True when the answer holds nothing to show. */
	isEmpty?: (data: T) => boolean;
	/** Notes on what is missing from the answer (truncated, telemetry unavailable). */
	partial?: (data: T) => string[];
	/** A note when the evidence in the answer is old, even though the request succeeded. */
	stale?: (data: T) => string | null;
}

const BLOCKING: Record<string, Blocking> = {
	unauthenticated: 'signed-out',
	forbidden: 'denied',
	not_found: 'not-found',
	unavailable: 'unavailable'
};

/**
 * Format a fetch time for a stale note, in the master time zone (ADR-039).
 *
 * @param epochMs - When the shown answer arrived.
 * @returns Such as `14:05:09 EST`.
 */
export function fetchedAt(epochMs: number): string {
	return formatZoned(new Date(epochMs), masterZone()).slice(11);
}

/**
 * Decide what the page shows.
 *
 * @param query - The query result.
 * @param rules - The page's own empty, partial, and stale rules.
 * @returns One state.
 */
export function pageState<T>(query: QueryLike<T>, rules: StateRules<T> = {}): PageState<T> {
	const data = query.data;
	if (data === undefined) {
		if (query.error === null || query.error === undefined) {
			return { kind: 'loading', title: 'Loading', detail: 'Asking vakr-api…' };
		}
		const { title, detail } = describeFailure(query.error);
		const kind = query.error instanceof ApiFailure ? BLOCKING[query.error.kind] : undefined;
		return { kind: kind ?? 'failed', title, detail };
	}
	const notes: string[] = [];
	if (query.error !== null && query.error !== undefined) {
		const why = describeFailure(query.error).detail.replace(/\.$/, '');
		notes.push(
			`The last refresh failed (${why}); showing the answer from ${fetchedAt(query.dataUpdatedAt)}.`
		);
	}
	const evidence = rules.stale?.(data) ?? null;
	if (evidence) notes.push(evidence);
	return {
		kind: 'ready',
		data,
		empty: rules.isEmpty?.(data) ?? false,
		stale: notes.length > 0 ? notes.join(' ') : null,
		// Two parts of one answer can give the same note: once is enough, and a list needs it so.
		partial: [...new Set(rules.partial?.(data) ?? [])]
	};
}

/**
 * Say in a few words what one block holds, where there is no room for its whole state (UI-014).
 *
 * "None" is an answer, so only a real answer may say it (Appendix E.58 #3).
 *
 * @param state - The block's state.
 * @param words - Words for the answer.
 * @returns The words; `loading` until the answer is there, `could not be read` when it failed.
 */
export function noteOf<T>(state: PageState<T>, words: (data: T) => string): string {
	if (state.kind === 'ready') return words(state.data);
	return state.kind === 'loading' ? 'loading' : 'could not be read';
}

/**
 * Turn the API's health of its stores and collectors into partial notes (UI-014, UI-015).
 *
 * @param health - `health` of a list or detail answer.
 * @returns One sentence per unhealthy part; empty when everything is healthy.
 */
export function healthNotes(health: HealthView | null | undefined): string[] {
	if (!health) return [];
	const notes: string[] = [];
	if (health.metadata.value !== 'ok') {
		notes.push(`Inventory database: ${health.metadata.text}.`);
	}
	if (health.telemetry.value !== 'ok') {
		notes.push(
			`Telemetry unavailable (${health.telemetry.reason ?? health.telemetry.text}): ` +
				'devices without fresh evidence show Unknown, not Down.'
		);
	}
	for (const c of health.collectors) {
		if (c.state.value === 'healthy') continue;
		const why = c.state.value === null ? (c.state.reason ?? 'no health report') : c.state.text;
		notes.push(`Collector ${c.position}: ${why}; its devices' states are less certain.`);
	}
	return notes;
}

/**
 * Notes for an answer whose current values may be missing (UI-014).
 *
 * @param telemetry - `telemetry` of the answer: `ok`, or why the values are not there.
 * @returns One sentence; empty when the values are there.
 */
export function valuesNotes(telemetry: Reading): string[] {
	const { value, reason, text } = telemetry;
	return value === 'ok' ? [] : [`Current values unavailable: ${reason ?? text}.`];
}

/**
 * Notes for a custom page whose answer lacks current values, or a part of the inventory (UI-014).
 *
 * @param view - The page's answer.
 * @returns Notes; empty when the answer is whole.
 */
export function viewNotes(view: Pick<DashboardView, 'telemetry' | 'truncated'>): string[] {
	return [
		...valuesNotes(view.telemetry),
		...(view.truncated ? ['The inventory is larger than one read covers (E.29).'] : [])
	];
}

/** The completeness fields that list, graph, and ranking answers share. */
export interface Completeness {
	truncated?: boolean;
	available?: boolean;
	reason?: string | null;
}

/**
 * Notes for an answer that the API cut short or could not compute.
 *
 * @param answer - Any answer with `truncated` and, for telemetry views, `available`/`reason`.
 * @param what - What was cut short, such as `devices`.
 * @returns Notes; empty when the answer is complete.
 */
export function completenessNotes(answer: Completeness, what: string): string[] {
	const notes: string[] = [];
	if (answer.available === false) {
		notes.push(`Not available: ${answer.reason ?? 'telemetry cannot be read'}.`);
	}
	if (answer.truncated)
		notes.push(`Only part of the ${what} is shown: the answer reached its bound.`);
	return notes;
}
