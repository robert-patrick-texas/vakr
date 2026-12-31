/**
 * How wide the names of a plot are, in the font that the page has (Appendix E.63 #15).
 *
 * Every system has its own font, so a width for each letter is only a guess: with it a name at an edge of the
 * drawing lost a part of a letter. A canvas measures the text itself. A theme or a font that comes later
 * measures again.
 *
 * @example
 * ```ts
 * fit('a-very-long-name-of-a-device', 90); // 'a-very-long-na…'
 * ```
 *
 * @packageDocumentation
 */
import { createSubscriber } from 'svelte/reactivity';

/** Measures a name: bold, as the names that count are, or not. */
export type Measure = (text: string, bold?: boolean) => number;

/** The letters of a plot (`PlotFrame`), in CSS pixels: the size that `measured` takes. */
export const SIZE = 12;
const LETTER = 6.6;

/**
 * Guess the width of a name, where nothing can measure it.
 *
 * @param text - The name.
 * @returns Pixels.
 */
export const roughly: Measure = (text) => text.length * LETTER;

const heard = createSubscriber((update) => {
	addEventListener('themechange', update);
	document.fonts.addEventListener('loadingdone', update);
	return () => {
		removeEventListener('themechange', update);
		document.fonts.removeEventListener('loadingdone', update);
	};
});
let pen: CanvasRenderingContext2D | null | undefined;

/**
 * Measure a name in the font of the page. A `$derived` that calls this runs again when the font changes.
 *
 * @param text - The name.
 * @param bold - Written as a name that counts.
 * @returns Pixels, a whole one more than the letters take.
 */
export const measured: Measure = (text, bold = true) => {
	if (typeof document === 'undefined') return roughly(text);
	heard();
	pen ??= document.createElement('canvas').getContext('2d');
	if (!pen) return roughly(text);
	pen.font = `${bold ? 600 : 400} ${SIZE}px ${getComputedStyle(document.body).fontFamily}`;
	return Math.ceil(pen.measureText(text).width) + 1;
};

/**
 * Cut a name to its room.
 *
 * @param text - The name.
 * @param room - Pixels.
 * @param bold - Written as a name that counts.
 * @param wide - Measures a name.
 * @returns The name, or its beginning with "…".
 */
export function fit(text: string, room: number, bold = true, wide: Measure = measured): string {
	if (wide(text, bold) <= room) return text;
	const letters = [...text];
	while (letters.length > 1 && wide(`${letters.join('')}…`, bold) > room) letters.pop();
	return `${letters.join('')}…`;
}
