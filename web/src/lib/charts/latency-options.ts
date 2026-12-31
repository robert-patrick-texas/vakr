/**
 * uPlot options for the drawing "Line" of the delay graph: for each collector a median line, and its
 * loss as bars (12.6, ICMP-009, MPOS-008; ADR-035 #8; Appendix E.58 #5, #6, #14).
 *
 * Loss uses its own 0–100 % scale on the right. The first collector's line is solid and the
 * second's dashed; with two, their loss bars stand side by side, and the second's are hollow.
 * The drawing "Smoke" has its own options (`smoke-options.ts`). Only `src/lib/charts/`
 * imports uPlot.
 *
 * @packageDocumentation
 */
import uPlot from 'uplot';
import type { Unit } from '#lib/api/types.ts';
import { formatInstant } from '#lib/format/time.ts';
import type { DelayPart } from './latency.ts';
import { oldText } from './newest.ts';
import { atNewest, OWN_LINE, pageGraph } from './page-graph.ts';
import { LOSS_AXIS, PLOT_LEFT } from './plot-area.ts';
import { formatValue } from './series.ts';
import { withAlpha, type Palette } from './palette.ts';
import { POSITION_DASH, timeAxis, zonedDate, type ChartOptions } from './uplot-options.ts';

/** What the options depend on. */
export interface LatencyOptionInput {
	parts: DelayPart[];
	rtt: Unit;
	zone: string;
	palette: Palette;
	height: number;
	span: [number, number];
	/** When the answer was made (UTC ISO 8601). */
	now: string;
}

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
 * The series of one collector: median and loss.
 *
 * @param input - The chart's inputs.
 * @param part - The collector.
 * @param index - Its place in the answer.
 * @returns uPlot series options.
 */
function partSeries(input: LatencyOptionInput, part: DelayPart, index: number): uPlot.Series[] {
	const { palette, parts, rtt } = input;
	const { stroke, dash } = lineOf(input, index);
	const timed = (u: uPlot, v: number | null, time: string) =>
		v != null && atNewest(u) ? time : '';
	const beside = parts.length > 1;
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
			...OWN_LINE,
			value: (u, v) => `${formatValue(v, rtt.display)}${timed(u, v, old.median)}`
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
		}
	];
}

/**
 * The columns of the chart, in the order of its series.
 *
 * @param parts - The collectors.
 * @param xs - The time axis that they share.
 * @returns uPlot's data.
 */
export function delayColumns(parts: readonly DelayPart[], xs: number[]): uPlot.AlignedData {
	return [xs, ...parts.flatMap(({ data }) => [data.median, data.loss])] as uPlot.AlignedData;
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
 * Build the delay graph's options.
 *
 * @param input - The chart's inputs.
 * @returns Options without width.
 */
export function latencyOptions(input: LatencyOptionInput): ChartOptions {
	const { zone, parts } = input;
	const common = pageGraph(input.span, 0);
	return {
		height: input.height,
		tzDate: zonedDate(zone),
		legend: { show: true, live: true },
		padding: common.padding,
		cursor: common.cursor,
		scales: {
			x: common.x,
			y: { range: (_u, _min, max) => [0, (max ?? 0) * 1.1 || 1] },
			loss: { range: [0, 100] }
		},
		axes: delayAxes(input),
		series: [
			{
				class: 'u-quiet',
				value: (_u, v) => (v == null ? '—' : formatInstant(new Date(v * 1000), zone))
			},
			...parts.flatMap((part, index) => partSeries(input, part, index))
		]
	};
}
