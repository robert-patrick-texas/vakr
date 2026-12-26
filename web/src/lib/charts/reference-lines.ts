/**
 * The level lines of a traffic or use graph: the capacity, and the 95th percentile (12.6, E.41 #16,
 * E.72).
 *
 * Each line takes its direction's colour, and its label names the direction in words, so colour is
 * never the only sign. The capacity is dotted, and the 95th percentile has a long dash and a dot. The labels
 * stand in the order of their lines, and never print over each other, however close the lines are.
 * With two collectors, or in a narrow plot, those of the 95th percentile are short, and stand side
 * by side, each at its own line.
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
	/** Such as `p95 in, east`, where the label has no room. */
	short?: string;
}

/** The look of each sort of line, in CSS pixels. */
const CAPACITY = { dash: [2, 4], width: 1 };
const PERCENTILE = { dash: [12, 3, 2, 3], width: 1.5 };
/** Opacity of the page's colour behind a label. */
const BEHIND_WORDS = 0.8;
/** The narrowest plot with long labels, in CSS pixels, and the most figures that have one. */
const [LONG_FROM, LONG_FIGURES] = [480, 2];

/** A label with its width, on the canvas. */
export interface Label {
	/** The height of its line, from the top. */
	y: number;
	width: number;
	/** A short label: it may stand beside another one. */
	short: boolean;
}

/** Where a label stands: its left end and its baseline, on the canvas. */
export interface Spot {
	x: number;
	y: number;
}

/** Where labels may stand: three edges of the plot, on the canvas. */
export interface Room {
	left: number;
	right: number;
	bottom: number;
}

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
 * Place all labels of a plot: the long ones under each other, and the short ones side by side.
 *
 * A short label stands right above its line or right under it, in the first column where it covers
 * no other label. Where a plot is too narrow for that, all of them stand under each other.
 *
 * @param labels - The labels.
 * @param plot - The room for them.
 * @param size - The font size.
 * @returns The left end and the baseline of each label, in the order given.
 */
export function labelSpots(labels: readonly Label[], plot: Room, size: number): Spot[] {
	const gap = size / 4;
	const spots = new Map<Label, Spot>();
	const long = labels.filter((l) => !l.short);
	const stack = (all: readonly Label[]) =>
		labelBaselines(
			all.map((l) => l.y),
			plot.bottom,
			size
		).map((y): Spot => ({ x: plot.left, y }));
	stack(long).forEach((spot, i) => spots.set(long[i] as Label, spot));
	const free = (at: Spot, width: number) =>
		at.y >= size &&
		at.y <= plot.bottom &&
		[...spots].every(
			([other, { x, y }]) =>
				at.x >= x + other.width + gap || x >= at.x + width + gap || Math.abs(at.y - y) >= size + gap
		);
	const short = labels.filter((l) => l.short).toSorted((a, b) => a.y - b.y);
	const step = Math.max(0, ...short.map((l) => l.width)) + 3 * gap;
	const columns = Math.max(1, Math.floor((plot.right - plot.left) / step));
	for (const [rank, label] of short.entries()) {
		const places = Array.from({ length: columns }, (_, n) => {
			const x = plot.left + ((rank + n) % columns) * step;
			return [label.y - gap, label.y + size].map((y): Spot => ({ x, y }));
		});
		const spot = places.flat().find((place) => free(place, label.width));
		if (!spot) return stack(labels);
		spots.set(label, spot);
	}
	return labels.map((l) => spots.get(l) ?? { x: plot.left, y: l.y });
}

/**
 * Draw the lines.
 *
 * @param u - The chart.
 * @param refs - The lines.
 * @param ys - Their heights on the canvas.
 * @param palette - Colours.
 */
function drawLines(u: uPlot, refs: ReferenceLine[], ys: number[], palette: Palette): void {
	const { ctx } = u;
	const { left, width } = u.bbox;
	const colorOf = (kind: string) =>
		kind.endsWith('_in')
			? palette.inbound
			: kind.endsWith('_out')
				? palette.outbound
				: palette.muted;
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
}

/**
 * Build the draw hook for the level lines.
 *
 * @param refs - The lines.
 * @param palette - Colours.
 * @returns A `draw` hook.
 */
export function referenceHook(refs: ReferenceLine[], palette: Palette): (u: uPlot) => void {
	const figures = refs.filter((r) => r.short).length;
	return (u: uPlot) => {
		const { ctx } = u;
		const { left, top, width, height } = u.bbox;
		const size = Math.round(11 * devicePixelRatio);
		const ys = refs.map((r) => u.valToPos(r.value, 'y', true));
		if (!ys.every(Number.isFinite)) return;
		ctx.save();
		ctx.font = `${size}px ${getComputedStyle(u.root).fontFamily}`;
		// The axes are drawn first and leave their own alignment behind.
		ctx.textAlign = 'left';
		ctx.textBaseline = 'alphabetic';
		drawLines(u, refs, ys, palette);
		const narrow = width / devicePixelRatio < LONG_FROM || figures > LONG_FIGURES;
		const words = refs.map((r) => (narrow && r.short) || r.label);
		const labels = refs.map((r, i): Label => {
			const wide = ctx.measureText(words[i] ?? '').width;
			return { y: ys[i] ?? 0, width: wide, short: narrow && r.short !== undefined };
		});
		// Beside the letter of a gap that starts at the edge, and never on it.
		const plot = { left: left + 16 * devicePixelRatio, right: left + width, bottom: top + height };
		labelSpots(labels, plot, size).forEach(({ x, y }, i) => {
			// The words come last, on the colour of the page: peaks and other lines pass behind them.
			ctx.globalAlpha = BEHIND_WORDS;
			ctx.fillStyle = backgroundOf(u.root);
			ctx.fillRect(x - size / 4, y - size, (labels[i]?.width ?? 0) + size / 2, size * 1.2);
			ctx.globalAlpha = 1;
			ctx.fillStyle = palette.words; // a series colour is too faint for words in some themes
			ctx.fillText(words[i] ?? '', x, y);
		});
		ctx.restore();
	};
}
