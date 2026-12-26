/**
 * uPlot options for the delay graph: for each collector a median line, its loss as bars, and its
 * range (12.6, ICMP-009, MPOS-008; ADR-035 #8; Appendix E.58 #5, #6, #14).
 *
 * The smoke (every probe's RTT) is painted by a draw hook rather than a
 * series, so it never appears as a line and the legend stays short; the
 * RTT scale is widened to include the highest probe. Loss uses its own
 * 0–100 % scale on the right. The first collector's line is solid and the second's dashed; with
 * two, their loss bars stand side by side, and the second's are hollow. Only `src/lib/charts/`
 * imports uPlot.
 *
 * @packageDocumentation
 */
import uPlot from 'uplot';
import type { Series, Unit } from '#lib/api/types.ts';
import { formatInstant } from '#lib/format/time.ts';
import type { LatencyData } from './latency.ts';
import { oldText } from './newest.ts';
import { atNewest, pageGraph } from './page-graph.ts';
import { LOSS_AXIS, PLOT_LEFT } from './plot-area.ts';
import { formatValue } from './series.ts';
import { withAlpha, type Palette } from './palette.ts';
import { POSITION_DASH, timeAxis, zonedDate, type ChartOptions } from './uplot-options.ts';

/** How the delay is drawn: the median alone, or with its range. */
export type DelayDrawing = 'line' | 'range';

/** One collector's part of the graph. */
export interface DelayPart {
	position: string;
	data: LatencyData;
	/** The answer's series, which say when their newest values were measured. */
	median: Series;
	loss: Series;
	/** The range is the band between the lowest and the highest median; false: every probe. */
	envelope: boolean;
}

/** What the options depend on. */
export interface LatencyOptionInput {
	parts: DelayPart[];
	drawing: DelayDrawing;
	rtt: Unit;
	zone: string;
	palette: Palette;
	height: number;
	span: [number, number];
	/** When the answer was made (UTC ISO 8601). */
	now: string;
}

/**
 * Tell whether a collector's part draws the band of medians.
 *
 * @param input - The chart's inputs.
 * @param part - The collector.
 * @returns True for a long window drawn with its range.
 */
const banded = (input: LatencyOptionInput, part: DelayPart) =>
	input.drawing === 'range' && part.envelope;

/**
 * The colour and the dash of a collector's line.
 *
 * @param input - The chart's inputs.
 * @param index - The collector's place in the answer.
 * @returns Its stroke and dash.
 */
function lineOf(input: LatencyOptionInput, index: number): { stroke: string; dash: number[] } {
	const { delay, muted } = input.palette;
	return {
		stroke: delay[index % delay.length] ?? muted,
		dash: index === 0 ? [] : (POSITION_DASH[index + 1] ?? [7, 4])
	};
}

/**
 * The words of a median in the legend, with its range after it: one entry for both.
 *
 * @param input - The chart's inputs.
 * @param part - The collector.
 * @returns Gives such as `1.22 ms, 1.10 to 1.36` for a value and its index.
 */
function medianWords(
	input: LatencyOptionInput,
	part: DelayPart
): (v: number | null, i: number | null) => string {
	const { low, high } = part.data;
	return (v, i) => {
		const median = formatValue(v, input.rtt.display);
		if (!banded(input, part) || i === null || low[i] == null || high[i] == null) return median;
		return `${median}, ${formatValue(low[i], '').trim()} to ${formatValue(high[i], '').trim()}`;
	};
}

/**
 * The series of one collector: median, loss, and the edges of its band when there is one.
 *
 * @param input - The chart's inputs.
 * @param part - The collector.
 * @param index - Its place in the answer.
 * @returns uPlot series options.
 */
function partSeries(input: LatencyOptionInput, part: DelayPart, index: number): uPlot.Series[] {
	const { palette, parts } = input;
	const { stroke, dash } = lineOf(input, index);
	const words = medianWords(input, part);
	const timed = (u: uPlot, v: number | null, time: string) =>
		v != null && atNewest(u) ? time : '';
	const beside = parts.length > 1;
	const edge = {
		stroke: withAlpha(stroke, 0.5),
		width: 1,
		spanGaps: false,
		points: { show: false }
	};
	const old = {
		median: oldText(part.median, input.now, input.zone),
		loss: oldText(part.loss, input.now, input.zone)
	};
	return [
		{
			label: `Median (${part.position})`,
			stroke,
			dash,
			width: 2,
			spanGaps: false,
			value: (u, v, _series, i) => `${words(v, i)}${timed(u, v, old.median)}`
		},
		{
			label: `Loss (${part.position})`,
			scale: 'loss',
			stroke: index === 0 ? withAlpha(palette.loss, 0.7) : palette.loss,
			fill: index === 0 ? withAlpha(palette.loss, 0.7) : undefined,
			width: 1,
			paths: uPlot.paths.bars?.({
				size: [beside ? 0.4 : 0.7, 10, 2],
				align: beside ? (index === 0 ? -1 : 1) : 0
			}),
			points: { show: false },
			value: (u, v) => `${formatValue(v, '%')}${timed(u, v, old.loss)}`
		},
		// The edges of the band. The median's words speak for them in the legend.
		...(banded(input, part)
			? [
					{ ...edge, label: 'Lowest median', class: 'u-quiet' },
					{ ...edge, label: 'Highest median', class: 'u-quiet' }
				]
			: [])
	];
}

