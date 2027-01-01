/**
 * The delay of a group of devices in one graph, a line for each (Appendix E.79; ICMP-009, MPOS-008,
 * UI-010).
 *
 * The lines come from one collector. Nothing is a mean of devices or of collectors. A line has the
 * colour and the dash of its device's place in the group: the four colours of stacked bands, first solid
 * and then dashed. Where a device gave no answer, or was not measured, its line stops, and the words say
 * which of the two it was. Only `src/lib/charts/` imports uPlot (ADR-035 #10).
 *
 * @example
 * ```ts
 * const group = groupDelay([{ id, name, whole, position }], view.rtt_unit, view.window);
 * groupOptions({ group, ... });
 * ```
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';
import type { PositionLatency, Series, Unit, WindowView } from '#lib/api/types.ts';
import { pointedLine } from './key-point.ts';
import { sampleHook } from './key-samples.ts';
import { delayTimes, hasReading, latencyData } from './latency.ts';
import { numberHook } from './line-numbers.ts';
import { newestText } from './newest.ts';
import { atNewest, nearestSample, OWN_LINE, pageGraph } from './page-graph.ts';
import { BAND_COLOURS, themeColor, type Palette } from './palette.ts';
import { clock, PING_WORDS, pingStretches, type Stretch } from './ping.ts';
import { PLOT_LEFT } from './plot-area.ts';
import { formatValue } from './series.ts';
import { timeAxis, zonedDate, type ChartOptions } from './uplot-options.ts';

type Column = (number | null | undefined)[];

/** One device of a group, with what one collector measured. */
export interface Member {
	id: string;
	/** As the key writes it, which has little room. */
	name: string;
	/** Its whole name. */
	whole: string;
	/** Undefined for a device that this collector has nothing of. */
	position: PositionLatency | undefined;
}

/** The line of one device. */
export interface GroupLine extends Omit<Member, 'position'> {
	/** Its place in the group, from 0, which gives its colour and its dash. */
	place: number;
	/** In the unit of the graph; null where nothing answered or nothing was measured. */
	delay: Column;
	/** In percent; null where nothing was measured. */
	loss: Column;
	median: Series;
	lost: Series;
	stretches: Stretch[];
}

/** The lines of a group on one time axis. */
export interface GroupDelay {
	xs: number[];
	/** The devices with a reading, in the order of the group. */
	lines: GroupLine[];
	/** The highest delay; 0 without any. */
	highest: number;
}

/** Width of a line, in CSS pixels. */
const WIDTH = 2;
/** The dash of the second four lines. */
const DASH = [7, 4];

/**
 * End a line where its device was not measured, also at the times that only other devices have.
 *
 * Without this a device whose readings stop would keep its last value under the cursor.
 *
 * @param line - The line's columns and its stretches.
 * @param xs - The time axis.
 */
function closeGaps(line: Pick<GroupLine, 'delay' | 'loss' | 'stretches'>, xs: number[]): void {
	const { delay, loss, stretches } = line;
	const gaps = stretches.filter((s) => s.state === 'unmeasured');
	xs.forEach((x, i) => {
		const unread = gaps.some((s) => x >= s.start && x < s.end);
		if (loss[i] === undefined && unread) loss[i] = null;
		// A poll that nobody answered has a loss and no delay.
		if (delay[i] === undefined && loss[i] !== undefined) delay[i] = null;
	});
}

/**
 * Lay out what one collector measured of a group.
 *
 * @param members - The devices, in the order of the group.
 * @param rtt - The unit of the delay.
 * @param window - The window.
 * @returns The lines; a device without any reading in the window has none, and keeps its place.
 */
export function groupDelay(members: readonly Member[], rtt: Unit, window: WindowView): GroupDelay {
	const measured = members.flatMap(({ position, ...device }, place) =>
		position && hasReading(position) ? [{ device, position, place }] : []
	);
	const xs = delayTimes(measured.map((m) => m.position));
	const lines = measured.map(({ device, position, place }): GroupLine => {
		const { median: delay, loss } = latencyData(position, rtt, xs);
		const { median, loss: lost } = position;
		const line = { ...device, place, delay, loss, median, lost, stretches: pingStretches(lost, window) }; // prettier-ignore
		closeGaps(line, xs);
		return line;
	});
	const highest = lines.reduce((top, { delay }) => delay.reduce<number>((t, v) => Math.max(t, v ?? 0), top), 0); // prettier-ignore
	return { xs, lines, highest };
}

/**
 * The colour and the dash of a line.
 *
 * @param place - The place of its device in the group, from 0.
 * @param palette - Colours.
 * @returns Four colours with a solid line, then the same four with a dashed one.
 */
export function lineStyle(place: number, palette: Palette): { stroke: string; dash: number[] } {
	const name = BAND_COLOURS[place % BAND_COLOURS.length];
	return {
		stroke: name === undefined ? palette.muted : themeColor(name),
		dash: place < BAND_COLOURS.length ? [] : DASH
	};
}

/**
 * Say what one device gave at one time.
 *
 * @param line - Its line.
 * @param i - Index on the time axis.
 * @param unit - Such as `ms`.
 * @returns Such as `1.22 ms`, `1.22 ms, loss 20.0 %`, `no answer`, or `not measured`.
 */
