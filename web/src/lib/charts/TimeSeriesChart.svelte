<!--
@component
A traffic, packets, errors, or utilization graph from one `GraphView` (12.6, UI-002, UI-010).

The chart is uPlot (through `UPlotCanvas`). Below it, `GraphDetails` gives
what a chart alone cannot: the resolution of every series (native samples
or rollup buckets), the display zone, the marker stretches in words, a
table of minimum, mean, maximum, and last value, and the bounded export
links. `compact` draws a small card chart for the device's interface graph
view (UI-016) with the same gap rules; `onpoint` tells the card which moment
the cursor is on, because a card has no legend. `spark` draws a list row's
recent graph (DASH-001): no axes, no cursor, no slider, with words for its
text alternative (`sparkText`).

Example: `<TimeSeriesChart view={graph} height={260} />`
-->
<script lang="ts">
	import type uPlot from 'uplot';
	import type { GraphView, Series } from '#lib/api/types.ts';
	import { formatInstant, knownZone } from '#lib/format/time.ts';
	import UPlotCanvas from './UPlotCanvas.svelte';
	import { referenceHook } from './reference-lines.ts';
	import { alignSeries, formatValue, shadedBands, unitOf } from './series.ts';
	import { sparkText } from './spark.ts';
	import { bandHook, readPalette, seriesStyle, timeAxis, zonedDate } from './uplot-options.ts';

	interface Props {
		view: GraphView;
		height?: number;
		compact?: boolean;
		/** A list row's recent graph: the lines and the gaps alone (DASH-001). */
		spark?: boolean;
		/** Draw the capacity lines, extending the scale to them (12.6). */
		showReferences?: boolean;
		/** Series whose times the time axis covers too: two graphs of one answer then line up. */
		axis?: Series[];
		/** Hears the cursor's moment in Unix seconds, and null when it leaves. */
		onpoint?: (at: number | null) => void;
	}

	const {
		view,
		height = 260,
		compact = false,
		spark = false,
		showReferences = false,
		axis = [],
		onpoint
	}: Props = $props();
	let at = $state<number | null>(null);
	const palette = $derived(readPalette());
	const zone = $derived(knownZone(view.window.timezone) ? view.window.timezone : 'UTC');
	const aligned = $derived(alignSeries(view.series, view.unit, axis));
	const positions = $derived([...new Set(view.series.map((s) => s.position))]);
	const units = $derived([...new Set(view.series.map((s) => unitOf(s, view.unit).display))]);
	const refs = $derived(
		showReferences ? view.references.map((r) => ({ ...r, value: r.value / view.unit.divisor })) : []
	);

	const options = $derived.by((): Omit<uPlot.Options, 'width'> => {
		const top = refs.length > 0 ? Math.max(...refs.map((r) => r.value)) * 1.05 : null;
		return {
			height,
			tzDate: zonedDate(zone),
			legend: { show: !compact && !spark, live: true },
			cursor: spark ? { show: false } : { drag: { x: false, y: false } },
			...(spark ? { padding: [3, 2, 3, 2] as uPlot.Padding } : {}),
			scales: {
				x: { time: true },
				y: {
					range: (_u, min, max) => [Math.min(0, min ?? 0), Math.max(max ?? 1, top ?? 0) || 1]
				}
			},
			axes: spark
				? [{ show: false }, { show: false }]
				: [
						timeAxis(palette, zone),
						{
							label: compact ? undefined : units.join(', ') || view.unit.display,
							stroke: palette.muted,
							grid: { stroke: palette.grid, width: 1 },
							size: compact ? 40 : 60
						}
					],
			series: [
				{ value: (_u, v) => (v === null ? '—' : formatInstant(new Date(v * 1000), zone)) },
				...view.series.map((s, i) => seriesStyle(s, i, positions, palette, unitOf(s, view.unit)))
			],
			hooks: {
				drawClear: [bandHook(shadedBands(view.series), palette)],
				draw: refs.length > 0 ? [referenceHook(refs, palette)] : []
			}
		};
	});

	const data = $derived([aligned.xs, ...aligned.ys] as uPlot.AlignedData);

	/**
	 * Say the time and every series' value at one point.
	 *
	 * @param i - Index on the shared time axis.
	 * @returns A sentence for the live readout.
	 */
	function readout(i: number): string {
		const x = aligned.xs[i];
		if (x === undefined) return '';
		const values = view.series.map((s, k) => {
			const v = aligned.ys[k]?.[i];
			return `${s.label} ${v === undefined ? 'no sample' : v === null ? 'no data (gap)' : formatValue(v, unitOf(s, view.unit).display)}`;
		});
		return `${formatInstant(new Date(x * 1000), zone)}: ${values.join(', ')}`;
	}

	/**
	 * Note the cursor's moment, and pass it on.
	 *
	 * @param moment - Unix seconds, or null.
	 */
	function point(moment: number | null): void {
		at = moment;
		onpoint?.(moment);
	}
</script>

<UPlotCanvas
	{options}
	{data}
	label={spark ? sparkText(view) : `${view.kind} graph of ${view.subject}`}
	{readout}
	{compact}
	{spark}
	onpoint={compact ? point : undefined}
	moment={at === null ? null : formatInstant(new Date(at * 1000), zone)}
/>