/**
 * The columns of the chart, in the order of its series.
 *
 * @param input - The chart's inputs.
 * @param xs - The time axis that the collectors share.
 * @returns uPlot's data.
 */
export function delayColumns(input: LatencyOptionInput, xs: number[]): uPlot.AlignedData {
	const columns = input.parts.flatMap((part) => {
		const { median, loss, low, high } = part.data;
		return banded(input, part) ? [median, loss, low, high] : [median, loss];
	});
	return [xs, ...columns] as uPlot.AlignedData;
}

/**
 * Paint every probe's round-trip time as a dot, in its collector's colour.
 *
 * @param input - The chart's inputs.
 * @returns A `drawClear` hook.
 */
function smokeHook(input: LatencyOptionInput): (u: uPlot) => void {
	return (u) => {
		const { ctx } = u;
		const r = 1.6 * devicePixelRatio;
		ctx.save();
		input.parts.forEach((part, index) => {
			if (part.envelope) return;
			ctx.fillStyle =
				input.parts.length > 1 ? withAlpha(lineOf(input, index).stroke, 0.35) : input.palette.smoke;
			part.data.smoke.forEach((rtts, i) => {
				const x = u.valToPos(part.data.xs[i] ?? 0, 'x', true);
				for (const v of rtts) {
					ctx.beginPath();
					ctx.arc(x, u.valToPos(v, 'y', true), r, 0, 2 * Math.PI);
					ctx.fill();
				}
			});
		});
		ctx.restore();
	};
}

/**
 * The axes: time, the delay at the left, and the loss in percent at the right.
 *
 * @param input - The chart's inputs.
 * @returns uPlot axes.
 */
function delayAxes(input: LatencyOptionInput): uPlot.Axis[] {
	const { palette, zone } = input;
	return [
		timeAxis(palette, zone),
		{ stroke: palette.muted, grid: { stroke: palette.grid, width: 1 }, size: PLOT_LEFT },
		{
			scale: 'loss',
			side: 1,
			stroke: palette.muted,
			grid: { show: false },
			size: LOSS_AXIS,
			values: (_u, splits) => splits.map((v) => `${v}%`)
		}
	];
}

/**
 * The fill between the lowest and the highest median of each collector that has them.
 *
 * @param input - The chart's inputs.
 * @param series - The series of each collector.
 * @returns uPlot bands.
 */
function delayBands(input: LatencyOptionInput, series: uPlot.Series[][]): uPlot.Band[] {
	let first = 1; // after the time column
	return input.parts.flatMap((part, index): uPlot.Band[] => {
		const low = first + 2;
		first += series[index]?.length ?? 0;
		if (!banded(input, part)) return [];
		return [{ series: [low + 1, low], fill: withAlpha(lineOf(input, index).stroke, 0.18) }];
	});
}

/**
 * Build the delay graph's options.
 *
 * @param input - The chart's inputs.
 * @returns Options without width.
 */
export function latencyOptions(input: LatencyOptionInput): ChartOptions {
	const { zone, parts } = input;
	const common = pageGraph(input.span, 0);
	// The smoke is painted by a hook, not a series, so the scale must include it explicitly.
	const probes = input.drawing === 'range' ? parts.flatMap((p) => p.data.smoke.flat()) : [];
	const highest = probes.reduce((most, v) => Math.max(most, v), 0);
	const series = parts.map((part, index) => partSeries(input, part, index));
	return {
		height: input.height,
		tzDate: zonedDate(zone),
		legend: { show: true, live: true },
		padding: common.padding,
		cursor: common.cursor,
		scales: {
			x: common.x,
			y: { range: (_u, _min, max) => [0, Math.max(max ?? 0, highest) * 1.1 || 1] },
			loss: { range: [0, 100] }
		},
		axes: delayAxes(input),
		series: [
			{
				class: 'u-quiet',
				value: (_u, v) => (v == null ? '—' : formatInstant(new Date(v * 1000), zone))
			},
			...series.flat()
		],
		bands: delayBands(input, series),
		hooks: { drawClear: input.drawing === 'range' ? [smokeHook(input)] : [] }
	};
}
