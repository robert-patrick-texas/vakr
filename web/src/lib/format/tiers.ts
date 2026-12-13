/**
 * The three tiers of interfaces in words (META-011, Appendix E.42).
 *
 * A mark by a person or the file decides first, then a keyword in the
 * interface's description, else the interface is Other.
 *
 * @example
 * ```ts
 * tierSource({ interest: null, keyword_interest: 'primary', effective_interest: 'primary' });
 * // 'Primary (from its description)'
 * ```
 *
 * @packageDocumentation
 */
import type { AnnotationOut } from '#lib/api/types.ts';

/** A tier as the API names it. */
export type Tier = AnnotationOut['effective_interest'];

/** The tiers as the API names them, in list order. */
export const TIER_VALUES = ['high', 'primary', 'secondary'] as const satisfies readonly Tier[];

/** What the pages call each tier. */
export const TIERS: Record<Tier, string> = {
	high: 'High priority',
	primary: 'Primary',
	secondary: 'Other'
};

const MARKERS: Record<string, string> = { ...TIERS, sticky: 'Sticky' };

/**
 * A list row's label in words.
 *
 * @param marker - `sticky`, `WAN`, `high`, or `primary`.
 * @returns The word to show.
 */
export function markerWord(marker: string): string {
	return MARKERS[marker] ?? marker;
}

/**
 * The tier that counts, and where it comes from (E.42 decision 8).
 *
 * @param a - The annotation.
 * @returns Such as `High priority (marked)`.
 */
export function tierSource(
	a: Pick<AnnotationOut, 'interest' | 'keyword_interest' | 'effective_interest'>
): string {
	const why = a.interest ? 'marked' : a.keyword_interest ? 'from its description' : 'not marked';
	return `${TIERS[a.effective_interest]} (${why})`;
}
