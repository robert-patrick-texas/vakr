/**
 * A choice of how a page draws something, kept in this browser as the theme is (Appendix E.58).
 *
 * Nothing is sent to vakr. Where the browser blocks storage, the choice holds until the page is
 * left. A stored value that is no longer a choice counts as none.
 *
 * @example
 * ```ts
 * keptChoice('vakr.delay', ['line', 'range', 'colour'], 'range');
 * ```
 *
 * @packageDocumentation
 */

/**
 * Check a word against the choices.
 *
 * @param value - Such as a parameter of the address.
 * @param choices - The words that count.
 * @returns The choice, or null.
 */
export function asChoice<T extends string>(
	value: string | null | undefined,
	choices: readonly T[]
): T | null {
	return choices.find((choice) => choice === value) ?? null;
}

/**
 * Read a kept choice.
 *
 * @param key - Its name in the browser's storage.
 * @param choices - The words that count.
 * @param otherwise - The choice of a person who made none.
 * @returns The choice.
 */
export function keptChoice<T extends string>(key: string, choices: readonly T[], otherwise: T): T {
	try {
		return asChoice(localStorage.getItem(key), choices) ?? otherwise;
	} catch {
		return otherwise;
	}
}

/**
 * Keep a choice.
 *
 * @param key - Its name in the browser's storage.
 * @param value - The choice.
 */
export function keepChoice(key: string, value: string): void {
	try {
		localStorage.setItem(key, value);
	} catch {
		// Storage is blocked: the page still shows the choice until it is left.
	}
}
