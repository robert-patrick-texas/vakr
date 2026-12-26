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

/** The parts of a search's answer that the words need. */
export interface Found {
	hits: Pick<SearchHit, 'kind'>[];
	/** Pairs of a kind and its number of matches. */
	totals: (string | number)[][];
	truncated: boolean;
}

/**
 * Say how many records of each kind match, and how many of them the page shows.
 *
 * @param found - The API's answer.
 * @returns One or two sentences. A kind without a match is left out.
 */
export function foundText(found: Found): string {
	let cut = false;
	const parts = found.totals
		.map(([kind, n]) => [String(kind), Number(n)] as const)
		.filter(([, n]) => n > 0)
		.map(([kind, n]) => {
			const shown = found.hits.filter((hit) => hit.kind === kind).length;
			if (shown >= n) return some(n, kind);
			cut = true;
			return `${some(n, kind)} (the first ${shown} are shown)`;
		});
	// Cut, but no kind has more than the page shows: the search itself did not read everything.
	const unread = found.truncated && !cut;
	return `${parts.join(', ')}.${unread ? ' vakr holds more records than a search reads, so some may be missing.' : ''}`;
}
