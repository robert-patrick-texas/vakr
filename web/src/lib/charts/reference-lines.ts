/**
 * The level lines of a traffic or use graph: the capacity, and the 95th percentile (12.6, E.41 #16,
 * E.72).
 *
 * Each line takes its direction's colour, and its label names the direction in words, so colour is
 * never the only sign. The capacity is dotted, and the 95th percentile has a long dash and a dot. The labels
 * stand in the order of their lines, and never print over each other, however close the lines are.
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';
import type { Palette } from './palette.ts';
import { isPercentile } from './percentile.ts';
import { backgroundOf } from './picture-menu.ts';

/** One line, in the display unit; `kind` is that of the API's reference. */
export interface ReferenceLine {
	kind: string;
	value: number;
	label: string;
}

/** The look of each sort of line, in CSS pixels. */
const CAPACITY = { dash: [2, 4], width: 1 };
const PERCENTILE = { dash: [12, 3, 2, 3], width: 1.5 };
/** Opacity of the page's colour behind a label. */
const BEHIND_WORDS = 0.8;

/**
 * Place the labels of some lines.
 *
 * A label stands above its line, where neither the next line above nor that line's label is in its way.
 * Else it stands under its line, and away from the label before it. At the plot's bottom edge all of
 * them move up.
 *
 * @param ys - The lines' heights on the canvas, from the top.
 * @param bottom - The plot's bottom edge.
 * @param size - The font size.
 * @returns Each label's baseline, in the order of `ys`.
 */
export function labelBaselines(ys: number[], bottom: number, size: number): number[] {
	const gap = size / 4;
	const order = ys.map((_, i) => i).sort((a, b) => (ys[a] ?? 0) - (ys[b] ?? 0) || a - b);
	const placed: number[] = [];
	order.forEach((i, rank) => {
		const y = ys[i] ?? 0;
		const [before = -Infinity, line = -Infinity] = [placed[rank - 1], ys[order[rank - 1] ?? -1]];
		const free = y - gap - size >= Math.max(before, line) + gap;
		placed.push(free ? y - gap : Math.max(y + size, before + size + gap));
	});
	let limit = bottom;
	for (let rank = placed.length - 1; rank >= 0; rank -= 1) {
		placed[rank] = Math.min(placed[rank] ?? 0, limit);
		limit = (placed[rank] ?? 0) - size - gap;
	}
	return ys.map((_, i) => placed[order.indexOf(i)] ?? 0);
}

/**
 * Build the draw hook for the level lines.
 *
 * @param refs - The lines.
 * @param palette - Colours.
 * @returns A `draw` hook.
 */
export function referenceHook(refs: ReferenceLine[], palette: Palette): (u: uPlot) => void {
	const colorOf = (kind: string) =>
		kind.endsWith('_in')
			? palette.inbound
			: kind.endsWith('_out')
				? palette.outbound
				: palette.muted;
	return (u: uPlot) => {
		const { ctx } = u;
		const { left, top, width, height } = u.bbox;
		const size = Math.round(11 * devicePixelRatio);
		const ys = refs.map((r) => u.valToPos(r.value, 'y', true));
		if (!ys.every(Number.isFinite)) return;
		const baselines = labelBaselines(ys, top + height, size);
		ctx.save();
		ctx.font = `${size}px ${getComputedStyle(u.root).fontFamily}`;
		// The axes are drawn first and leave their own alignment behind.
		ctx.textAlign = 'left';
		ctx.textBaseline = 'alphabetic';
		refs.forEach((ref, i) => {
			const y = ys[i] ?? 0;
			const look = isPercentile(ref.kind) ? PERCENTILE : CAPACITY;
			ctx.setLineDash(look.dash.map((part) => part * devicePixelRatio));
			ctx.lineWidth = look.width * devicePixelRatio;
			ctx.strokeStyle = colorOf(ref.kind);
			ctx.beginPath();
			ctx.moveTo(left, y);
			ctx.lineTo(left + width, y);
			ctx.stroke();
		});
		refs.forEach((ref, i) => {
			// Beside the letter of a gap that starts at the edge, and never on it.
			const [x, y] = [left + 16 * devicePixelRatio, baselines[i] ?? 0];
			// The words come last, on the colour of the page: peaks and other lines pass behind them.
			ctx.globalAlpha = BEHIND_WORDS;
			ctx.fillStyle = backgroundOf(u.root);
			ctx.fillRect(x - size / 4, y - size, ctx.measureText(ref.label).width + size / 2, size * 1.2);
			ctx.globalAlpha = 1;
			ctx.fillStyle = palette.words; // a series colour is too faint for words in some themes
			ctx.fillText(ref.label, x, y);
		});
		ctx.restore();
	};
}
