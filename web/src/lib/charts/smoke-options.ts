/**
 * The uPlot options of the drawing "Smoke", for one collector (12.6, ICMP-009, MPOS-008, UI-010;
 * Appendix E.71).
 *
 * Two hooks draw it, with one path for each shade and each colour: the smoke under the grid, and over it
 * the median as a short stroke for each point, in the colour of its loss, on a thin line. The colour is never the
 * only sign (WEB-T09). On a foot under the zero of the delay, a point with loss has a tick that
 * grows with its step, and one that nobody answered has a mark of the whole height and width. A point that was
 * not measured has nothing. Only `src/lib/charts/` imports uPlot (ADR-035 #10).
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';
import type { Unit } from '#lib/api/types.ts';
import type { DelayPart } from './latency.ts';
import { spreadWords } from './latency-words.ts';
import { oldText } from './newest.ts';
import { atNewest, pageGraph } from './page-graph.ts';
import { LOSS_AXIS, PLOT_LEFT } from './plot-area.ts';
import { formatValue } from './series.ts';
import { NO_ANSWER, lineThrough, stretches, type Smoke } from './smoke.ts';
import type { Palette } from './palette.ts';
import { timeAxis, zonedDate, type ChartOptions } from './uplot-options.ts';

/** Height of a tick on the foot, by the step of its loss, in CSS pixels; the last is the whole foot. */
export const TICKS = [0, 4, 7, 10, 14];
/** The foot, and the space over it. */
const FOOT = 17;
/** Widest tick: a loss stays an upright mark, and no answer a lying one. */
const TICK = 4;
/** Height of a stroke of the median. */
const STROKE = 3;
/** What the edge at the top and the axis under the plot take of a graph's height. */
const TOP = 8;
const TIMES = 28;
/** The edge under a graph whose times stand under the next one. */
export const NO_TIMES = 6;
/** Opacity of one shade of the theme's smoke: two shades over each other are darker. */
export const SHADE = 0.75;
/** Opacity of the band of medians, which has one shade alone. */
export const BAND_SHADE = 1;

/** What the options depend on. */
export interface SmokeInput {
	part: DelayPart;
	smoke: Smoke;
	/** The highest value of every graph on the same scale. */
	highest: number;
	rtt: Unit;
	zone: string;
	palette: Palette;
	height: number;
	/** The times stand under another graph, below this one. */
	timesBelow: boolean;
	span: [number, number];
	/** When the answer was made (UTC ISO 8601). */
	now: string;
}

/**
 * The scale of the delay: its zero stands above the foot.
 *
 * @param input - The chart's inputs.
 * @returns The lowest and the highest value of the scale.
 */
export function smokeRange(input: SmokeInput): [number, number] {
	const top = input.highest * 1.1 || 1;
	const plot = input.height - TOP - (input.timesBelow ? NO_TIMES : TIMES);
	return [(-top * FOOT) / Math.max(plot - FOOT, 10), top];
}

/**
 * Keep a hook inside the plot area: the newest point reaches past the end of the window.
 *
 * @param paint - Draws.
 * @returns The hook.
 */
function inPlot(paint: (u: uPlot) => void): (u: uPlot) => void {
	return (u) => {
		const { left, top, width, height } = u.bbox;
		u.ctx.save();
		u.ctx.beginPath();
		u.ctx.rect(left, top, width, height);
		u.ctx.clip();
		paint(u);
		u.ctx.restore();
	};
}

/**
 * Add a line to the canvas' path.
 *
 * @param u - The chart.
 * @param corners - Times and values.
 */
function trace(u: uPlot, corners: readonly [number, number][]): void {
	corners.forEach(([at, v], k) => {
		const place = [u.valToPos(at, 'x', true), u.valToPos(v, 'y', true)] as const;
		if (k === 0) u.ctx.moveTo(...place);
		else u.ctx.lineTo(...place);
	});
}

/**
 * Draw the smoke, one path for each shade.
 *
 * @param input - The chart's inputs.
 * @returns A `drawClear` hook.
 */
function smokeHook(input: SmokeInput): (u: uPlot) => void {
	const { smoke, part, palette } = input;
	return inPlot((u) => {
		u.ctx.fillStyle = palette.smoke;
		u.ctx.globalAlpha = part.envelope ? BAND_SHADE : SHADE;
		for (const shade of smoke.shades) {
			u.ctx.beginPath();
			for (const stretch of stretches(smoke, (i) => shade[i] != null)) {
				const edge = (side: 0 | 1) => lineThrough(smoke, stretch, (i) => shade[i]?.[side] ?? 0);
				trace(u, [...edge(1), ...edge(0).toReversed()]);
				u.ctx.closePath();
			}
			u.ctx.fill();
		}
	});
}

/**
 * Draw a thin line through the medians, so that the eye finds the next stroke where they jump.
 *
 * @param input - The chart's inputs.
 * @returns A `draw` hook.
 */
