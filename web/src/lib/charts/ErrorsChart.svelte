<!--
@component
The errors of an interface, and its dropped packets in a small graph under them (E.57 #14, UI-002;
Appendix E.58 #15).

Both graphs draw one answer, have the same width, and cover the same times, so
a moment stands at one place in both, and the page's cursor marks it in both. Each has a scale of
its own: a queue that throws away thousands of packets never makes a small error rate read as 0. A
window with no count of drops has the reason in words, and no empty graph.

Example: `<ErrorsChart view={graph} height={95} dropsHeight={85} />`
-->
<script lang="ts">
	import type { GraphView } from '#lib/api/types.ts';
	import TimeSeriesChart from './TimeSeriesChart.svelte';
	import { splitDrops } from './series.ts';

	interface Props {
		view: GraphView;
		height?: number;
		dropsHeight?: number;
		/** Whose graph it is, where a page has several (E.63 #6). */
		subject?: string;
	}

	const { view, height = 110, dropsHeight = 90, subject = '' }: Props = $props();
	const DROPS = 'Dropped packets';
	const parts = $derived(splitDrops(view));
</script>

<TimeSeriesChart view={parts.errors} {height} axis={view.series} name="Errors" {subject} />
{#if parts.drops}
	<div data-graph="drops">
		{#if parts.noDrops === null}
			<h4>{DROPS}, {parts.drops.unit.display}</h4>
			<TimeSeriesChart
				view={parts.drops}
				height={dropsHeight}
				axis={view.series}
				name={DROPS}
				{subject}
			/>
		{:else}
			<p><b>{DROPS}:</b> no count in this window: {parts.noDrops}.</p>
		{/if}
	</div>
{/if}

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
		margin: 0.2rem 0;
		font-size: 0.85rem;
	}
</style>
