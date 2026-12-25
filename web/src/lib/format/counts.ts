/**
 * Counts with their nouns, for what a person reads (UI-011).
 *
 * @example
 * ```ts
 * some(1, 'site'); // '1 site'
 * ```
 *
 * @packageDocumentation
 */

/**
 * Say a count with its noun, such as `1 device` or `2 devices`.
 *
 * @param n - The count.
 * @param noun - The noun in the singular.
 * @returns The phrase.
 */
export function some(n: number, noun: string): string {
	return `${n} ${noun}${n === 1 ? '' : 's'}`;
}

/**
 * Say how many of some things were there already.
 *
 * @param n - The count.
 * @returns Such as `1 was` or `2 were`.
 */
export const were = (n: number): string => `${n} ${n === 1 ? 'was' : 'were'}`;