export function delayAt(line: GroupLine, i: number, unit: string): string {
	const [delay, loss] = [line.delay[i], line.loss[i]];
	if (delay == null) return (loss ?? 0) >= 100 ? 'no answer' : 'not measured';
	const text = formatValue(delay, unit).trim();
	return loss ? `${text}, loss ${formatValue(loss, '%')}` : text;
}

/**
 * Find a device's own sample nearest to a point of the time axis that the group shares.
 *
 * Between two polls of a device that is polled less often stand many of the others. It may be any number of
 * them away, because `closeGaps` has marked the times at which a device was not measured.
 *
 * @param u - The chart, or its data.
 * @param series - The device's index in the chart.
 * @param at - Index on the time axis.
 * @returns The index of its sample.
 */
export function ownSample(u: Pick<uPlot, 'data'>, series: number, at: number): number {
	return nearestSample(u, series, at, u.data[0].length);
}

/** What the words of a group need to know. */
export interface GroupWords {
	rtt: Unit;
	/** When the answer was made (UTC ISO 8601). */
	now: string;
	zone: string;
	/** The window ends now, so a stretch that reaches its end still lasts. */
	live: boolean;
}

/**
 * Say what a device gave last: that it gives no answer, else its newest delay, with the time of an old one.
 * Without any delay in the window its last state speaks: one that is not measured is not one that gives no
 * answer (invariant 2).
 *
 * @param line - Its line.
 * @param words - The unit, the time of the answer and the zone.
 * @returns Such as `1.22 ms`, `1.22 ms at 17:14`, `no answer since 13:50`, `no answer since 12-23` from another
 * day on, or `not measured since 14:05`.
 */
export function newestDelay(line: GroupLine, words: GroupWords): string {
	const { rtt, now, zone, live } = words;
	const last = line.stretches.at(-1);
	const newest = last?.state === 'none' ? null : newestText(line.median, rtt, now, zone);
	if (newest !== null || !last) return newest ?? PING_WORDS.unmeasured;
	const end = Date.parse(now) / 1000;
	const from = clock(last.start, zone, end);
	// The time, or the day alone: so these words keep the room of a column, and two groups side by side one
	// height (E.79 #6). The words over the strips have both.
	const when = live ? `since ${from.slice(0, 5)}` : `${from} to ${clock(last.end, zone, end)}`;
	return `${PING_WORDS[last.state]} ${when}`;
}

/** What the options depend on. */
export interface GroupInput extends GroupWords {
	group: GroupDelay;
	palette: Palette;
	height: number;
	span: [number, number];
	/** Room at the right of the plot. */
	right: number;
	/** The top of a scale that several graphs share; null for a scale of its own. */
	top: number | null;
}

/**
 * The series of the group, with the words of the key.
 *
 * @param input - The chart's inputs.
 * @returns uPlot series options: the time, then a line for each device.
 */
function groupSeries(input: GroupInput): uPlot.Series[] {
	const { group, palette, rtt } = input;
	return [
		// The page's slider has the time. An entry that comes and goes would move the names after it.
		{ class: 'u-quiet' },
		...group.lines.map((line): uPlot.Series => ({
			label: line.name,
			...lineStyle(line.place, palette),
			width: WIDTH,
			...OWN_LINE,
			value: (u, _v, _s, i) =>
				atNewest(u) || i === null ? newestDelay(line, input) : delayAt(line, i, rtt.display)
		}))
	];
}

/**
 * Put the whole name of each device on its entry in the key, which may write it cut. The number before it is a
 * part of it: a person who speaks to the page says what they see (WCAG 2.5.3).
 *
 * @param lines - The lines, in the order of the key.
 * @returns An `init` hook.
 */
function titleHook(lines: readonly GroupLine[]): (u: uPlot) => void {
	return (u) => {
		const rows = u.root.querySelectorAll<HTMLElement>('.u-legend .u-series');
		lines.forEach((line, k) => {
			const row = rows[k + 1];
			if (row) row.title = lines.length > 1 ? `${line.place + 1} ${line.whole}` : line.whole;
		});
	};
}

/**
 * Build the options of the graph.
 *
 * @param input - The chart's inputs.
 * @returns Options without width.
 */
export function groupOptions(input: GroupInput): ChartOptions {
	const { group, palette, zone, height, top } = input;
	const common = pageGraph(input.span, input.right);
	const numbers = group.lines.map((line, k) => ({ series: k + 1, number: line.place + 1 }));
	const samples = group.lines.map(({ place }, k) => ({
		...(numbers.length > 1 ? numbers[k] : {}),
		series: k + 1,
		...lineStyle(place, palette),
		peak: null
	}));
	return {
		height,
		tzDate: zonedDate(zone),
		legend: { show: true, live: true, markers: { width: 0, fill: () => 'none' } },
		padding: common.padding,
		cursor: { ...common.cursor, dataIdx: ownSample },
		scales: { x: common.x, y: { range: (_u, _min, max) => [0, (top ?? max ?? 0) * 1.1 || 1] } },
		axes: [
			timeAxis(palette, zone),
			{ stroke: palette.muted, grid: { stroke: palette.grid, width: 1 }, size: PLOT_LEFT }
		],
		series: groupSeries(input),
		hooks: {
			init: [sampleHook(samples), titleHook(group.lines), pointedLine],
			draw: [numberHook(numbers, palette)]
		}
	};
}
