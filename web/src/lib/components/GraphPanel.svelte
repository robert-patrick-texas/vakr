<!--
@component
One full graph of an interface (12.6, UI-002, UI-010; WEB-T04, WEB-T06; Appendix E.58 #10, #13).

It fetches the graph for the page's range and draws it on the page's plot area and
cursor. Its heading names the unit, and its legend the values. A graph the API
cannot compute (no telemetry, or utilization without a capacity) says why
instead of drawing nothing. Traffic graphs can show the capacity line, or one
for each direction when they differ (12.6). Traffic and use can show the 95th percentile of the
window, with its figures beside the box (E.72): the page holds that choice, so one box switches both
graphs. The dropped packets have a small graph
of their own under the errors (E.57 #14, E.58 #15).
`InterfaceNumbers` has the numbers of all graphs, once.

Example: `<GraphPanel interfaceId={id} kind="traffic" params={{ range: '24h' }} title="Traffic" />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import type { GraphKind, GraphView } from '#lib/api/types.ts';
	import ErrorsChart from '#lib/charts/ErrorsChart.svelte';
	import { legendLines } from '#lib/charts/legend-lines.ts';
	import { isPercentile, percentileText } from '#lib/charts/percentile.ts';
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
		/** Of the drawing; for the errors, of both graphs. */
		height?: number;
		/** Show the 95th percentile. */
		percentile?: boolean;
		/** Hears a person switch it. */
		onPercentile?: (show: boolean) => void;
	}

	const {
		interfaceId,
		kind,
		params,
		title,
		height = 190,
		percentile = false,
		onPercentile
	}: Props = $props();
	let references = $state(false);
	/** What the key takes beyond one line, which the drawing gives up: nothing under it moves. */
	let extra = $state(0);
	/** Of a drawing on a phone, where a key has several lines. */
	const LEAST = 100;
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
					<ErrorsChart {view} {height} wordsAbove />
				{:else}
					<div {@attach legendLines((px) => (extra = px))}>
						<TimeSeriesChart
							{view}
							height={Math.max(height - extra, LEAST)}
							showReferences={references}
							showPercentile={percentile}
							wordsAbove
							name={title}
						/>
					</div>
				{/if}
				{const capacity = $derived(view.references.filter((r) => !isPercentile(r.kind)))}
				{const figures = $derived(percentileText(view))}
				<div class="choices refs">
					{#if capacity.length > 0}
						<label>
							<input type="checkbox" bind:checked={references} /> Show
							{capacity.map((r) => r.label).join(' and ')}
						</label>
					{/if}
					{#if figures !== null && onPercentile}
						<span>
							<label>
								<input
									type="checkbox"
									checked={percentile}
									onchange={(e) => onPercentile(e.currentTarget.checked)}
								/> Show the 95th percentile
							</label>{#if percentile}: <span data-testid="percentile">{figures}</span>{/if}
						</span>
					{/if}
				</div>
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
	.choices {
		display: flex;
		flex-wrap: wrap;
		gap: 0 1.2rem;
	}
	.refs {
		margin: 0;
		font-size: 0.85rem;
	}
</style>
