/**
 * What a search found, in words (12.1, UI-011, E.73 #5).
 *
 * @example
 * ```ts
 * foundText(view); // '2 devices, 120 interfaces (the first 50 are shown).'
 * ```
 *
 * @packageDocumentation
 */
import type { SearchHit } from '#lib/api/types.ts';
import { some } from './counts.ts';

/** Said whenever the search did not read all: a count, or none, is then not the last word. */
const MISSING = ' vakr holds more records than a search reads, so some may be missing.';

/** The parts of a search's answer that the words need. */
export interface Found {
	hits: Pick<SearchHit, 'kind'>[];
	/** Pairs of a kind and its number of matches. */
	totals: (string | number)[][];
	/** The search did not read the whole inventory. */
	partial: boolean;
}

/**
 * Say how many records of each kind match, and how many of them the page shows.
 *
 * @param found - The API's answer.
 * @returns One or two sentences. A kind without a match is left out.
 */
export function foundText(found: Found): string {
	const parts = found.totals
		.map(([kind, n]) => [String(kind), Number(n)] as const)
		.filter(([, n]) => n > 0)
		.map(([kind, n]) => {
			const shown = found.hits.filter((hit) => hit.kind === kind).length;
			if (shown >= n) return some(n, kind);
			return `${some(n, kind)} (the first ${shown} are shown)`;
		});
	return `${parts.join(', ')}.${found.partial ? MISSING : ''}`;
}

/**
 * Say that nothing matches.
 *
 * @param q - The text of the search.
 * @param partial - The search did not read the whole inventory.
 * @returns One or two sentences.
 */
export const noneText = (q: string, partial = false): string =>
	`Nothing matches “${q}”.${partial ? MISSING : ''}`;
