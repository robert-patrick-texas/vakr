<!--
@component
One interface's traffic, or its use of the capacity, over the page's window (Appendix E.63 #3, #22;
UI-010, RATE-008).

Interfaces are read in groups: each graph names its group, and the graphs of one group share the
answer. Make it only while it is near the window (`Near`).

Example: `<TrafficGraph id="…" group={ids} name="core1 Gi0/0/1" use collector={null} … />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { legendLines } from '#lib/charts/legend-lines.ts';
	import TimeSeriesChart from '#lib/charts/TimeSeriesChart.svelte';
	import { useGraph } from '#lib/charts/use-graph.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { trafficsQuery } from '#lib/query/reads-sections.ts';
	import { completenessNotes, pageState } from '#lib/state/page-state.ts';
	import { frameOf } from './page-frame.ts';
	import { inWindow } from './window.ts';

	interface Props {
		/** Interface UUID. */
		id: string;
		/** The interfaces that are read with it, itself among them. */
		group: readonly string[];
		/** Names the graph in its heading. */
		name: string;
		/** Names the interface on the page's slider. */
		subject?: string;
		/** Draws the use in percent of the capacity, and not the rates. */
		use?: boolean;
		collector: string | null;
		points: number;
		height: number;
	}

	const { id, group, name, subject = '', use = false, collector, points, height }: Props = $props();
	/** What the key takes beyond one line: the drawing gives it up, so nothing under it moves (E.72). */
	let extra = $state(0);
	/** Of a drawing on a phone, where a key has several lines. */
	const LEAST = 80;
	const page = frameOf();
	const query = createQuery(() => ({
		...trafficsQuery(group, page().window, points, collector, id),
		select: (graphs) => {
			const found = graphs.find((g) => g.subject_id === id);
			if (!found) return null;
			return inWindow(use ? useGraph(found) : found, page());
		}
	}));
	const unit = $derived(query.data?.available ? `, ${query.data.unit.display}` : '');
	const shown = $derived(
		pageState(query, {
			isEmpty: (d) =>
				d === null ||
				(d.available && !d.series.some((s) => s.points.some((p) => p.value !== null))),
			partial: (d) => (d ? completenessNotes(d, 'graph') : [])
		})
	);
</script>

<section class="graph" data-graph={use ? 'use' : 'traffic'} data-interface={id}>
	<h3>{name}{unit}</h3>
	<PageStatus state={shown} label="Graph" emptyText="Not measured in this window.">
		{#snippet children(view)}
			{#if view?.available}
				<div {@attach legendLines((px) => (extra = px))}>
					<TimeSeriesChart
						{view}
						height={Math.max(height - extra, LEAST)}
						{name}
						{subject}
						showReferences={use}
					/>
				</div>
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
		max-width: 100%;
		height: 1.5rem;
		margin: 0;
		overflow: hidden;
		font-size: 0.95rem;
		line-height: 1.5rem;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
</style>
