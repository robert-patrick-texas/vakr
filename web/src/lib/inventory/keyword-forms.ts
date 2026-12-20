/**
 * The Keywords page's form: what an admin types, its checks, and its words (META-012, E.48).
 *
 * A keyword matches a description by word, contains or pattern, with Match case for the first
 * two, and gives a tier, a tag, the WAN page, or more than one. The API checks everything again,
 * a pattern's safety included; these checks only save a round trip.
 *
 * @example
 * ```ts
 * toKeywordBody({ ...blankKeyword(), text: 'shutdown', match: 'contains', interest: 'ignored' });
 * ```
 *
 * @packageDocumentation
 */
import type { KeywordIn, KeywordOut } from '#lib/api/types.ts';
import { TIERS } from '#lib/format/tiers.ts';

/** How a keyword matches, as the API names it. */
export type MatchKind = KeywordIn['match'];

/** What the page calls each kind of match. */
export const MATCHES: Record<MatchKind, string> = {
	word: 'Word',
	contains: 'Contains',
	pattern: 'Pattern'
};

/** What the page calls each source. */
export const SOURCES: Record<KeywordOut['source'], string> = {
	packaged: 'Packaged',
	config: 'Config file',
	database: 'This page'
};

/** The tiers a keyword may give: never High priority (E.42 #3). */
export const KEYWORD_TIERS = ['primary', 'secondary', 'ignored'] as const;

/** Longest word or text, and longest pattern (E.48). */
export const MAX_TEXT = 64;
export const MAX_PATTERN = 253;

/** The form's inputs. */
export interface KeywordDraft {
	text: string;
	match: MatchKind;
	match_case: boolean;
	/** The tier it gives; blank gives none. */
	interest: (typeof KEYWORD_TIERS)[number] | '';
	tag: string;
	wan_circuit: boolean;
	sticky: boolean;
}

/**
 * An empty form: a word, without regard to case, that gives nothing yet.
 *
 * @returns The draft.
 */
export function blankKeyword(): KeywordDraft {
	return {
		text: '',
		match: 'word',
		match_case: false,
		interest: '',
		tag: '',
		wan_circuit: false,
		sticky: false
	};
}

/**
 * The draft of a stored keyword.
 *
 * @param k - The keyword.
 * @returns The draft.
 */
export function keywordDraft(k: KeywordOut): KeywordDraft {
	return {
		text: k.text,
		match: k.match,
		match_case: k.match_case,
		interest: k.interest === 'high' || k.interest === null ? '' : k.interest,
		tag: k.tag ?? '',
		wan_circuit: k.wan_circuit,
		sticky: k.sticky
	};
}

/**
 * The body the API takes.
 *
 * @param d - The draft.
 * @returns The body; Match case goes only with word and contains.
 */
export function toKeywordBody(d: KeywordDraft): KeywordIn {
	return {
		text: d.text.trim(),
		match: d.match,
		match_case: d.match !== 'pattern' && d.match_case,
		interest: d.interest === '' ? null : d.interest,
		tag: d.tag.trim() === '' ? null : d.tag.trim(),
		wan_circuit: d.wan_circuit,
		sticky: d.sticky
	};
}

/**
 * Check the form before sending it.
 *
 * @param d - The draft.
 * @returns Why it can't be saved, or `null`.
 */
export function keywordProblem(d: KeywordDraft): string | null {
	const text = d.text.trim();
	const longest = d.match === 'pattern' ? MAX_PATTERN : MAX_TEXT;
	if (text === '') return 'Type a word, a text or a pattern.';
	if (text.length > longest) return `${longest} characters at most.`;
	if (d.match === 'word' && !/^[\p{L}\p{N}]+$/u.test(text))
		return 'A word is letters and digits only. Use Contains for more.';
	if (d.interest === '' && d.tag.trim() === '' && !d.wan_circuit)
		return 'Set a tier, a tag or the WAN page.';
	return null;
}

/**
 * What a keyword gives, in words.
 *
 * @param k - The keyword.
 * @returns Such as `Ignored, tag isp, WAN page`; a dash when nothing.
 */
export function gives(k: Pick<KeywordOut, 'interest' | 'tag' | 'wan_circuit' | 'sticky'>): string {
	const parts = [
		k.interest ? TIERS[k.interest] : null,
		k.tag ? `tag ${k.tag}` : null,
		k.wan_circuit ? 'WAN page' : null,
		k.sticky ? 'sticky' : null
	];
	return parts.filter((p) => p !== null).join(', ') || '–';
}
