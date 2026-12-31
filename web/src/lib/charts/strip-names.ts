/**
 * The names of a group in the narrow place at the left of a ping strip (UI-011; Appendix E.79).
 *
 * That place has the width of the value axis, about eight letters. So a name leaves out the words that every
 * name of the group begins with, and those that every one ends with. Where the rest is still too long, its end
 * stays. Where two devices would then read the same, such as those of two sites, each name keeps its first
 * letters and its end. The whole name is in the key above, in the title and for a screen reader.
 *
 * @example
 * ```ts
 * stripNames(['hou-acc-01', 'hou-acc-02'], 52); // ['…01', '…02']
 * stripNames(['hou-rtr-01', 'dal-rtr-01'], 52); // ['hou-…01', 'dal-…01']
 * ```
 *
 * @packageDocumentation
 */
import { measured, type Measure } from '#lib/plots/letters.ts';

const CUT = '…';
/** What parts the words of a name. */
const APART = /[^\p{L}\p{N}]/u;
/** How many letters a name keeps at its end when its middle goes, in the order to try: mostly it is a number. */
const ENDS = [2, 3, 4, 5, 1];

/** What stands around the rest of a name, and what has the room. */
interface Place {
	before: string;
	after: string;
	fits: (text: string) => boolean;
}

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
 * Cut a name at its start.
 *
 * @param name - The letters that are not shared.
 * @param place - What stands around them, and what fits.
 * @returns Such as `…ution-01`.
 */
function keepEnd(name: readonly string[], place: Place): string {
	const { after, fits } = place;
	const kept = [...name];
	const text = () => `${CUT}${kept.join('')}${after}`;
	while (kept.length > 1 && !fits(text())) kept.shift();
	return text();
}

/**
 * Cut a name in its middle.
 *
 * @param name - The letters that are not shared.
 * @param last - How many letters stay at the end.
 * @param place - What stands around them, and what fits.
 * @returns Such as `hou-…01`.
 */
function keepBoth(name: readonly string[], last: number, place: Place): string {
	const { before, after, fits } = place;
	const front = name.slice(0, -last);
	const end = `${CUT}${name.slice(-last).join('')}${after}`;
	const text = () => (front.length > 0 ? `${before}${front.join('')}${end}` : end);
	while (front.length > 0 && !fits(text())) front.pop();
	return text();
}

/**
 * Cut the names of a group to their room.
 *
 * @param names - The whole names.
 * @param room - Pixels, in the letters that `wide` measures.
 * @param wide - Measures a text.
 * @returns A name for each, in their order; no two alike where the room allows it.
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
	const place = { before: start > 0 ? CUT : '', after: end > 0 ? CUT : '', fits };
	const each = (cut: (name: string[]) => string) =>
		rests.map((rest) => {
			const name = rest.slice(0, rest.length - end);
			const whole = `${place.before}${name.join('')}${place.after}`;
			return fits(whole) ? whole : cut(name);
		});
	const apart = (cut: string[]) => new Set(cut).size === cut.length;
	// The end of a name mostly has its number, so the letters before it go first.
	const ends = each((name) => keepEnd(name, place));
	if (apart(ends)) return ends;
	for (const last of ENDS) {
		const both = each((name) => keepBoth(name, last, place));
		if (apart(both)) return both;
	}
	return ends;
}
