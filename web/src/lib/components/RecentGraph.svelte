<!--
@component
The compact recent graph of one list row (DASH-001): the last 24 hours of traffic, drawn by
the chart of the graph cards (UI-016) with no axes, slider, or legend.

The row tells `RecentGraphs` once it comes near the screen, even when a narrow screen
has scrolled this column out of the table's box. The graph arrives with its group's
request. Until then, and when there is no graph, the cell says why in a few words: not
loaded yet, loading, the load failed, the interface is gone, the graph is not available,
or there is no data. Why a graph is not available is in the title, and the notice over the
list says it once for all (E.59 #17). A gap is a break in the line, never 0 (UI-010). The chart's text
alternative names the span, the last values and when, and the points with no data. The
chart's code (uPlot) loads with the first graph, so the rows never wait for it.

Example: `<RecentGraph id={row.ref.interface_id} graphs={graphs} />`
-->
<script lang="ts">
	import { onMount } from 'svelte';
	import type { RecentGraphs } from '#lib/query/recent-graphs.svelte.ts';
	import { whenVisible } from '#lib/query/reads-history.ts';

	interface Props {
		/** The row's interface UUID. */
		id: string;
		graphs: RecentGraphs;
	}

	const { id, graphs }: Props = $props();
	let cell: HTMLElement;
	const shown = $derived(graphs.of(id));

	// The row, not the cell: on a narrow screen the column may be scrolled out of its box.
	onMount(() => whenVisible(cell.closest('tr') ?? cell, () => graphs.show(id)));
</script>

<div class="recent" bind:this={cell} data-recent={shown.kind}>
	{#if shown.kind === 'ready'}
		{#await import('#lib/charts/TimeSeriesChart.svelte') then { default: Chart }}
			<Chart view={shown.view} height={32} spark />
		{:catch}
			<span data-state="failed">Load failed: the chart</span>
		{/await}
		{#if shown.stale}<span class="muted">Stale</span>{/if}
	{:else if shown.kind === 'unavailable'}
		<span class="muted" title={shown.text}>Not available</span>
	{:else if shown.kind === 'empty'}
		<span class="muted">No data</span>
	{:else if shown.kind === 'failed'}
		<span data-state="failed">Load failed: {shown.text}</span>
	{:else if shown.kind === 'missing'}
		<span class="muted">No such interface</span>
	{:else if shown.kind === 'loading'}
		<span class="muted" data-state="loading">Loading…</span>
	{:else}
		<span class="muted" data-state="deferred">Loads when shown</span>
	{/if}
</div>

<style>
	.recent {
		width: 8rem;
		font-size: 0.8em;
	}
</style>
