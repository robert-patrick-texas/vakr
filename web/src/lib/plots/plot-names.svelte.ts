/**
 * The names that a plot writes, by the rule of every list (UI-011; Appendix E.62 #14, E.63 #16).
 *
 * The domain that the names on the page share is left out. Where the rest has no room, the part that is like
 * other names gives way, and never the letters that tell one device from another. A plot is a drawing, which
 * no box cuts, so the names are cut here. The mark has the whole name in its words and beside it.
 *
 * @packageDocumentation
 */
import { shownNames, type NameKind } from '#lib/state/names-shown.svelte.ts';
import { fit, measured, type Measure } from './letters.ts';

/**
 * Note the names of a plot while it is on the page: they are compared with all others there. Call it while the
 * component initialises.
 *
 * @param names - The names of now.
 * @param of - What they are the names of.
 */
export function noteNames(names: () => readonly string[], of: NameKind = 'device'): void {
	$effect(() => {
		const ends = names().map((name) => shownNames[of].note(name));
		return () => ends.forEach((end) => end());
	});
}

/**
 * Write a name in the room that it has.
 *
 * @param name - The whole name.
 * @param room - Pixels; without it only the shared domain goes.
 * @param bold - Written as a name that counts.
 * @param of - What it is the name of.
 * @param wide - Measures a name.
 * @returns Such as `hou-dc1-dis…-sw-01`.
 */
export function plotName(
	name: string,
	room = Infinity,
	bold = true,
	of: NameKind = 'device',
	wide: Measure = measured
): string {
	const { front, middle, end } = shownNames[of].partsOf(name);
	const text = `${front}${middle}${end}`;
	if (wide(text, bold) <= room) return text;
	if (middle === '') return fit(text, room, bold, wide);
	const left = room - wide(`${front}${end}`, bold);
	return `${front}${fit(middle, left, bold, wide)}${end}`;
}
