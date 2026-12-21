/**
 * One status line made of sentences, with one space between them (UI-011, E.50).
 *
 * Svelte drops the white space at the start of a block, so `selected.{#if outcome} {outcome}`
 * shows "2 selected.Changed 2". A status line joins its sentences here instead.
 *
 * @example
 * ```ts
 * sentences('2 selected.', 'Changed 2; 0 already so.'); // '2 selected. Changed 2; 0 already so.'
 * sentences('0 selected.', null); // '0 selected.'
 * ```
 *
 * @packageDocumentation
 */

/**
 * Join the sentences that are given, leaving out an empty one.
 *
 * @param parts - Each a sentence, or `null`, `undefined`, `false` or `''` for none.
 * @returns The sentences with one space between them.
 */
export function sentences(...parts: (string | null | undefined | false)[]): string {
	return parts.filter((part): part is string => Boolean(part)).join(' ');
}