function lineHook(input: SmokeInput): (u: uPlot) => void {
	const { smoke, palette } = input;
	return inPlot((u) => {
		u.ctx.beginPath();
		for (const stretch of stretches(smoke, (i) => smoke.median[i] != null))
			trace(u, lineThrough(smoke, stretch, (i) => smoke.median[i] ?? 0)); // prettier-ignore
		u.ctx.strokeStyle = palette.muted;
		u.ctx.lineWidth = devicePixelRatio;
		u.ctx.globalAlpha = 0.6;
		u.ctx.stroke();
	});
}

/**
 * Draw the median of each point and the mark of its loss, one path for each colour.
 *
 * @param input - The chart's inputs.
 * @returns A `draw` hook.
 */
function medianHook(input: SmokeInput): (u: uPlot) => void {
	const { smoke, palette } = input;
	const colours = [...palette.lossSteps.slice(0, NO_ANSWER), palette.loss];
	return inPlot((u) => {
		const { ctx, bbox } = u;
		const dpr = devicePixelRatio;
		const foot = bbox.top + bbox.height;
		// The worst comes last: where points share a pixel, a loss is never hidden.
		colours.forEach((colour, step) => {
			ctx.beginPath();
			smoke.edges.forEach(([from, to], i) => {
				if (smoke.steps[i] !== step) return;
				const x0 = Math.round(u.valToPos(from, 'x', true));
				const width = Math.max(Math.round(u.valToPos(to, 'x', true)) - x0, 1);
				const median = smoke.median[i];
				if (median != null) {
					const y = Math.round(u.valToPos(median, 'y', true) - (STROKE * dpr) / 2);
					ctx.rect(x0, y, width, Math.round(STROKE * dpr));
				}
				const tall = Math.round((TICKS[step] ?? 0) * dpr);
				if (tall === 0) return;
				const wide = Math.max(step === NO_ANSWER ? width : Math.min(width, TICK * dpr), 2 * dpr);
				ctx.rect(Math.round(x0 + (width - wide) / 2), foot - tall, Math.round(wide), tall);
			});
			ctx.fillStyle = colour;
			ctx.fill();
		});
	});
}

/**
 * Name the foot beside it, in the room of the value axis.
 *
 * @param input - The chart's inputs.
 * @returns A `draw` hook.
 */
function footHook(input: SmokeInput): (u: uPlot) => void {
	const { palette } = input;
	return (u) => {
		const { ctx, bbox } = u;
		ctx.save();
		ctx.fillStyle = palette.muted;
		ctx.font = `${Math.round(12 * devicePixelRatio)}px ${getComputedStyle(u.root).fontFamily}`;
		ctx.textAlign = 'right';
		ctx.textBaseline = 'bottom';
		ctx.fillText('loss', bbox.left - 5 * devicePixelRatio, bbox.top + bbox.height);
		ctx.restore();
	};
}

/**
 * The series: they draw nothing themselves, and give the key its values and the cursor its dot.
 *
 * @param input - The chart's inputs.
 * @returns uPlot series options.
 */
function smokeSeries(input: SmokeInput): uPlot.Series[] {
	const { part, palette, now, zone, rtt } = input;
	const silent = { paths: () => null, points: { show: false } };
	const timed = (u: uPlot, v: number | null, time: string) =>
		v != null && atNewest(u) ? time : '';
	const old = { median: oldText(part.median, now, zone), loss: oldText(part.loss, now, zone) };
	return [
		{ class: 'u-quiet' },
		{
			...silent,
			class: 'u-bare',
			label: `Median (${part.position})`,
			// The dot of the cursor: on a stroke in the same colour nobody would see it.
			stroke: palette.words,
			value: (u, v, _series, i) =>
				`${formatValue(v, rtt.display)}${spreadWords(part, i)}${timed(u, v, old.median)}`
		},
		{
			...silent,
			class: 'u-dotless',
			label: `Loss (${part.position})`,
			scale: 'loss',
			value: (u, v) => `${formatValue(v, '%')}${timed(u, v, old.loss)}`
		}
	];
}

/**
 * Build the options of one collector's graph.
 *
 * @param input - The chart's inputs.
 * @returns Options without width.
 */
export function smokeOptions(input: SmokeInput): ChartOptions {
	const { palette, zone } = input;
	// No axis for the loss stands at the right, but the plot keeps its place under the ping strips.
	const common = pageGraph(input.span, LOSS_AXIS);
	const times = timeAxis(palette, zone);
	// The foot has no value of the delay: no line and no number stands there.
	const above = (_u: uPlot, splits: number[]) => splits.map((v) => (v < 0 ? null : v));
	return {
		height: input.height,
		tzDate: zonedDate(zone),
		legend: { show: true, live: true },
		padding: common.padding,
		cursor: common.cursor,
		scales: {
			x: common.x,
			y: { range: () => smokeRange(input) },
			loss: { range: [0, 100] }
		},
		axes: [
			input.timesBelow ? { ...times, size: NO_TIMES, values: () => [] } : times,
			{
				stroke: palette.muted,
				grid: { stroke: palette.grid, width: 1, filter: above },
				filter: above,
				size: PLOT_LEFT,
				space: 24
			}
		],
		series: smokeSeries(input),
		hooks: {
			drawClear: [smokeHook(input)],
			draw: [lineHook(input), medianHook(input), footHook(input)]
		}
	};
}
