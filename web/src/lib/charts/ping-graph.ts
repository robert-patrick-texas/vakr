/**
 * The data and the uPlot options of the ping graph: delay with its spread, jitter, and loss on a
 * foot of its own, in three colours (Appendix E.63 #21; ICMP-009, MPOS-008).
 *
 * The delay and the jitter share the scale in milliseconds. The loss has its own scale, whose 0 to
 * 100 percent take only the foot at the bottom of the plot, so a loss never hides the delay. The three
 * differ by shape as well: a solid line in a band, a dotted line, and bars. Only `src/lib/charts/`
 * imports uPlot (ADR-035 #10).
 *
 * @packageDocumentation
 */
import uPlot from 'uplot';
import type { PositionLatency, Series, Unit } from '#lib/api/types.ts';
import { latencyData } from './latency.ts';
import { newestText, oldText, sharedTime } from './newest.ts';
import { atNewest, pageGraph } from './page-graph.ts';
import { PLOT_LEFT } from './plot-area.ts';
import { epoch, formatValue, shadedBands } from './series.ts';
import { withAlpha, type Palette } from './palette.ts';
import { bandHook, timeAxis, zonedDate, type ChartOptions } from './uplot-options.ts';

type Column = (number | null | undefined)[];

/** One collector's pings on one time axis, in the unit that the graph shows. */
export interface PingData {
	xs: number[];
	delay: Column;
	low: Column;
	high: Column;
	jitter: Column;
	loss: Column;
}

const PERCENT: Unit = { base: '%', display: '%', divisor: 1 };
/** Height of the foot that has the loss, and the space over it, in CSS pixels. */
const FOOT = 22;
const SPACE = 8;
/**
 * Width of a graph, in CSS pixels, from which the numbers beside its name have the spread. In a
 * narrower one they would take a second line; the band and the slider's words have it there.
 */
const ROOM_FOR_SPREAD = 700;
/** What the time axis and the edge at the top take of a graph's height. */
const AROUND = 36;

/**
 * Lay out one collector's pings. With single probes the spread goes from the fastest to the slowest.
 *
 * @param position - The collector's entry.
 * @param rtt - The unit of the delay and the jitter.
 * @returns The columns, times ascending; a poll without a value stays without one.
 */
export function pingData(position: PositionLatency, rtt: Unit): PingData {
	const base = latencyData(position, rtt);
	const { xs, median: delay, loss, smoke } = base;
	const single = position.smoke_mode === 'probes' && position.probes.length > 0;
	const edge = (pick: (...rtts: number[]) => number) =>
		smoke.map((rtts) => (rtts.length > 0 ? pick(...rtts) : null));
	const jitter: Column = new Array<number | null | undefined>(xs.length);
	const at = new Map(xs.map((x, i) => [x, i]));
	for (const p of position.jitter.points) {
		const i = at.get(epoch(p.t));
		if (i !== undefined) jitter[i] = p.value === null ? null : p.value / rtt.divisor;
	}
	return {
		xs,
		delay,
		low: single ? edge(Math.min) : base.low,
		high: single ? edge(Math.max) : base.high,
		jitter,
		loss
	};
}

/** What the options depend on. */
export interface PingInput {
	position: PositionLatency;
	data: PingData;
	rtt: Unit;
	zone: string;
	palette: Palette;
	height: number;
	/** When the answer was made (UTC ISO 8601). */
	now: string;
	span: [number, number];
	/** Room at the right of the plot. */
	right: number;
}

/**
 * Word the delay with its spread.
 *
 * @param data - The columns.
 * @param i - Index on the time axis.
 * @param unit - Such as `ms`.
 * @returns Such as `49.4 ms, 40.1 to 58.0`; `—` without a value.
 */
export function delayWords(data: PingData, i: number, unit: string): string {
	const [delay, low, high] = [data.delay[i], data.low[i], data.high[i]];
	const text = formatValue(delay, unit).trim();
	if (delay == null || low == null || high == null || low === high) return text;
	return `${text}, ${formatValue(low, '').trim()} to ${formatValue(high, '').trim()}`;
}

/**
 * Say the newest measured values, with the time of those that are old (E.58 #19).
 *
 * @param input - The answer, its unit, when it was made and the display zone.
 * @returns Such as `delay 1.22 ms, jitter 0.200 ms, loss 0 %`, or `delay 1.22 ms at 17:14, …`.
 */
export function newestWords(input: Pick<PingInput, 'position' | 'rtt' | 'now' | 'zone'>): string {
	const { position, rtt, now, zone } = input;
	const loss = newestText(position.loss, PERCENT, now, zone);
	if (loss === null) return 'not measured';
	const delay = newestText(position.median, rtt, now, zone);
	const jitter = newestText(position.jitter, rtt, now, zone);
	return [
		`delay ${delay ?? 'not known'}`,
		...(jitter ? [`jitter ${jitter}`] : []),
		`loss ${loss}`
	].join(', ');
}

/**
 * The scale of the delay: its zero stands above the foot.
 *
 * @param highest - The highest value drawn.
 * @param height - The graph's height, in CSS pixels.
 * @returns The lowest and the highest value of the scale.
 */
export function delayRange(highest: number, height: number): [number, number] {
	const top = highest * 1.1 || 1;
	const plot = Math.max(height - AROUND, FOOT + SPACE + 10);
	return [(-top * (FOOT + SPACE)) / (plot - FOOT - SPACE), top];
}

