<!--
@component
The errors of an interface, and its dropped packets in a small graph under them (E.57 #14, UI-002;
Appendix E.58 #15).

Both graphs draw one answer, have the same width, and cover the same times, so
a moment stands at one place in both, and the page's cursor marks it in both. Each has a scale of
its own: a queue that throws away thousands of packets never makes a small error rate read as 0. The
times stand once, under the lower graph. A window with no count of drops has the reason in words,
and no empty graph; the errors then have the room and the times. The height is that of the keys as well: one
that takes a second line has it from the drawings. A low drawing has two numbers on its axis: 0 and the top of the
scale (E.72).

Example: `<ErrorsChart view={graph} height={176} />`
-->
<script lang="ts">
	import type { GraphView } from '#lib/api/types.ts';
	import TimeSeriesChart from './TimeSeriesChart.svelte';
	import { legendLines } from './legend-lines.ts';
	import { splitDrops } from './series.ts';

	interface Props {
		view: GraphView;
		/** Of all that is under the first heading. */
		height?: number;
		/** Whose graph it is, where a page has several (E.63 #6). */
		subject?: string;
		/** A wide graph on the same page says "Average / peak" (E.72). */
		wordsAbove?: boolean;
	}

	const { view, height = 200, subject = '', wordsAbove = false }: Props = $props();
	const DROPS = 'Drops';
	/** The heading of the drops, or the line that says why there is no count. */
	const HEADING = 24;
	/** The lower graph has the times, 22 px more than the edge that the upper one keeps. */
	const TIMES = 22;
	const parts = $derived(splitDrops(view));
	const both = $derived(parts.drops !== null && parts.noDrops === null);
	/** What the keys take beyond one line each, once an old value has its time beside it. */
	let extra = $state(0);
	/** A drawing of fewer pixels says nothing. */
	const LEAST = 36;
	const room = $derived(height - extra);
	const plot = $derived(Math.max(LEAST, (room - HEADING - TIMES) / 2));
	/** So low that the axis of the library would have 0 alone. */
	const low = $derived(plot < 100);
	const upper = $derived(both ? plot : Math.max(LEAST, room - (parts.drops ? HEADING : 0)));
</script>

<div {@attach legendLines((px) => (extra = px))}>
	<TimeSeriesChart
		view={parts.errors}
		height={upper}
		axis={view.series}
		name="Errors"
		timesBelow={both}
		{subject}
		{low}
		{wordsAbove}
	/>
	{#if parts.drops}
		<div data-graph="drops">
			{#if parts.noDrops === null}
				<h4>{DROPS}, {parts.drops.unit.display}</h4>
				<TimeSeriesChart
					view={parts.drops}
					height={plot + TIMES}
					axis={view.series}
					name={DROPS}
					{subject}
					{low}
					{wordsAbove}
				/>
			{:else}
				<p><b>{DROPS}:</b> no count in this window: {parts.noDrops}.</p>
			{/if}
		</div>
	{/if}
</div>

<style>
	/* The chart puts its legend beside the heading, as in GraphPanel. */
	h4 {
		width: max-content;
		height: 1.5rem;
		margin: 0;
		font-size: 0.95rem;
		line-height: 1.5rem;
	}
	p {
		margin: 0;
		font-size: 0.85rem;
		line-height: 1.5rem;
	}
</style>
