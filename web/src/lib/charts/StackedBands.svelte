<!--
@component
One graph of stacked bands: circuits on each other (Appendix E.63 #23, E.78, E.80 #1; UI-010).

The key beside the heading names the circuits from the bottom up, each with its own traffic at the
page's mark, and then the sum. The line on top of the stack is the sum. Where a circuit was not measured, its band and
its line stop, and those above it move down. That stretch is hatched, with the circuit's name where it has the
room, and the sum is "at least". So is the number of a circuit that was measured for a part of the step only.
Grey is a time at which none was measured.

Example: `<StackedBands stack={stackOf(circuits, 'in')} name="Inbound" subject="Internet" top={highest} … />`
-->
<script lang="ts">
	import uPlot from 'uplot';
	import type { Unit } from '#lib/api/types.ts';
	import { formatInstant } from '#lib/format/time.ts';
	import { newestSum, stackTime, type Stack } from './bands.ts';
	import { legendLines } from './legend-lines.ts';
	import { atNewest, pageGraph } from './page-graph.ts';
	import { PLOT_LEFT } from './plot-area.ts';
	import { plotRoom } from './plot-room.ts';
	import { formatValue, shadedBands } from './series.ts';
	import { hatchHook, hatchWords, hatchedOf, sumText } from './sum-words.ts';
	import UPlotCanvas from './UPlotCanvas.svelte';
	import { BAND_COLOURS, readPalette, themeColor, withAlpha } from './palette.ts';
	import { bandHook, timeAxis, zonedDate, type ChartOptions } from './uplot-options.ts';

	interface Props {
		stack: Stack;
		/** Names the graph, such as `Inbound`. */
		name: string;
		/** Names the circuits together on the page's slider, which may have several such graphs. */
		subject: string;
		/** The highest rate of the scale, which several graphs may share. */
		top: number;
		unit: Unit;
		/** When the answer was made (UTC ISO 8601). */
		now: string;
		/** The window, in Unix seconds. */
		span: [number, number];
		zone: string;
		height?: number;
	}

	const { stack, name, subject, top, unit, now, span, zone, height = 170 }: Props = $props();
	const room = plotRoom();
	/** Least height of the drawing, in CSS pixels. */
	const LEAST = 80;
	/** What the key takes beyond one line: now, and when it was first drawn for these circuits at this width. */
	let extra = $state(0);
	let atFirst = $state(0);
	let host: HTMLDivElement;
	let drawnFor = '';
	/** The lines that come and go in the key are those of the drawing, so nothing under it moves (E.72). */
	const drawn = $derived(Math.max(LEAST, height + atFirst - extra));
	/** Opacity of the first four bands, of the next four, and of the last four: a sum has up to twelve. */
	const FILLS = [0.7, 0.4, 0.15];
	const scaled = (column: (number | null)[]) =>
		column.map((v) => (v === null ? null : v / unit.divisor));
	const own = $derived(stack.own.map(scaled));
	const tops = $derived(stack.tops.map(scaled));
	const sum = $derived(tops.at(-1) ?? []);
	const data = $derived([stack.xs, ...tops, sum] as uPlot.AlignedData);

	/**
	 * Hear how high the key is. Another width or other circuits make another key, and not a longer one: the
	 * drawing then has its full height again, as on a new page.
	 *
	 * @param px - What it takes beyond one line.
	 */
	function onKey(px: number): void {
		const place = [host.clientWidth, ...stack.circuits.map((c) => c.id)].join();
		if (place !== drawnFor) [drawnFor, atFirst] = [place, px];
		extra = px;
	}

	/** The time of the newest values, once they are old. */
	const old = $derived(stackTime(stack, now, zone));
	const newest = $derived.by(() => {
		const last = newestSum(stack);
		return last < 0 ? 'not measured' : `${readout(last)}${old && ` at ${old}`}`;
	});
	const total = $derived(stack.total ? [stack.total] : []);
	const hatched = $derived(
		hatchedOf(total, (ids) => {
			const missing = stack.circuits.filter((c) => ids.includes(c.id));
			if (missing.length === stack.circuits.length) return 'at least (in part)';
			return `at least, without ${missing.map((c) => c.name).join(', ')}`;
		})
	);

	/**
	 * Say the sum at one time, and whether it lacks a circuit.
	 *
	 * @param i - Index on the time axis.
	 * @returns Such as `at least 80.0 Mbit/s (3 of 4)`.
	 */
	function together(i: number): string {
		const said = formatValue(sum[i], unit.display);
		return sumText(stack.total?.sum ?? null, stack.xs[i] ?? 0, said);
	}

	/**
	 * Say what one circuit carries at one time. One that was measured for a part of the step counts for that
	 * part, so its band is lower than its traffic.
	 *
	 * @param k - Its place in the stack.
	 * @param i - Index on the time axis.
	 * @returns Such as `155 Mbit/s`, `at least 31.0 Mbit/s`, or `—` where it was not measured.
	 */
	function alone(k: number, i: number): string {
		const value = own[k]?.[i];
		const said = formatValue(value, unit.display);
		const x = stack.xs[i] ?? 0;
		const lack = stack.total?.sum.lacks.find((l) => x >= l.start && x < l.end);
		const some = value != null && lack?.ids.includes(stack.circuits[k]?.id ?? '');
		return some ? `at least ${said}` : said;
	}

	const linear = uPlot.paths.linear?.();
	/**
	 * Draw the band of a circuit, and its upper edge only where the circuit was measured. Where it was not,
	 * the band has no height, and its edge would lie on that of the circuit below.
	 *
	 * @param k - Its place in the stack.
	 * @returns uPlot's builder of the paths.
	 */
	function edge(k: number): uPlot.Series.PathBuilder {
		return (u, series, from, to) => {
			const paths = linear?.(u, series, from, to) ?? null;
			if (!paths) return null;
			const stroke = new Path2D();
			let drawn = false;
			for (let i = from; i <= to; i += 1) {
				const [x, y] = [stack.xs[i], tops[k]?.[i]];
				const measured = own[k]?.[i] != null && x !== undefined && y != null;
				if (measured) {
					const [px, py] = [u.valToPos(x, 'x', true), u.valToPos(y, 'y', true)];
					if (drawn) stroke.lineTo(px, py);
					else stroke.moveTo(px, py);
				}
				drawn = measured;
			}
			return { ...paths, stroke };
		};
	}

	/**
	 * The fill of a band: one of four colours, lighter for each four more (E.80 #1).
	 *
	 * @param k - Its place in the stack.
	 * @param colour - Its colour.
	 * @returns The colour of the band.
	 */
	const fillOf = (k: number, colour: string) =>
		withAlpha(colour, FILLS[Math.floor(k / BAND_COLOURS.length)] ?? 0.15);

	/**
	 * The series of one circuit: its upper edge, with its own traffic in the key.
	 *
	 * @param label - Its name.
	 * @param k - Its place in the stack.
	 * @param colour - Its colour.
	 * @returns The series.
	 */
	function band(label: string, k: number, colour: string): uPlot.Series {
		return {
			label,
			stroke: colour,
			width: 1,
			fill: k === 0 ? fillOf(k, colour) : undefined,
			spanGaps: false,
			paths: edge(k),
			points: { show: false },
			value: (_u, _v, _s, i) => (i === null ? '—' : alone(k, i))
		};
	}

	/**
	 * The size of the dot on a line at the page's mark: none on a circuit that was not measured there.
	 *
	 * @param u - The chart.
	 * @param series - The series: a circuit, or the sum behind them.
	 * @returns CSS pixels.
	 */
	function dotOf(u: uPlot, series: number): number {
		const i = u.cursor.idxs?.[series];
		return i != null && own[series - 1]?.[i] === null ? 0 : 7;
	}

	const options = $derived.by((): ChartOptions => {
		const palette = readPalette();
		const common = pageGraph(span, room());
		const four = BAND_COLOURS.map(themeColor);
		const colourOf = (k: number) => four[k % four.length] ?? palette.muted;
		return {
			height: drawn,
			tzDate: zonedDate(zone),
			legend: {
				show: true,
				live: true,
				// Each circuit's mark has its colour, though only the lowest fills down to 0. The sum is
				// a line, with the colour of that line.
				markers: {
					fill: (_u, i) => {
						if (i > stack.circuits.length) return palette.words;
						return i > four.length ? fillOf(i - 1, colourOf(i - 1)) : colourOf(i - 1);
					}
				}
			},
			padding: common.padding,
			cursor: { ...common.cursor, points: { ...common.cursor?.points, size: dotOf } },
			scales: { x: common.x, y: { range: () => [0, (top / unit.divisor) * 1.05 || 1] } },
			axes: [
				timeAxis(palette, zone),
				{ stroke: palette.muted, grid: { stroke: palette.grid, width: 1 }, size: PLOT_LEFT }
			],
			series: [
				{ label: 'At', class: 'u-spare', value: (u) => (atNewest(u) ? old : '') },
				...stack.circuits.map((c, k) => band(c.name, k, colourOf(k))),
				{
					label: 'Together',
					stroke: palette.words,
					width: 1.5,
					spanGaps: false,
					points: { show: false },
					value: (_u, _v, _s, i) => (i === null ? '—' : together(i))
				}
			],
			hooks: {
				drawClear: [bandHook(shadedBands(total), palette), hatchHook(hatched, palette)],
				draw: [hatchWords(hatched, palette)]
			},
			bands: stack.circuits.slice(1).map((_, k) => ({
				series: [k + 2, k + 1] as [number, number],
				fill: fillOf(k + 1, colourOf(k + 1))
			}))
		};
	});

	/**
	 * Say what each circuit carries at one time, and all of them.
	 *
	 * @param i - Index on the time axis.
	 * @returns Such as `east line 120 Mbit/s, west line —, together at least 120 Mbit/s (1 of 2)`.
	 */
	function readout(i: number): string {
		const said = stack.circuits.map((c, k) => `${c.name} ${alone(k, i)}`);
		return [...said, `together ${together(i)}`].join(', ');
	}

	/**
	 * Word the time of one point.
	 *
	 * @param i - Index on the time axis.
	 * @returns Such as `2026-12-24 14:30:00`.
	 */
	function time(i: number): string {
		const x = stack.xs[i];
		return x === undefined ? '—' : formatInstant(new Date(x * 1000), zone);
	}
</script>

<section class="graph" data-graph="bands">
	<h3>{name}, {unit.display}</h3>
	<div bind:this={host} {@attach legendLines(onKey)}>
		<UPlotCanvas
			{options}
			{data}
			label="{name}: {stack.circuits.map((c) => c.name).join(', ')}, one on the other"
			name={[subject, name].filter(Boolean).join(', ')}
			heading="{name}, {unit.display}"
			{readout}
			{newest}
			{time}
		/>
	</div>
</section>

<style>
	.graph {
		min-width: 0;
	}
	h3 {
		width: max-content;
		height: 1.5rem;
		margin: 0;
		font-size: 0.95rem;
		line-height: 1.5rem;
	}
</style>
