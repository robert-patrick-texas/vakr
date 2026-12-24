<!--
@component
One full graph of an interface (12.6, UI-002, UI-010; WEB-T04, WEB-T06; Appendix E.58 #10, #13).

It fetches the graph for the page's range and draws it on the page's plot area and
cursor. Its heading names the unit, and its legend the values. A graph the API
cannot compute (no telemetry, or utilization without a capacity) says why
instead of drawing nothing. Traffic graphs can show the capacity line, or one
for each direction when they differ (12.6). The errors graph says that dropped
packets are not counted, until the answer has them (E.58 #15).
`InterfaceNumbers` has the numbers of all graphs, once.

Example: `<GraphPanel interfaceId={id} kind="traffic" params={{ range: '24h' }} title="Traffic" />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import type { GraphKind, GraphView } from '#lib/api/types.ts';
	import { unitOf } from '#lib/charts/series.ts';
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
	}

	const { interfaceId, kind, params, title, height = 190 }: Props = $props();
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
		return [...new Set(view.series.map((s) => unitOf(s, view.unit).display))];
	});

	/**
	 * What the errors graph leaves out, and whether there is anything to see in it.
	 *
	 * @param view - The answer.
	 * @returns One or two sentences.
	 */
	function errorWords(view: GraphView): string {
		const values = view.series.flatMap((s) => s.points.map((p) => p.value));
		const known = values.filter((v) => v !== null);
		const drops = view.series.some((s) => s.metric.endsWith('_discards'));
		const quiet = known.length > 0 && known.every((v) => v === 0);
		return [
			quiet ? `No errors${drops ? ' and no drops' : ''} in the samples of this window.` : null,
			drops ? null : 'vakr counts errors here, not dropped packets.'
		]
			.filter(Boolean)
			.join(' ');
	}
</script>

<section class="graph" aria-labelledby="g-{kind}" data-graph={kind}>
	<h3 id="g-{kind}">{[title, ...units].join(', ')}</h3>
	<PageStatus state={shown} label={title} emptyText="No data in this window.">
		{#snippet children(view)}
			{#if view.available}
				<TimeSeriesChart {view} {height} showReferences={references} name={title} />
				{#if view.references.length > 0}
					<label class="refs">
						<input type="checkbox" bind:checked={references} /> Show
						{view.references.map((r) => r.label).join(' and ')}
					</label>
				{/if}
				{#if kind === 'errors'}
					<p class="muted refs" data-testid="errors-words">{errorWords(view)}</p>
				{/if}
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
