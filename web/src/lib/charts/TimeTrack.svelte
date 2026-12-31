<!--
@component
One bar on the time axis of the graphs around it: a ping strip, or a row of delay cells
(Appendix E.58 #4, #6, #13).

It gives its drawing the plot area of the graphs, shows the page's cursor, and moves that cursor
while the pointer is over it. A range can be picked on it (E.77). The drawing is SVG with positions in
percent, so it needs no measuring and no inline style (ADR-035 #13).

Example: `<TimeTrack name="east" {span} words="Every poll answered.">{#snippet children()}<rect …/>{/snippet}</TimeTrack>`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { pageCursor } from '#lib/state/page-cursor.svelte.ts';
	import { picksRange } from './pick-on.ts';
	import { momentAt, placeOf, stretchOf } from './plot-area.ts';

	interface Props {
		/** Stands at the left, in the room of the value axis. */
		name: string;
		/** The whole name, where `name` is cut. */
		whole?: string | undefined;
		/** Start and end of the window, in Unix seconds. */
		span: [number, number];
		/** Text alternative of the drawing. */
		words: string;
		/** A graph beside it has the loss axis at its right. */
		lossAxis?: boolean;
		/** Marks the bar in a test. */
		track: string;
		children: Snippet;
	}

	const { name, whole, span, words, lossAxis = false, track, children }: Props = $props();
	const cursor = pageCursor();
	const x = $derived(placeOf(cursor?.at ?? null, span));
	const picked = $derived(stretchOf(cursor?.pick.box ?? null, span));

	/**
	 * Move the page's cursor to the moment under the pointer.
	 *
	 * @param event - The pointer's move.
	 */
	function follow(event: PointerEvent & { currentTarget: SVGSVGElement }): void {
		cursor?.point(momentAt(event, event.currentTarget, span));
	}
</script>

<div class={['track', { 'loss-axis': lossAxis }]} data-track={track}>
	<span class="name muted" title={whole}>{name}</span>
	<svg
		role="img"
		aria-label={words}
		onpointermove={follow}
		onpointerleave={() => cursor?.point(null)}
		{@attach picksRange(cursor?.pick, () => span)}
	>
		{@render children()}
		{#if picked}<rect class="picked" x={picked.x} width={picked.width} height="100%" />{/if}
		{#if x}<line class="cursor" x1={x} x2={x} y1="0" y2="100%" />{/if}
	</svg>
</div>

<style>
	/* The columns are PLOT_LEFT, the plot, and PLOT_RIGHT or LOSS_AXIS (plot-area.ts). */
	.track {
		display: grid;
		grid-template-columns: 60px minmax(0, 1fr) 16px;
		align-items: center;
		margin-bottom: 2px;
	}
	.loss-axis {
		grid-template-columns: 60px minmax(0, 1fr) 50px;
	}
	.name {
		font-size: 0.8rem;
		line-height: 1;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	svg {
		display: block;
		width: 100%;
		height: 14px;
		overflow: hidden;
	}
	.cursor {
		stroke: var(--ink);
		stroke-width: 1.5;
	}
</style>
