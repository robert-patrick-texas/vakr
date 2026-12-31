/**
 * The names of a group in the narrow place at the left of a ping strip (UI-011; Appendix E.79).
 *
 * That place has the width of the value axis, about eight letters. So a name leaves out the words that every
 * name of the group begins with, and those that every one ends with. What is left tells the devices of the
 * group apart. The whole name is in the key above, in the title and for a screen reader.
 *
 * @example
 * ```ts
 * stripNames(['hou-acc-01', 'hou-acc-02'], 52); // ['…01', '…02']
 * ```
 *
 * @packageDocumentation
 */
import { measured, type Measure } from '#lib/plots/letters.ts';

const CUT = '…';
/** What parts the words of a name. */
const APART = /[^\p{L}\p{N}]/u;

/**
 * Count the letters of the whole words with which every name begins.
 *
 * @param names - The names, as letters.
 * @returns The count; 0 for a single name.
 */
function sharedStart(names: readonly string[][]): number {
	const [first = [], ...others] = names;
	if (others.length === 0) return 0;
	const at = first.findIndex((letter, i) => others.some((o) => o[i] !== letter));
	const same = first.slice(0, at < 0 ? first.length : at);
	return same.findLastIndex((letter) => APART.test(letter)) + 1;
}

/**
 * Cut the names of a group to their room.
 *
 * @param names - The whole names.
 * @param room - Pixels, in the letters that `wide` measures.
 * @param wide - Measures a text.
 * @returns A name for each, in their order.
 */
export function stripNames(
	names: readonly string[],
	room: number,
	wide: Measure = measured
): string[] {
	const fits = (text: string) => wide(text, false) <= room;
	if (names.every(fits)) return [...names];
	const letters = names.map((name) => [...name]);
	const start = sharedStart(letters);
	const rests = letters.map((name) => name.slice(start));
	const end = sharedStart(rests.map((name) => [...name].reverse()));
	return rests.map((name) => {
		const kept = name.slice(0, name.length - end);
		const text = () => `${start > 0 ? CUT : ''}${kept.join('')}${end > 0 ? CUT : ''}`;
		if (fits(text())) return text();
		// The end of a name mostly has its number, so the letters before it go first.
		const tail = () => `${CUT}${kept.join('')}${end > 0 ? CUT : ''}`;
		while (kept.length > 1 && !fits(tail())) kept.shift();
		return tail();
	});
}
