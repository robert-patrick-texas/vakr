<!--
@component
One interface's packets over the page's window, or its errors with the dropped packets in a small graph
under them (Appendix E.57 #14, E.63 #3, #29; UI-002).

Make it only while it is near the window (`Near`).

Example: `<PortGraph id="…" kind="packets" name="Gi0/0/1" collector={null} points={150} height={110} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import ErrorsChart from '#lib/charts/ErrorsChart.svelte';
	import TimeSeriesChart from '#lib/charts/TimeSeriesChart.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { portQuery } from '#lib/query/reads-sections.ts';
	import { completenessNotes, pageState } from '#lib/state/page-state.ts';
	import { frameOf } from './page-frame.ts';
	import { inWindow } from './window.ts';

	interface Props {
		/** Interface UUID. */
		id: string;
		kind: 'packets' | 'errors';
		/** Names the interface on the page's slider. */
		name: string;
		collector: string | null;
		points: number;
		height: number;
	}

	const { id, kind, name, collector, points, height }: Props = $props();
	/** Room for the graph of the drops, under the errors. */
	const DROPS = 90;
	const TITLE = { packets: 'Packets', errors: 'Errors' };
	const page = frameOf();
	const query = createQuery(() => ({
		...portQuery(kind, id, page().window, points, collector),
		select: (view) => inWindow(view, page())
	}));
	const shown = $derived(
		pageState(query, {
			isEmpty: (d) => d.available && !d.series.some((s) => s.points.some((p) => p.value !== null)),
			partial: (d) => completenessNotes(d, 'graph')
		})
	);
	const unit = $derived(query.data?.available ? `, ${query.data.unit.display}` : '');
</script>

<section class="graph" data-graph={kind} data-interface={id}>
	<h3>{TITLE[kind]}{unit}</h3>
	<PageStatus state={shown} label="Graph" emptyText="Not measured in this window.">
		{#snippet children(view)}
			{#if view.available && kind === 'errors'}
				<ErrorsChart {view} height={height + DROPS} subject={name} />
			{:else if view.available}
				<TimeSeriesChart {view} {height} name={TITLE[kind]} subject={name} />
			{/if}
		{/snippet}
	</PageStatus>
</section>

<style>
	.graph {
		min-width: 0;
	}
	h3 {
		width: max-content;
		height: 1.5rem;
		margin: 0;
		font-size: 0.95rem;
		line-height: 1.5rem;
	}
</style>
