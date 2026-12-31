<!--
@component
The range and the slider of a page's graphs, in one bar that stays in sight (12.6, 12.8;
Appendix E.58 #13).

The slider goes over the points of the page's first graph. It pins the page's cursor, so every
graph marks that moment. Its words give the time and the value of each graph, for a person who
hears the page. With no moment marked they are the newest measured values, and an old one has its
time (E.58 #19). **Now** lets the moment go. `children` stands at the right end of the bar.

The bar also takes a range that is picked on one of the graphs (E.77): `BarWords` says it, beside the moment.

Example: `<TimeBar {range} {zone} {times} onChange={setRange} />`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import RangePicker from '#lib/components/RangePicker.svelte';
	import { formatInstant, knownZone } from '#lib/format/time.ts';
	import { nearest, pageCursor } from '#lib/state/page-cursor.svelte.ts';
	import type { GraphRange } from '#lib/state/range.ts';
	import BarWords from './BarWords.svelte';
	import './range-pick.css';

	interface Props {
		range: GraphRange;
		zone: string;
		/** Hears a new range. A picked one gets an entry of its own in the history, so Back leaves it. */
		onChange: (range: GraphRange, picked: boolean) => void;
		/** The points that the slider stops at, in Unix seconds. */
		times: number[];
		/** A graph under it has the loss axis at its right. */
		lossAxis?: boolean;
		children?: Snippet | undefined;
	}

	const { range, zone: named, onChange, times, lossAxis = false, children }: Props = $props();
	const zone = $derived(knownZone(named) ? named : 'UTC');
	const cursor = pageCursor();
	const last = $derived(times.length - 1);
	const at = $derived(cursor?.at ?? null);
	const index = $derived(at === null ? last : nearest(times, at));
	const pinned = $derived(cursor?.pinned ?? null);
	const moment = $derived(times[index]);
	let slider = $state<HTMLInputElement>();

	/**
	 * Take a range from the buttons or the form. It closes an open box.
	 *
	 * @param next - The range.
	 */
	function choose(next: GraphRange): void {
		cursor?.pick.cancel();
		onChange(next, false);
	}

	$effect(() => {
		const [first, end] = [times[0], times.at(-1)];
		if (pinned === null || first === undefined || end === undefined) return;
		// Another range, or a window that moved on: no graph shows the moment any more.
		if (pinned < first || pinned > end) cursor?.pin(null);
	});
	const time = $derived(moment === undefined ? '—' : formatInstant(new Date(moment * 1000), zone));
	const shown = $derived(at === null ? 'Newest values' : time);
</script>

<div class="time-bar" data-testid="time-bar">
	<RangePicker {range} zone={named} onChange={choose}>
		<BarWords
			{range}
			{zone}
			{shown}
			onPick={(next) => onChange(next, true)}
			toSlider={() => slider?.focus()}
		/>
		{#if children}<span class="end">{@render children()}</span>{/if}
	</RangePicker>
	{#if times.length > 0}
		<div class={['slider', { 'loss-axis': lossAxis }]}>
			<input
				type="range"
				bind:this={slider}
				aria-label="Read values point by point"
				min="0"
				max={last}
				step="1"
				value={index}
				oninput={(e) => cursor?.pin(times[Number(e.currentTarget.value)] ?? null)}
				aria-valuetext="{shown}: {cursor?.words(at === null ? null : (moment ?? 0)) ?? ''}"
			/>
		</div>
	{/if}
</div>

<style>
	.time-bar {
		position: sticky;
		top: 0;
		z-index: 5;
		padding: 0.15rem 0 0;
		background: var(--page);
	}
	.end {
		margin-left: auto;
	}
	/* Where a custom range in words would need a second line, the bar has two lines for every range. A range that
	   is picked then moves no graph. */
	@media (max-width: 60rem) {
		.time-bar :global(.range) {
			flex-basis: 100%;
		}
	}
	@media (max-width: 78rem) {
		.time-bar :global(.line:has(.end) > .range) {
			flex-basis: 100%;
		}
	}
	/* The slider stands over the plot: its thumb is on the mark (plot-area.ts). */
	.slider {
		padding: 0 8px 0 52px;
	}
	.loss-axis {
		padding-right: 42px;
	}
	/* A thin track in one colour: the usual one fills up to the thumb, which stands at the end. */
	.slider input {
		display: block;
		width: 100%;
		height: 16px;
		margin: 0;
		padding: 0;
		appearance: none;
		background: none;
		cursor: ew-resize;
	}
	/* The ring goes around the thumb: around the whole slider it covers the words beside it. */
	.slider input:focus-visible {
		outline: none;
	}
	.slider input:focus-visible::-webkit-slider-thumb {
		outline: 2px solid var(--focus-ring);
		outline-offset: 2px;
	}
	.slider input:focus-visible::-moz-range-thumb {
		outline: 2px solid var(--focus-ring);
		outline-offset: 2px;
	}
	.slider input::-webkit-slider-runnable-track {
		height: 4px;
		border-radius: 2px;
		background: color-mix(in srgb, var(--edge-control) 55%, var(--page));
	}
	.slider input::-moz-range-track {
		height: 4px;
		border-radius: 2px;
		background: color-mix(in srgb, var(--edge-control) 55%, var(--page));
	}
	.slider input::-webkit-slider-thumb {
		width: 16px;
		height: 16px;
		margin-top: -6px;
		border: 0;
		border-radius: 50%;
		appearance: none;
		background: var(--action);
	}
	.slider input::-moz-range-thumb {
		width: 16px;
		height: 16px;
		border: 0;
		border-radius: 50%;
		background: var(--action);
	}
	/* Forced colours take each fill away, and the slider is nothing but fills. */
	@media (forced-colors: active) {
		.slider input::-webkit-slider-runnable-track {
			forced-color-adjust: none;
			background: CanvasText;
		}
		.slider input::-moz-range-track {
			forced-color-adjust: none;
			background: CanvasText;
		}
		.slider input::-webkit-slider-thumb {
			forced-color-adjust: none;
			outline-color: CanvasText;
			background: Highlight;
		}
		.slider input::-moz-range-thumb {
			forced-color-adjust: none;
			outline-color: CanvasText;
			background: Highlight;
		}
	}
	/* A control that the keyboard reaches never lands under the bar (WCAG 2.4.11). */
	:global(html:has(.time-bar)) {
		scroll-padding-top: 6rem;
	}
</style>
