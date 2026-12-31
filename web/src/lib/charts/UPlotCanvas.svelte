<!--
@component
The one place a uPlot chart is mounted, resized, updated, and destroyed (ADR-035 #8, #10).

Pages never import uPlot; they use `TimeSeriesChart` or `LatencyChart`, which build the options and data
and pass them here. A refresh with the same series updates the data in place (`setData`), so the chart does
not flash and the cursor stays (UI-013); `liveOptions` draws it with the current options. New series or a new
theme's colours build the chart again, with the cursor and the keyboard where they were and the lines that a
person has switched off in the key still off (`graph-key.ts`). On paper it has the width of the sheet
(`paper.css`). The canvas has a text alternative (`label`). A native range control under it moves the cursor
point by point; its value text says the time and every value there, for the keyboard and a screen reader
(12.6, 12.8).

On a page with one cursor for all its graphs (`PageCursor`, E.58 #13), a full chart follows that
cursor, moves it while the pointer is over the chart, and gives its words to the page's slider. A person
can pick a range on it, and it shows the page's box (E.77). With no moment marked, a legend shows the
newest measured values (E.58 #19). `headed` puts it above the drawing, beside the graph's heading.

A compact chart has no legend. Its owner shows the values itself: `onpoint` says which moment the
cursor is on, and null once the pointer or the slider leaves. The line under the slider then names
that moment (`moment`). A list row's recent graph (`spark`, DASH-001) has no slider: its title gives
its words, and its row links to the full graph.

Example: `<UPlotCanvas {options} {data} label="Traffic of sw10 Gi0/0/1" readout={fmt} />`
-->
<script lang="ts">
	import { onMount, untrack } from 'svelte';
	import uPlot from 'uplot';
	import 'uplot/dist/uPlot.min.css';
	import './graph-key.css';
	import './paper.css';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import { nearest, pageCursor } from '#lib/state/page-cursor.svelte.ts';
	import { focusedEntry, keyButtons, sayShown } from './graph-key.ts';
	import { backgroundOf, openPictureMenu, paintBackground } from './picture-menu.ts';
	import { markMoment, sayAt, showNewest, shownSpan, watchPointer } from './page-graph.ts';
	import { drawBox, picksOn } from './pick-on.ts';
	import PointSlider from './PointSlider.svelte';
	import { layoutOf, liveOptions, type ChartOptions } from './uplot-options.ts';

	interface Props {
		/** The canvas takes its container's width. */
		options: ChartOptions;
		data: uPlot.AlignedData;
		/** Text alternative of the whole chart. */
		label: string;
		/** Words for the values at data index `i`, without the time. */
		readout: (i: number) => string;
		/** Words for the newest measured values. */
		newest: string;
		/** The time at data index `i`, in words. */
		time: (i: number) => string;
		/** The graph's name on the page's slider, such as `Traffic`. */
		name?: string;
		/** The heading beside which the legend stands, above the drawing; it keeps that room free. */
		heading?: string | undefined;
		/** What else stands beside the heading, in pixels: a key of the graph's own (E.71). */
		taken?: number;
		/** A card's chart: the slider has the whole width, with its words under it. */
		compact?: boolean;
		/** A card's chart that follows the page's cursor, and has no slider of its own (E.63 #6). */
		joins?: boolean;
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
		newest,
		time,
		name = '',
		heading,
		taken = 0,
		compact = false,
		joins = false,
		spark = false,
		onpoint,
		moment = null
	}: Props = $props();
	/** Narrowest chart, in CSS pixels: a chart with axes needs room for their words. */
	const narrowest = $derived(spark ? 60 : 200);
	const page = pageCursor();
	const kiosk = inKiosk();
	/** With a key, the drawing alone is the picture: the key beside it has buttons. */
	const keyed = $derived(options.legend?.show === true);
	const shared = $derived((compact && !joins) || spark ? undefined : page);
	/** The pointer is over this chart, so this chart leads and does not follow. */
	let pointing = false;
	let host: HTMLDivElement;
	let plot: uPlot | null = null;
	let listening = new AbortController();
	let index = $state(0);
	let touched = $state(false);
	let signature = '';
	const count = $derived(data[0].length);
	const valueText = $derived.by(() => {
		if (!touched || count === 0) return label;
		const i = Math.min(index, count - 1);
		return `${time(i)}: ${readout(i)}`;
	});

	/** Take the chart away, with what listens to it. */
	function destroy(): void {
		listening.abort();
		listening = new AbortController();
		plot?.destroy();
		plot = null;
	}

	/** Create (or recreate) the chart at the container's width. */
	function build(): void {
		const { left = -10, top = -10 } = plot?.cursor ?? {};
		const off = new Set(plot?.series.filter((s) => s.show === false).map((s) => s.label));
		const focused = focusedEntry(host);
		destroy();
		const width = Math.max(host.clientWidth, narrowest);
		const live = liveOptions(() => options);
		const drawClear = [paintBackground, ...(live.hooks?.drawClear ?? [])];
		const hooks = {
			...live.hooks,
			drawClear,
			draw: [...(live.hooks?.draw ?? []), follow],
			setSeries: [...(live.hooks?.setSeries ?? []), sayShown],
			setCursor: [report]
		};
		// uPlot fills a point's dot with white, in a dark theme too: it takes the page's colour.
		const dot: uPlot.Series.Points = { fill: (u) => backgroundOf(u.root) };
		const series = live.series.map((s) => ({
			...s,
			points: { ...dot, ...s.points },
			...(off.has(s.label) ? { show: false } : {})
		}));
		plot = new uPlot({ ...live, series, hooks, width }, data, host);
		openPictureMenu(plot.over, listening.signal);
		keyButtons(
			plot,
			untrack(() => name || label),
			focused,
			kiosk,
			listening.signal
		);
		nameDrawing();
		if (shared) {
			const drawn = plot;
			picksOn(drawn.over, listening.signal, shared.pick, () => shownSpan(drawn));
			watchPointer(drawn.over, listening.signal, (on) => {
				pointing = on;
				if (!on) page?.point(null);
				if (!on && plot) follow(plot);
			});
		}
		signature = layoutOf(options);
		if (left >= 0 && !shared) plot.setCursor({ left, top });
	}

	/** Say what the drawing is; with a key the host is no picture, for its buttons would be lost in it. */
	function nameDrawing(): void {
		const drawing = keyed ? host.querySelector('.u-wrap') : null;
		drawing?.setAttribute('role', 'img');
		drawing?.setAttribute('aria-label', label);
	}
	$effect(nameDrawing);

	/** Give the chart the width of its place and the height that its owner says. */
	function fill(): void {
		const size = { width: Math.max(host.clientWidth, narrowest), height: options.height };
		if (plot && (Math.abs(plot.width - size.width) > 2 || plot.height !== size.height))
			plot.setSize(size);
	}

	/**
	 * Mark the page's moment in this chart, unless the pointer is here and this chart leads, and draw
	 * the page's box. A chart with a cursor of its own shows the newest values while nothing is marked.
	 *
	 * @param u - The chart, drawn at least once.
	 */
	function follow(u: uPlot): void {
		const at = untrack(() => shared?.at ?? null);
		const box = untrack(() => shared?.pick.box ?? null);
		if (shared && !pointing) markMoment(u, at);
		if (shared) drawBox(u.over, box, shownSpan(u));
		if (!shared && !compact && !spark && u.cursor.idx == null) showNewest(u);
	}

	/**
	 * Tell the owner which moment the cursor is on.
	 *
	 * @param u - The chart.
	 */
	function report(u: uPlot): void {
		const i = u.cursor.idx;
		const at = i === null || i === undefined ? null : (u.data[0][i] ?? null);
		// After each drawing uPlot sets its cursor again; the page's moment comes back here.
		follow(u);
		onpoint?.(at);
		if (pointing) page?.point(at);
	}

	onMount(() => {
		build();
		const resize = new ResizeObserver(fill);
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

	// A graph gives the second line of its key up from its drawing (`legend-lines.ts`).
	$effect(fill);

	$effect(() => {
		const at = shared?.at ?? null;
		void shared?.pick.box;
		// Before the first drawing there is no scale: the draw hook marks the moment then.
		if (plot?.scales['x']?.min != null) follow(plot);
		// A card shows its numbers itself, so it hears of the page's moment.
		const sample = at === null ? -1 : nearest(data[0], at);
		if (joins && !pointing) untrack(() => onpoint?.(data[0][sample] ?? null));
	});

	$effect(() =>
		shared?.tell(
			name || label,
			sayAt(() => data[0], readout, newest),
			() => host
		)
	);

	/** Put the chart's cursor on the point the range control chose. */
	function move(): void {
		touched = true;
		const x = data[0][index];
		if (!plot || x === undefined) return;
		plot.setCursor({ left: plot.valToPos(x, 'x'), top: plot.bbox.height / devicePixelRatio / 2 });
	}

	/** Take a card's cursor away once the slider is left, so the card shows the latest reading. */
	function leave(): void {
		if (compact) plot?.setCursor({ left: -10, top: -10 });
	}
</script>

<div
	class={['canvas', { spark, headed: heading !== undefined }]}
	style:--heading="calc({(heading?.length ?? 0) + 2}ch + {taken}px)"
	role={keyed ? null : 'img'}
	aria-label={keyed ? null : label}
	title={spark ? label : null}
	bind:this={host}
></div>
{#if count > 0 && !spark && !shared}
	<PointSlider
		bind:index
		{count}
		words={valueText}
		{moment}
		{compact}
		oninput={move}
		onblur={leave}
	/>
{/if}

<style>
	/* `graph-key.css` has the key. */
	.canvas {
		width: 100%;
		min-width: 0;
	}
	/* A row changes its colour under the pointer, and a drawing keeps the one it was given. */
	.spark {
		background: var(--surface);
	}
</style>
