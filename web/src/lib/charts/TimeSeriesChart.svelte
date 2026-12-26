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
text alternative (`sparkText`). On a page with one cursor the chart takes
the page's plot area and window (`pageGraph`, E.58 #13), and its heading
names the unit. With no moment marked, the key shows the newest measured values,
with their time once they are older than one poll interval (E.58 #19).

In a window whose steps are longer than one poll, a full graph draws the peak of each step as a thin
line over the average, and its key and its slider say both (E.72). A card and a row keep the average
alone.

Example: `<TimeSeriesChart view={graph} height={260} />`
-->
<script lang="ts">
	import type uPlot from 'uplot';
	import type { GraphView, Series } from '#lib/api/types.ts';
	import { formatInstant, knownZone } from '#lib/format/time.ts';
	import { pageCursor } from '#lib/state/page-cursor.svelte.ts';
	import { newestText, oldText, sharedTime } from './newest.ts';
	import { PAIR, bothText, hasPeaks, newestBoth, pairText, peakColumn } from './peak.ts';
	import { isPercentile } from './percentile.ts';
	import { atNewest, nearestSample, pageGraph } from './page-graph.ts';
	import { PLOT_LEFT, timeSpan } from './plot-area.ts';
	import { plotRoom } from './plot-room.ts';
	import UPlotCanvas from './UPlotCanvas.svelte';
	import { referenceHook } from './reference-lines.ts';
	import { alignSeries, formatValue, shadedBands, unitOf } from './series.ts';
	import { sparkText } from './spark.ts';
	import { readPalette } from './palette.ts';
	import {
		bandHook,
		peakBands,
		peakStyle,
		peakToggle,
		seriesStyle,
		timeAxis,
		zonedDate
	} from './uplot-options.ts';

	interface Props {
		view: GraphView;
		height?: number;
		compact?: boolean;
		/** A list row's recent graph: the lines and the gaps alone (DASH-001). */
		spark?: boolean;
		/** Draw the capacity lines, extending the scale to them (12.6). */
		showReferences?: boolean;
		/** Draw the 95th percentile of the window (E.72). */
		showPercentile?: boolean;
		/** The graph's name on the page's slider. */
		name?: string;
		/** Whose graph it is, where a page has several of one name. */
		subject?: string;
		/** Series whose times the time axis covers too: two graphs of one answer then line up. */
		axis?: Series[];
		/** The graph right under this one has the times, so this one draws none. */
		timesBelow?: boolean;
		/** A card on a page whose one slider moves its mark too (E.63 #6). */
		joins?: boolean;
		/** Hears the cursor's moment in Unix seconds, and null when it leaves. */
		onpoint?: (at: number | null) => void;
	}

	const {
		view,
		height = 260,
		compact = false,
		spark = false,
		showReferences = false,
		showPercentile = false,
		name = view.kind,
		subject = '',
		axis = [],
		timesBelow = false,
		joins = false,
		onpoint
	}: Props = $props();
	const page = pageCursor();
	const room = plotRoom();
	const onPage = $derived(page !== undefined && !compact && !spark);
	let at = $state<number | null>(null);
	const palette = $derived(readPalette());
	const zone = $derived(knownZone(view.window.timezone) ? view.window.timezone : 'UTC');
	const aligned = $derived(alignSeries(view.series, view.unit, axis));
	const positions = $derived([...new Set(view.series.map((s) => s.position))]);
	const units = $derived([...new Set(view.series.map((s) => unitOf(s, view.unit).display))]);
	/** Says the time of old values once: the heading has the unit, so the key keeps its width. */
	const once = $derived(
		onPage && units.length === 1 ? sharedTime(view.series, view.generated_at, zone) : ''
	);
	const refs = $derived(
		view.references
			.filter((r) => (isPercentile(r.kind) ? showPercentile : showReferences))
			.map((r) => ({ ...r, value: r.value / view.unit.divisor }))
	);
	const peaks = $derived(!compact && !spark && view.series.some(hasPeaks));
	/** The peaks of each series. They come first in the chart, so each average is drawn over them. */
	const tops = $derived(
		peaks ? view.series.map((s) => peakColumn(s, unitOf(s, view.unit).divisor, aligned.xs)) : []
	);

	/**
	 * Style one series, with its words in the key: its newest value has its time once it is old.
	 *
	 * @param s - The series.
	 * @param i - Its index.
	 * @returns The uPlot series.
	 */
	function keyed(s: Series, i: number): uPlot.Series {
		const { display } = unitOf(s, view.unit);
		const old = oldText(s, view.generated_at, zone);
		const say = (v: number | null, idx: number | null, unit: string) => {
			if (!peaks) return formatValue(v, unit).trim();
			const peak = tops[i]?.[idx ?? -1];
			// The heading has the unit, and the key's first words say which value is which.
			return onPage ? pairText(v, peak) : bothText(v, peak, unit);
		};
		const value = (u: uPlot, v: number | null, _series: number, idx: number | null) => {
			if (v == null || !atNewest(u)) return say(v, idx, display);
			return once ? say(v, idx, '') : `${say(v, idx, display)}${old}`;
		};
		return { ...seriesStyle(s, i, positions, palette, peaks), value };
	}

	const options = $derived.by((): Omit<uPlot.Options, 'width'> => {
		const top = refs.length > 0 ? Math.max(...refs.map((r) => r.value)) * 1.05 : null;
		const common = onPage ? pageGraph(timeSpan(view.window), room()) : null;
		return {
			height,
			tzDate: zonedDate(zone),
			legend: { show: !compact && !spark, live: true },
			cursor: spark ? { show: false } : (common?.cursor ?? { drag: { x: false, y: false } }),
			...(spark ? { padding: [3, 2, 3, 2] as uPlot.Padding } : {}),
			...(common ? { padding: common.padding } : {}),
			scales: {
				x: common?.x ?? { time: true },
				y: {
					range: (_u, min, max) => [Math.min(0, min ?? 0), Math.max(max ?? 1, top ?? 0) || 1]
				}
			},
			axes: spark
				? [{ show: false }, { show: false }]
				: [
						timesBelow
							? { ...timeAxis(palette, zone), size: 6, values: () => [] }
							: timeAxis(palette, zone),
						{
							label: compact || onPage ? undefined : units.join(', ') || view.unit.display,
							stroke: palette.muted,
							grid: { stroke: palette.grid, width: 1 },
							size: compact ? 40 : PLOT_LEFT
						}
					],
			series: [
				// The page's slider names a marked moment, once for all graphs.
				onPage
					? {
							label: peaks ? PAIR : 'At',
							class: peaks ? 'u-words' : 'u-spare',
							value: (u) => (atNewest(u) && once ? `${peaks ? 'at ' : ''}${once}` : '')
						}
					: { value: (_u, v) => (v == null ? '—' : formatInstant(new Date(v * 1000), zone)) },
				...(peaks ? view.series.map((s, i) => peakStyle(s, i, palette)) : []),
				...view.series.map(keyed)
			],
			...(peaks ? { bands: peakBands(view.series, palette) } : {}),
			hooks: {
				setSeries: peaks ? [peakToggle(view.series.length)] : [],
				drawClear: [bandHook(shadedBands(view.series), palette, !spark)],
				draw: refs.length > 0 ? [referenceHook(refs, palette)] : []
			}
		};
	});

	const data = $derived([aligned.xs, ...tops, ...aligned.ys] as uPlot.AlignedData);

	/** The newest measured value of every series, in words. */
	const newest = $derived(
		view.series
			.map((s) => {
				const unit = unitOf(s, view.unit);
				const both = peaks ? newestBoth(s, unit) : null;
				const text = both
					? `${both}${oldText(s, view.generated_at, zone)}`
					: newestText(s, unit, view.generated_at, zone);
				return `${s.label} ${text ?? 'no data'}`;
			})
			.join(', ')
	);

	/**
	 * Say every series' value at one point.
	 *
	 * @param i - Index on the shared time axis.
	 * @returns A sentence for the live readout.
	 */
	function readout(i: number): string {
		const values = view.series.map((s, k) => {
			const at = onPage ? nearestSample({ data }, tops.length + k + 1, i) : i;
			const v = aligned.ys[k]?.[at];
			if (v == null) return `${s.label} ${v === undefined ? 'no sample' : 'no data (gap)'}`;
			const { display } = unitOf(s, view.unit);
			return `${s.label} ${peaks ? bothText(v, tops[k]?.[at], display) : formatValue(v, display)}`;
		});
		return values.join(', ');
	}

	/**
	 * Word the time of one point.
	 *
	 * @param i - Index on the shared time axis.
	 * @returns Such as `2026-12-24 14:30:00`.
	 */
	function time(i: number): string {
		const x = aligned.xs[i];
		return x === undefined ? '—' : formatInstant(new Date(x * 1000), zone);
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
	{newest}
	{time}
	name={[subject, name].filter(Boolean).join(', ')}
	heading={onPage ? `${name}, ${units.join(', ')}` : undefined}
	{compact}
	{joins}
	{spark}
	onpoint={compact ? point : undefined}
	moment={at === null ? null : formatInstant(new Date(at * 1000), zone)}
/>

<style>
	/* The first words of a key whose graph has peaks (E.72): they have no line of their own. */
	:global(.u-words .u-marker),
	:global(.u-words .u-value:empty) {
		display: none;
	}
	:global(.headed) {
		container-type: inline-size;
	}
	/* A key beside its heading keeps to one line. In a narrow graph the words "Average / peak" give way:
	   the wide graph above has them, and a screen reader still reads them here. */
	@media (min-width: 40.01rem) {
		@container (max-width: 48rem) {
			:global(.headed .u-words > th) {
				position: absolute;
				overflow: hidden;
				width: 1px;
				height: 1px;
				clip-path: inset(50%);
				white-space: nowrap;
			}
		}
	}
</style>
