<!--
@component
The traffic of a sum in the drawing that the reader chose: one total, one interface on the other, or a graph
for each alone (UI-010, RATE-004; Appendix E.80 #1).

Each alone is the small graph that every custom page has, read from the answers that the sum has already:
no drawing asks again.

Example: `<CombinedTraffic drawing="stacked" {sum} {circuits} subject="Internet" … />`
-->
<script lang="ts">
	import { FLOW_WORDS, rateUnit, stackOf, type Circuit, type Flow } from '#lib/charts/bands.ts';
	import { epoch } from '#lib/charts/series.ts';
	import StackedBands from '#lib/charts/StackedBands.svelte';
	import type { SummedGraph } from '#lib/charts/sums.ts';
	import Near from './Near.svelte';
	import { frameOf } from './page-frame.ts';
	import type { SumRead } from './sum-read.svelte.ts';
	import SumGraph from './SumGraph.svelte';
	import TrafficGraph from './TrafficGraph.svelte';

	interface Props {
		drawing: 'total' | 'stacked' | 'alone';
		sum: SummedGraph;
		/** The interfaces of the sum. */
		circuits: Circuit[];
		read: SumRead;
		subject: string;
		points: number;
		collector: string | null;
		height: number;
	}

	const { drawing, sum, circuits, read, subject, points, collector, height }: Props = $props();
	const FLOWS: Flow[] = ['in', 'out'];
	const page = frameOf();
	const span = $derived<[number, number]>([epoch(page().window.start), epoch(page().window.end)]);
	const stacks = $derived(
		drawing === 'stacked'
			? FLOWS.map((flow) => ({ flow, stack: stackOf(circuits, flow, span) }))
			: []
	);
	/** Both directions have one scale, so their heights compare. */
	const top = $derived(Math.max(0, ...stacks.map((s) => s.stack.highest)));
	const groupOf = (id: string) => read.groups.find((g) => g.includes(id)) ?? [id];
</script>

{#if drawing === 'total'}
	<SumGraph kind="traffic" title="Traffic" view={sum} {subject} {height} />
{:else if drawing === 'stacked'}
	{#each stacks as { flow, stack } (flow)}
		<StackedBands
			{stack}
			name={FLOW_WORDS[flow]}
			{top}
			unit={rateUnit(top)}
			now={sum.generated_at}
			{span}
			zone={page().zone}
			{height}
		/>
	{/each}
{:else}
	<div class="each">
		{#each circuits as c (c.id)}
			<Near height={height + 26}>
				<TrafficGraph
					id={c.id}
					group={groupOf(c.id)}
					name={c.name}
					{subject}
					{collector}
					{points}
					{height}
				/>
			</Near>
		{/each}
	</div>
{/if}

<style>
	.each {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(min(30rem, 100%), 1fr));
		gap: 0 1rem;
	}
	.each > :global(div) {
		min-width: 0;
	}
</style>
