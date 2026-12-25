/**
 * The capacity lines of a traffic graph: one, or one for each direction (12.6, E.41 #16).
 *
 * Each line takes its direction's colour, and its label names the direction
 * in words, so colour is never the only sign. The higher line's label stands
 * above it and the lower line's under it, so they never print over each
 * other, however close the rates are.
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';
import type { Palette } from './uplot-options.ts';

/** One line, in the display unit; `kind` is `capacity`, `capacity_in`, or `capacity_out`. */
export interface ReferenceLine {
	kind: string;
	value: number;
	label: string;
}

/**
 * Place the labels of one or two lines.
 *
 * @param ys - The lines' heights on the canvas, from the top.
 * @param bottom - The plot's bottom edge.
 * @param size - The font size.
 * @returns Each label's baseline, in the order of `ys`.
 */
export function labelBaselines(ys: number[], bottom: number, size: number): number[] {
	const gap = size / 4;
	const highest = ys.indexOf(Math.min(...ys));
	const above = (ys[highest] ?? 0) - gap;
	return ys.map((y, i) => {
		if (i === highest) return above;
		if (y + size + gap <= bottom) return y + size;
		// No room under the line: between the two lines, or else over the other label.
		return y - gap - size >= above + gap ? y - gap : above - gap - size;
	});
}

/**
 * Build the draw hook for the capacity lines.
 *
 * @param refs - The lines.
 * @param palette - Colours.
 * @returns A `draw` hook.
 */
export function referenceHook(refs: ReferenceLine[], palette: Palette): (u: uPlot) => void {
	const colors: Record<string, string> = {
		capacity_in: palette.inbound,
		capacity_out: palette.outbound
	};
	return (u: uPlot) => {
		const { ctx } = u;
		const { left, top, width, height } = u.bbox;
		const size = Math.round(11 * devicePixelRatio);
		const ys = refs.map((r) => u.valToPos(r.value, 'y', true));
		if (!ys.every(Number.isFinite)) return;
		const baselines = labelBaselines(ys, top + height, size);
		ctx.save();
		ctx.setLineDash([2 * devicePixelRatio, 4 * devicePixelRatio]);
		ctx.font = `${size}px ${getComputedStyle(u.root).fontFamily}`;
		// The axes are drawn first and leave their own alignment behind.
		ctx.textAlign = 'left';
		ctx.textBaseline = 'alphabetic';
		refs.forEach((ref, i) => {
			const y = ys[i] ?? 0;
			ctx.strokeStyle = colors[ref.kind] ?? palette.muted;
			ctx.fillStyle = palette.words; // a series colour is too faint for words in some themes
			ctx.beginPath();
			ctx.moveTo(left, y);
			ctx.lineTo(left + width, y);
			ctx.stroke();
			// Beside the letter of a gap that starts at the edge, and never on it.
			ctx.fillText(ref.label, left + 16 * devicePixelRatio, baselines[i] ?? y);
		});
		ctx.restore();
	};
}
