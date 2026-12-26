<!--
@component
One graph of stacked bands: one to four circuits on each other (Appendix E.63 #23; UI-010).

The key beside the heading names the circuits from the bottom up, each with its own traffic at the
page's mark, and then the sum. The line on top of the stack is the sum. A gap is a time at which one of them was
not measured, and the grey says which one where it has the room.

Example: `<StackedBands stack={stackOf(circuits, 'in')} name="Inbound" top={highest} … />`
-->
<script lang="ts">
	import type uPlot from 'uplot';
	import { formatInstant } from '#lib/format/time.ts';
	import { newestSum, stackTime, type RateUnit, type Stack } from './bands.ts';
	import { atNewest, pageGraph } from './page-graph.ts';
	import { PLOT_LEFT } from './plot-area.ts';
	import { plotRoom } from './plot-room.ts';
	import { formatValue } from './series.ts';
	import UPlotCanvas from './UPlotCanvas.svelte';
	import { readPalette, themeColor, withAlpha } from './palette.ts';
	import { bandHook, timeAxis, zonedDate, type ChartOptions } from './uplot-options.ts';

	interface Props {
		stack: Stack;
		/** Names the graph, such as `Inbound`. */
		name: string;
		/** The highest rate of the scale, which several graphs may share. */
		top: number;
		unit: RateUnit;
		/** When the answer was made (UTC ISO 8601). */
		now: string;
		/** The window, in Unix seconds. */
		span: [number, number];
		zone: string;
		height?: number;
	}

	const { stack, name, top, unit, now, span, zone, height = 170 }: Props = $props();
	const room = plotRoom();
	/** One colour for each place in the stack (E.63 #23). */
	const COLOURS = ['--series-3', '--series-4', '--series-6', '--series-5'];
	const scaled = (column: (number | null)[]) =>
		column.map((v) => (v === null ? null : v / unit.divisor));
	const own = $derived(stack.own.map(scaled));
	const tops = $derived(stack.tops.map(scaled));
	const sum = $derived(tops.at(-1) ?? []);
	const data = $derived([stack.xs, ...tops, sum] as uPlot.AlignedData);

	/** The time of the newest values, once they are old. */
	const old = $derived(stackTime(stack, now, zone));
	const newest = $derived.by(() => {
		const last = newestSum(stack);
		return last < 0 ? 'not measured' : `${readout(last)}${old && ` at ${old}`}`;
	});
	const shaded = $derived(
		stack.gaps.map(({ start, end, names }) => ({
			...{ start, end, kind: 'gap' as const, text: '', series: '' },
			says: names.length > 0 ? `${names.join(', ')} not measured` : ''
		}))
	);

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
			fill: k === 0 ? withAlpha(colour, 0.7) : undefined,
			spanGaps: false,
			points: { show: false },
			value: (_u, _v, _s, i) => formatValue(i === null ? null : own[k]?.[i], unit.display)
		};
	}

	const options = $derived.by((): ChartOptions => {
		const palette = readPalette();
		const common = pageGraph(span, room());
		const colours = COLOURS.map(themeColor);
		return {
			height,
			tzDate: zonedDate(zone),
			legend: {
				show: true,
				live: true,
				// Each circuit's mark has its colour, though only the lowest fills down to 0. The sum is
				// a line, with the colour of that line.
				markers: {
					fill: (_u, i) =>
						(i > stack.circuits.length ? palette.words : colours[(i - 1) % colours.length]) ??
						palette.muted
				}
			},
			padding: common.padding,
			cursor: common.cursor,
			scales: { x: common.x, y: { range: () => [0, (top / unit.divisor) * 1.05 || 1] } },
			axes: [
				timeAxis(palette, zone),
				{ stroke: palette.muted, grid: { stroke: palette.grid, width: 1 }, size: PLOT_LEFT }
			],
			series: [
				{ label: 'At', class: 'u-spare', value: (u) => (atNewest(u) ? old : '') },
				...stack.circuits.map((c, k) =>
					band(c.name, k, colours[k % colours.length] ?? palette.muted)
				),
				{
					label: 'Together',
					stroke: palette.words,
					width: 1.5,
					spanGaps: false,
					points: { show: false },
					value: (_u, v) => formatValue(v, unit.display)
				}
			],
			hooks: { drawClear: [bandHook(shaded, palette)] },
			bands: stack.circuits.slice(1).map((_, k) => ({
				series: [k + 2, k + 1] as [number, number],
				fill: withAlpha(colours[(k + 1) % colours.length] ?? palette.muted, 0.7)
			}))
		};
	});

	/**
	 * Say what each circuit carries at one time, and all of them.
	 *
	 * @param i - Index on the time axis.
	 * @returns Such as `east line 120 Mbit/s, west line 80 Mbit/s, together 200 Mbit/s`.
	 */
	function readout(i: number): string {
		const said = stack.circuits.map(
			(c, k) => `${c.name} ${formatValue(own[k]?.[i], unit.display)}`
		);
		return [...said, `together ${formatValue(sum[i], unit.display)}`].join(', ');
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
	<UPlotCanvas
		{options}
		{data}
		label="{name}: {stack.circuits.map((c) => c.name).join(', ')}, one on the other"
		{name}
		heading="{name}, {unit.display}"
		{readout}
		{newest}
		{time}
	/>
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
