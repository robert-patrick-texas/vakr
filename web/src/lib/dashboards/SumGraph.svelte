<!--
@component
One graph of a sum: its heading with the unit, and the drawing that the graph of one interface has
(UI-002, UI-010; Appendix E.80 #1).

Example: `<SumGraph kind="packets" title="Packets" view={sum} subject="Internet" height={170} />`
-->
<script lang="ts" module>
	/** The graphs of a sum. */
	export type SumKind = 'traffic' | 'use' | 'packets' | 'errors';
	/** Room for the graph of the drops, under the errors. */
	export const DROPS = 90;
</script>

<script lang="ts">
	import type { GraphView } from '#lib/api/types.ts';
	import ErrorsChart from '#lib/charts/ErrorsChart.svelte';
	import { legendLines } from '#lib/charts/legend-lines.ts';
	import { isMeasured } from '#lib/charts/sum-steps.ts';
	import TimeSeriesChart from '#lib/charts/TimeSeriesChart.svelte';

	interface Props {
		kind: SumKind;
		title: string;
		view: GraphView;
		/** Names the sum on the page's slider. */
		subject: string;
		/** Of the drawing; the errors have the room of their drops beside it. */
		height: number;
	}

	const { kind, title, view, subject, height }: Props = $props();
	/** What the key takes beyond one line: the drawing gives it up, so nothing under it moves (E.72). */
	let extra = $state(0);
	/** Of a drawing on a phone, where a key has several lines. */
	const LEAST = 80;
	const measured = $derived(isMeasured(view));
</script>

<section class="graph" data-graph={kind}>
	<h3>{title}{measured ? `, ${view.unit.display}` : ''}</h3>
	{#if !measured}
		<p class="muted">
			{view.reason ? `Not available: ${view.reason}` : 'Not measured in this window'}.
		</p>
	{:else if kind === 'errors'}
		<ErrorsChart {view} height={height + DROPS} {subject} />
	{:else}
		<div {@attach legendLines((px) => (extra = px))}>
			<TimeSeriesChart
				{view}
				height={Math.max(height - extra, LEAST)}
				name={title}
				{subject}
				showReferences={kind === 'use'}
			/>
		</div>
	{/if}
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
	p {
		margin: 0;
	}
</style>
