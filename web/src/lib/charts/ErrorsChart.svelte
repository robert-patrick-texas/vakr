<!--
@component
The errors of an interface, and its dropped packets in a small graph under them (E.57, UI-002).

Both graphs draw one answer, have the same width, and cover the same times, so
a moment stands at one place in both. Each has a scale of its own: a queue that
throws away thousands of packets never makes a small error rate read as 0. A
window with no count of drops has the reason in words, and no empty graph.

Example: `<ErrorsChart view={graph} />`
-->
<script lang="ts">
	import type { GraphView } from '#lib/api/types.ts';
	import TimeSeriesChart from './TimeSeriesChart.svelte';
	import { splitDrops } from './series.ts';

	interface Props {
		view: GraphView;
		height?: number;
		dropsHeight?: number;
	}

	const { view, height = 260, dropsHeight = 130 }: Props = $props();
	const parts = $derived(splitDrops(view));
</script>

<TimeSeriesChart view={parts.errors} {height} axis={view.series} />
{#if parts.drops}
	<div data-graph="drops">
		<h4>Dropped packets</h4>
		{#if parts.noDrops === null}
			<TimeSeriesChart view={parts.drops} height={dropsHeight} axis={view.series} />
		{:else}
			<p class="muted">No count in this window: {parts.noDrops}.</p>
		{/if}
	</div>
{/if}

<style>
	h4 {
		margin: 0.6rem 0 0;
		font-size: 0.95rem;
	}
	p {
		margin: 0.2rem 0;
		font-size: 0.85rem;
	}
</style>
