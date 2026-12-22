<!--
@component
The one place a uPlot chart is mounted, resized, updated, and destroyed (ADR-035 #8, #10).

Pages never import uPlot; they use `TimeSeriesChart` or `LatencyChart`,
which build the options and data and pass them here. A refresh with the
same series updates the data in place (`setData`), so the chart does not
flash and the cursor stays (UI-013); `liveOptions` draws it with the
current options. New series or a new theme's colours build the chart
again, with the cursor where it was and the lines that a person has
switched off in the legend still off. The canvas has a text alternative
(`label`). A native range control under it moves the cursor point by
point; its value text says the time and every value at that point, so
keyboard and screen-reader users get the cursor time and values (12.6,
12.8). Mouse users can hover as usual.

A compact chart has no legend. Its owner shows the values itself: `onpoint`
says which moment the cursor is on, and null once the pointer or the slider
leaves. The line under the slider then names that moment (`moment`). A list
row's recent graph (`spark`, DASH-001) has no slider: its text alternative
gives its words, and its row links to the full graph.

Example: `<UPlotCanvas {options} {data} label="Traffic of sw10 Gi0/0/1" readout={fmt} />`
-->
<script lang="ts">
	import { onMount } from 'svelte';
	import uPlot from 'uplot';
	import 'uplot/dist/uPlot.min.css';
	import { backgroundOf, openPictureMenu, paintBackground } from './picture-menu.ts';
	import { liveOptions, type ChartOptions } from './uplot-options.ts';

	interface Props {
		/** The canvas takes its container's width. */
		options: ChartOptions;
		data: uPlot.AlignedData;
		/** Text alternative of the whole chart. */
		label: string;
		/** Words for the point at data index `i`. */
		readout: (i: number) => string;
		/** A card's chart: the slider has the whole width, with its words under it. */
		compact?: boolean;
		/** A list row's chart: no slider, and as narrow as its cell. */
		spark?: boolean;
		/** Hears the cursor's moment in Unix seconds, and null when it leaves. */
		onpoint?: ((at: number | null) => void) | undefined;
		/** The cursor's moment in words, shown in place of the slider's. */
		moment?: string | null;
	}

	const {
		options,
		data,
		label,
		readout,
		compact = false,
		spark = false,
		onpoint,
		moment = null
	}: Props = $props();
	const HINT = 'Read values point by point';
	/** Narrowest chart, in CSS pixels: a chart with axes needs room for their words. */
	const narrowest = $derived(spark ? 60 : 200);
	let host: HTMLDivElement;
	let plot: uPlot | null = null;
	let listening = new AbortController();
	let index = $state(0);
	let touched = $state(false);
	let signature = '';
	const count = $derived(data[0].length);
	const valueText = $derived(touched && count > 0 ? readout(Math.min(index, count - 1)) : label);

	/**
	 * Identify the series layout and the colours, so a refresh with the same ones only swaps data.
	 *
	 * @param o - Options.
	 * @returns Labels, dash patterns, scales, and colours joined.
	 */
	function layoutOf(o: ChartOptions): string {
		return JSON.stringify([
			o.series.map((s) => [s.label, s.dash, s.scale, s.stroke]),
			o.axes?.map((a) => [a.stroke, a.grid?.stroke])
		]);
	}

	/**
	 * Take the chart away, with what listens to it.
	 */
	function destroy(): void {
		listening.abort();
		listening = new AbortController();
		plot?.destroy();
		plot = null;
	}

	/**
	 * Create (or recreate) the chart at the container's width.
	 */
	function build(): void {
		const { left = -10, top = -10 } = plot?.cursor ?? {};
		const off = new Set(plot?.series.filter((s) => s.show === false).map((s) => s.label));
		destroy();
		const width = Math.max(host.clientWidth, narrowest);
		const live = liveOptions(() => options);
		const drawClear = [paintBackground, ...(live.hooks?.drawClear ?? [])];
		const hooks = { ...live.hooks, drawClear, setCursor: [report] };
		// uPlot fills a point's dot with white, in a dark theme too: it takes the page's colour.
		const dot: uPlot.Series.Points = { fill: (u) => backgroundOf(u.root) };
		const series = live.series.map((s) => ({
			...s,
			points: { ...dot, ...s.points },
			...(off.has(s.label) ? { show: false } : {})
		}));
		plot = new uPlot({ ...live, series, hooks, width }, data, host);
		openPictureMenu(plot.over, listening.signal);
		signature = layoutOf(options);
		if (left >= 0) plot.setCursor({ left, top });
	}

	/**
	 * Tell the owner which moment the cursor is on.
	 *
	 * @param u - The chart.
	 */
	function report(u: uPlot): void {
		const i = u.cursor.idx;
		onpoint?.(i === null || i === undefined ? null : (u.data[0][i] ?? null));
	}

	onMount(() => {
		build();
		const resize = new ResizeObserver(() => {
			if (plot && Math.abs(plot.width - host.clientWidth) > 2) {
				plot.setSize({ width: Math.max(host.clientWidth, narrowest), height: options.height });
			}
		});
		resize.observe(host);
		return () => {
			resize.disconnect();
			destroy();
		};
	});

	$effect(() => {
		if (!plot) return;
		if (layoutOf(options) === signature) plot.setData(data);
		else build();
	});

	/**
	 * Put the chart's cursor on the point the range control chose.
	 */
	function move(): void {
		touched = true;
		const x = data[0][index];
		if (!plot || x === undefined) return;
		plot.setCursor({ left: plot.valToPos(x, 'x'), top: plot.bbox.height / devicePixelRatio / 2 });
	}

	/**
	 * Take a card's cursor away once the slider is left, so the card shows the latest reading.
	 */
	function leave(): void {
		if (compact) plot?.setCursor({ left: -10, top: -10 });
	}
</script>

<div class={['canvas', { spark }]} role="img" aria-label={label} bind:this={host}></div>
{#if count > 0 && !spark}
	<label class={['cursor muted', { compact }]}>
		<span data-testid="moment">{moment ?? HINT}</span>
		<input
			type="range"
			aria-label={HINT}
			min="0"
			max={count - 1}
			step="1"
			bind:value={index}
			oninput={move}
			onblur={leave}
			aria-valuetext={valueText}
		/>
	</label>
{/if}

<style>
	.canvas {
		width: 100%;
		min-width: 0;
	}
	/* A row changes its colour under the pointer, and a drawing keeps the one it was given. */
	.spark {
		background: var(--surface);
	}
	.canvas :global(.u-legend) {
		font-size: 0.85rem;
		text-align: left;
		background: none;
	}
	.cursor {
		display: flex;
		gap: 0.5rem;
		align-items: center;
		font-size: 0.85rem;
	}
	.cursor input {
		flex: 1;
		max-width: 30rem;
	}
	/* The slider over its words: the words change with the cursor, and the slider never moves. */
	.compact {
		flex-direction: column-reverse;
		align-items: stretch;
		gap: 0;
		font-size: 0.75rem;
	}
	.compact input {
		max-width: none;
		margin-inline: 0;
	}
</style>
