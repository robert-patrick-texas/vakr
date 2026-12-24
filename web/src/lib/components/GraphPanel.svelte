<!--
@component
One full graph of an interface (12.6, UI-002, UI-010; WEB-T04, WEB-T06; Appendix E.58 #10, #13).

It fetches the graph for the page's range and draws it on the page's plot area and
cursor. Its heading names the unit, and its legend the values. A graph the API
cannot compute (no telemetry, or utilization without a capacity) says why
instead of drawing nothing. Traffic graphs can show the capacity line, or one
for each direction when they differ (12.6). The dropped packets have a small graph
of their own under the errors (E.57 #14, E.58 #15).
`InterfaceNumbers` has the numbers of all graphs, once.

Example: `<GraphPanel interfaceId={id} kind="traffic" params={{ range: '24h' }} title="Traffic" />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import type { GraphKind, GraphView } from '#lib/api/types.ts';
	import ErrorsChart from '#lib/charts/ErrorsChart.svelte';
	import { splitDrops, unitOf } from '#lib/charts/series.ts';
	import TimeSeriesChart from '#lib/charts/TimeSeriesChart.svelte';
	import { interfaceGraphQuery, type GraphParams } from '#lib/query/reads-history.ts';
	import { completenessNotes, pageState } from '#lib/state/page-state.ts';
	import PageStatus from './PageStatus.svelte';

	interface Props {
		interfaceId: string;
		kind: GraphKind;
		params: GraphParams;
		title: string;
		height?: number;
		/** The height of the graph of dropped packets, under the errors. */
		dropsHeight?: number;
	}

	const { interfaceId, kind, params, title, height = 190, dropsHeight }: Props = $props();
	let references = $state(false);
	const query = createQuery(() => interfaceGraphQuery(interfaceId, kind, params));
	const shown = $derived(
		pageState(query, {
			isEmpty: (d) => d.available && d.series.length === 0,
			partial: (d) => completenessNotes(d, `${kind} graph`)
		})
	);
	const units = $derived.by(() => {
		const view = query.data;
		if (!view?.available) return [];
		// The dropped packets have a heading of their own.
		const { series } = kind === 'errors' ? splitDrops(view).errors : view;
		return [...new Set(series.map((s) => unitOf(s, view.unit).display))];
	});

	/**
	 * Say that there is nothing to see in the errors graph, where that is so.
	 *
	 * @param view - The answer.
	 * @returns One sentence; null when a value is above 0, or when nothing was measured.
	 */
	function quietWords(view: GraphView): string | null {
		const { errors, drops } = splitDrops(view);
		const quiet = [errors, drops].map((v) => {
			const known = (v?.series ?? []).flatMap((s) => s.points.flatMap((p) => p.value ?? []));
			return known.length > 0 && known.every((value) => value === 0);
		});
		if (!quiet[0]) return null;
		return `No errors${quiet[1] ? ' and no drops' : ''} in the samples of this window.`;
	}
</script>

<section class="graph" aria-labelledby="g-{kind}" data-graph={kind}>
	<h3 id="g-{kind}">{[title, ...units].join(', ')}</h3>
	<PageStatus state={shown} label={title} emptyText="No data in this window.">
		{#snippet children(view)}
			{#if view.available}
				{#if kind === 'errors'}
					<ErrorsChart {view} {height} {dropsHeight} />
				{:else}
					<TimeSeriesChart {view} {height} showReferences={references} name={title} />
				{/if}
				{#if view.references.length > 0}
					<label class="refs">
						<input type="checkbox" bind:checked={references} /> Show
						{view.references.map((r) => r.label).join(' and ')}
					</label>
				{/if}
				{const quiet = $derived(kind === 'errors' ? quietWords(view) : null)}
				{#if quiet}<p class="muted refs" data-testid="errors-words">{quiet}</p>{/if}
			{/if}
		{/snippet}
	</PageStatus>
</section>

<style>
	.graph {
		min-width: 0;
		margin-bottom: 0.5rem;
	}
	h3 {
		width: max-content;
		height: 1.5rem;
		margin: 0;
		line-height: 1.5rem;
	}
	.refs {
		margin: 0;
		font-size: 0.85rem;
	}
</style>
