/**
 * The four tiers of interfaces in words (META-011, Appendix E.42, E.45).
 *
 * A mark by a person or the file decides first, then a keyword in the
 * interface's description, then a policy rule (E.52), else the interface is
 * Other. A mark or a keyword makes an interface Ignored: vakr polls nothing of
 * it (E.48).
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
export const TIER_VALUES = [
	'high',
	'primary',
	'secondary',
	'ignored'
] as const satisfies readonly Tier[];

/** The tiers that have graphs, for a dashboard's filter: all but Ignored (E.45 #18). */
export const GRAPHED_TIERS = TIER_VALUES.filter((t) => t !== 'ignored');

/** What the pages call each tier. */
export const TIERS: Record<Tier, string> = {
	high: 'High priority',
	primary: 'Primary',
	secondary: 'Other',
	ignored: 'Ignored'
};

const MARKERS: Record<string, string> = { ...TIERS, sticky: 'Sticky' };

/**
 * A list row's label in words.
 *
 * @param marker - `sticky`, `WAN`, `high`, `primary`, or `ignored`.
 * @returns The word to show.
 */
export function markerWord(marker: string): string {
	return MARKERS[marker] ?? marker;
}

/**
 * The tier that counts, and where it comes from (E.42 decision 8).
 *
 * @param a - The annotation.
 * @returns Such as `High priority (marked)`, `Ignored (by keyword shutdown)` or
 *   `Primary (by a policy rule)`.
 */
export function tierSource(
	a: Pick<AnnotationOut, 'interest' | 'keyword_interest' | 'effective_interest'> & {
		keyword?: string | null;
		rule_interest?: AnnotationOut['rule_interest'];
	}
): string {
	const said = a.keyword ? `by keyword ${a.keyword}` : 'from its description';
	const rule = a.rule_interest ? 'by a policy rule' : 'not marked';
	// A keyword's Ignored doesn't count on a circuit (E.48 decision 21): the rule's tier or Other does.
	const why = a.interest ? 'marked' : a.keyword_interest === a.effective_interest ? said : rule;
	return `${TIERS[a.effective_interest]} (${why})`;
}
