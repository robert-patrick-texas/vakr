/**
 * How a graph says that a sum lacks an interface: "at least 3.2 Gbit/s (3 of 4)" in its key and on the
 * slider, and a hatched stretch behind its line (Appendix E.78; RATE-004, UI-010, UI-011).
 *
 * The hatch is another look than the grey of "no data", and in no theme a matter of colour. A graph
 * that is no sum gets its words back as they are, so every graph calls this and none has to ask.
 *
 * @example
 * ```ts
 * sumText(sumIn(series), at, '3.20 Gbit/s'); // 'at least 3.20 Gbit/s (3 of 4)'
 * ```
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';
import type { Series } from '#lib/api/types.ts';
import { withAlpha, type Palette } from './palette.ts';
import { backgroundOf } from './picture-menu.ts';
import type { SummedSeries, Whole } from './sums.ts';

/** A stretch in which a sum lacks an interface, in Unix seconds, with its words. */
export interface Hatched {
	start: number;
	end: number;
	says: string;
}

/** Between two lines of the hatch, their width, and the size of the words, in CSS pixels. */
const [APART, WIDE, WORDS] = [7, 1, 11];
/** Opacity of the hatch: lighter than any line of a graph. */
const LIGHT = 0.4;
/** Opacity of the page's colour behind the words. */
const BEHIND_WORDS = 0.8;

/**
 * What a series rests on, where it is a sum.
 *
 * @param s - The series.
 * @returns Null for the series of one interface.
 */
export function sumIn(s: Series): Whole | null {
	return 'sum' in s ? (s as SummedSeries).sum : null;
}

/**
 * Say how many interfaces of a sum were measured the whole time.
 *
 * @param whole - How many.
 * @param of - How many were asked for.
 * @returns Such as `3 of 4`; `in part` where each one that was measured lacks a part of the time.
 */
function countOf(whole: number, of: number): string {
	return whole > 0 ? `${whole} of ${of}` : 'in part';
}

/**
 * Say with a value how much of the sum it is.
 *
 * @param sum - What the series rests on; null for one that is no sum.
 * @param at - The time of the value, in Unix seconds.
 * @param text - The value in words.
 * @returns Such as `at least 3.20 Gbit/s (3 of 4)`, or `(in part)` where none was measured the whole time;
 * `3.20 Gbit/s (3 of 4)` where the fourth has no reading in the whole window; the words as they are for a
 * whole sum, and for a gap.
 */
export function sumText(sum: Whole | null, at: number, text: string): string {
	if (!sum) return text;
	const lack = sum.lacks.find((l) => at >= l.start && at < l.end);
	const inIt = sum.of - sum.never.length;
	if (lack?.gap || inIt === 0 || (!lack && inIt === sum.of)) return text;
	const some = countOf(inIt - (lack?.ids.length ?? 0), sum.of);
	return `${lack && !sum.share ? 'at least ' : ''}${text} (${some})`;
}

/**
 * The stretches of a graph to hatch: where a sum goes on without an interface. Both directions seldom
 * differ, so a stretch that they share is there once.
 *
 * @param series - The series of the graph.
 * @param says - The words of a stretch, if not "at least (3 of 4)".
 * @returns The stretches; none for a graph of one interface.
 */
export function hatchedOf(
	series: readonly Series[],
	says?: (ids: readonly string[]) => string
): Hatched[] {
	const all = series.flatMap((s) => {
		const sum = sumIn(s);
		const inIt = sum ? sum.of - sum.never.length : 0;
		return (sum?.lacks ?? [])
			.filter((l) => !l.gap)
			.map(({ start, end, ids }): Hatched => {
				const some = countOf(inIt - ids.length, sum?.of ?? 0);
				return { start, end, says: says?.(ids) ?? (sum?.share ? some : `at least (${some})`) };
			});
	});
	return [...new Map(all.map((h) => [`${h.start} ${h.end}`, h])).values()];
}

/**
 * Draw in each stretch that is in sight, and nowhere else.
 *
 * @param u - The chart.
 * @param stretches - The stretches.
 * @param draw - Draws one, from its left to its right end on the canvas.
 */
function inEach(
	u: uPlot,
	stretches: readonly Hatched[],
	draw: (x0: number, x1: number, says: string) => void
): void {
	const { ctx } = u;
	const { left, top, width, height } = u.bbox;
	for (const { start, end, says } of stretches) {
		const x0 = Math.max(left, u.valToPos(start, 'x', true));
		const x1 = Math.min(left + width, u.valToPos(end, 'x', true));
		if (!(x1 > x0)) continue;
		ctx.save();
		ctx.beginPath();
		ctx.rect(x0, top, Math.max(x1 - x0, 1), height);
		ctx.clip();
		draw(x0, x1, says);
		ctx.restore();
	}
}

const dots = (px: number) => px * devicePixelRatio;

/**
 * Build the draw hook that hatches the stretches, behind the lines of the graph.
 *
 * @param stretches - The stretches.
 * @param palette - Colours.
 * @returns A `drawClear` hook.
 */
export function hatchHook(stretches: readonly Hatched[], palette: Palette): (u: uPlot) => void {
	return (u) => {
		const { ctx } = u;
		const { top, height } = u.bbox;
		inEach(u, stretches, (x0, x1) => {
			ctx.strokeStyle = withAlpha(palette.muted, LIGHT);
			ctx.lineWidth = dots(WIDE);
			ctx.beginPath();
			// From a fixed place, so that two stretches that touch have one pattern.
			const from = Math.floor((x0 - height) / dots(APART)) * dots(APART);
			for (let x = from; x < x1; x += dots(APART)) {
				ctx.moveTo(x, top + height);
				ctx.lineTo(x + height, top);
			}
			ctx.stroke();
		});
	};
}

/**
 * Build the draw hook for the words of the stretches that have the room. They come after the lines of the graph
 * and of its levels, which would run through them.
 *
 * @param stretches - The stretches.
 * @param palette - Colours.
 * @returns A `draw` hook.
 */
export function hatchWords(stretches: readonly Hatched[], palette: Palette): (u: uPlot) => void {
	return (u) => {
		const { ctx } = u;
		const { top } = u.bbox;
		inEach(u, stretches, (x0, x1, says) => {
			ctx.font = `${Math.round(dots(WORDS))}px ${getComputedStyle(u.root).fontFamily}`;
			ctx.textAlign = 'left';
			ctx.textBaseline = 'alphabetic';
			const wide = ctx.measureText(says).width;
			if (wide + dots(8) > x1 - x0) return;
			ctx.globalAlpha = BEHIND_WORDS;
			ctx.fillStyle = backgroundOf(u.root);
			ctx.fillRect(x0 + dots(2), top + dots(1), wide + dots(4), dots(WORDS + 4));
			ctx.globalAlpha = 1;
			ctx.fillStyle = palette.words;
			ctx.fillText(says, x0 + dots(4), top + dots(12));
		});
	};
}