/**
 * The scale of the loss: 100 percent is as high as the foot.
 *
 * @param height - The graph's height, in CSS pixels.
 * @returns The lowest and the highest value of the scale.
 */
export function lossRange(height: number): [number, number] {
	return [0, (100 * Math.max(height - AROUND, FOOT)) / FOOT];
}

/**
 * Draw the line that parts the foot from the delay, and name the foot.
 *
 * @param palette - Colours.
 * @returns A `draw` hook.
 */
function footHook(palette: Palette): (u: uPlot) => void {
	return (u) => {
		const { ctx, bbox } = u;
		const y = Math.round(u.valToPos(0, 'y', true));
		ctx.save();
		ctx.strokeStyle = palette.muted;
		ctx.lineWidth = devicePixelRatio;
		ctx.beginPath();
		ctx.moveTo(bbox.left, y);
		ctx.lineTo(bbox.left + bbox.width, y);
		ctx.stroke();
		ctx.fillStyle = palette.muted;
		ctx.font = `${Math.round(12 * devicePixelRatio)}px ${getComputedStyle(u.root).fontFamily}`;
		ctx.textAlign = 'right';
		ctx.textBaseline = 'bottom';
		ctx.fillText('loss', bbox.left - 5 * devicePixelRatio, bbox.top + bbox.height);
		ctx.restore();
	};
}

/**
 * The times that the newest values need: one for values of one old poll, else one for each old value.
 *
 * @param input - The chart's inputs.
 * @returns The time that all share, what stands after a value, and the unit, which gives its room to that time.
 */
function timesOf(input: PingInput) {
	const { position, now, zone } = input;
	const once = sharedTime([position.median, position.jitter, position.loss], now, zone);
	const timed = (u: uPlot, v: number | null, series: Series) =>
		v == null || once || !atNewest(u) ? '' : oldText(series, now, zone);
	const unit = (u: uPlot) => (once && atNewest(u) ? '' : input.rtt.display);
	return { once, timed, unit };
}

/**
 * The series: time, delay, the two edges of its spread, jitter, and loss.
 *
 * @param input - The chart's inputs.
 * @returns uPlot series options, in the order of `pingColumns`.
 */
function pingSeries(input: PingInput): uPlot.Series[] {
	const { data, palette, position } = input;
	const { median, jitter: shaken, loss } = position;
	const { once, timed, unit } = timesOf(input);
	const delay = palette.delay[0] ?? palette.muted;
	const jitter = palette.delay[1] ?? palette.muted;
	const edge: uPlot.Series = {
		class: 'u-quiet',
		stroke: withAlpha(delay, 0.35),
		width: 1,
		spanGaps: false,
		points: { show: false }
	};
	return [
		{ label: 'At', class: 'u-spare', value: (u) => (atNewest(u) ? once : '') },
		{
			label: 'Delay',
			stroke: delay,
			width: 2,
			spanGaps: false,
			value: (u, v, _s, i) =>
				(i === null || u.width < ROOM_FOR_SPREAD
					? formatValue(v, unit(u)).trim()
					: delayWords(data, i, unit(u))) + timed(u, v, median)
		},
		{ ...edge, label: 'Lowest' },
		{ ...edge, label: 'Highest' },
		{
			label: 'Jitter',
			stroke: jitter,
			dash: [2, 3],
			width: 2,
			spanGaps: false,
			value: (u, v) => formatValue(v, unit(u)).trim() + timed(u, v, shaken)
		},
		{
			label: 'Loss',
			scale: 'loss',
			stroke: palette.loss,
			fill: palette.loss,
			// No outline: a bar of 0% must leave no line.
			width: 0,
			paths: uPlot.paths.bars?.({ size: [0.9, 10, 2] }),
			points: { show: false },
			value: (u, v) => formatValue(v, '%') + timed(u, v, loss)
		}
	];
}

/**
 * Give the chart its columns, in the order of its series.
 *
 * @param data - The pings.
 * @returns uPlot's data.
 */
export function pingColumns(data: PingData): uPlot.AlignedData {
	const { xs, delay, low, high, jitter, loss } = data;
	return [xs, delay, low, high, jitter, loss] as uPlot.AlignedData;
}

/**
 * Build the ping graph's options.
 *
 * @param input - The chart's inputs.
 * @returns Options without width.
 */
export function pingOptions(input: PingInput): ChartOptions {
	const { palette, zone, height } = input;
	const common = pageGraph(input.span, input.right);
	const delay = palette.delay[0] ?? palette.muted;
	// The foot has no value of the delay: no line and no number stands there.
	const above = (_u: uPlot, splits: number[]) => splits.map((v) => (v < 0 ? null : v));
	return {
		height,
		tzDate: zonedDate(zone),
		legend: { show: true, live: true },
		padding: common.padding,
		cursor: common.cursor,
		scales: {
			x: common.x,
			y: { range: (_u, _min, max) => delayRange(max ?? 0, height) },
			loss: { range: () => lossRange(height) }
		},
		axes: [
			timeAxis(palette, zone),
			{
				stroke: palette.muted,
				grid: { stroke: palette.grid, width: 1, filter: above },
				filter: above,
				size: PLOT_LEFT,
				space: 24
			}
		],
		series: pingSeries(input),
		bands: [{ series: [3, 2], fill: withAlpha(delay, 0.22) }],
		hooks: {
			drawClear: [bandHook(shadedBands([input.position.loss]), palette)],
			draw: [footHook(palette)]
		}
	};
}
