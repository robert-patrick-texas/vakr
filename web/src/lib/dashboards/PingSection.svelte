<!--
@component
The sections with the ping of the page's device: strips, delay graph, ping graph, and the numbers of the graphs
(Appendix E.61 #4, E.63 #1, #14, #21; ICMP-009, MPOS-008, UI-010).

The strips, the delay graph and the numbers are the device page's own components. Every section of
the page that shows the same window reads one answer. The collectors are drawn apart.

Example: `<PingSection {view} number={2} deviceId={device.device_id} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import type { SectionView } from '#lib/api/types.ts';
	import DelayShades from '#lib/charts/DelayShades.svelte';
	import { hasReading } from '#lib/charts/latency.ts';
	import LatencyChart from '#lib/charts/LatencyChart.svelte';
	import PingGraph from '#lib/charts/PingGraph.svelte';
	import PingStrips from '#lib/charts/PingStrips.svelte';
	import SmokeGraphs from '#lib/charts/SmokeGraphs.svelte';
	import DelayNumbers from '#lib/components/DelayNumbers.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { FULL_POINTS } from '#lib/query/reads-history.ts';
	import { pingsOfDevice } from '#lib/query/reads-sections.ts';
	import { completenessNotes, pageState } from '#lib/state/page-state.ts';
	import CollectorSwitch from './CollectorSwitch.svelte';
	import { frameOf } from './page-frame.ts';
	import { notPolledBy } from './not-polled.ts';
	import { SectionChoice } from './section-choice.svelte.ts';
	import { beside } from './section-tools.svelte.ts';
	import { GRAPH_HEIGHT, inWindow } from './window.ts';

	interface Props {
		view: SectionView;
		number: number;
		deviceId: string;
	}

	const { view, number, deviceId }: Props = $props();
	const page = frameOf();
	const choice = new SectionChoice(
		() => view,
		() => number
	);
	const query = createQuery(() => pingsOfDevice(deviceId, page().window, FULL_POINTS));
	const shown = $derived(
		pageState(query, {
			isEmpty: (d) => d.available && !d.positions.some(hasReading),
			partial: (d) => completenessNotes(d, 'latency graph')
		})
	);
	const height = $derived(GRAPH_HEIGHT[view.height]);
	const notPolled = (who: string[]) => notPolledBy(page().collectors, who);
	beside(() => who);
</script>

{#snippet who()}
	<CollectorSwitch value={choice.who} together onChoose={choice.choose} />
{/snippet}

<PageStatus
	state={shown}
	label="Reachability"
	emptyText="No collector has latency data in this window."
>
	{#snippet children(answer)}
		{const all = $derived(inWindow(answer, page()))}
		{const mine = $derived(all.positions.filter((p) => choice.who.includes(p.collector_id)))}
		{const measured = $derived(mine.filter(hasReading))}
		{#if view.kind === 'graph_numbers'}
			<DelayNumbers
				{deviceId}
				params={{ ...page().window, max_points: FULL_POINTS }}
				who={choice.who}
				closed
			/>
		{:else if view.kind === 'ping_strips'}
			<PingStrips view={{ ...all, positions: mine }} zone={page().zone} />
		{:else if measured.length === 0}
			<p class="muted">
				{mine.length > 0 ? 'Not measured in this window.' : notPolled(choice.who)}
			</p>
		{:else if view.kind === 'ping_graph'}
			{#each measured as p (p.collector_id)}
				<PingGraph
					position={p}
					rtt={all.rtt_unit}
					window={all.window}
					now={all.generated_at}
					name="Ping from {p.position}"
					{height}
				/>
			{/each}
		{:else}
			<section class="delay" aria-label="Delay" data-graph="delay">
				<h3>Delay, {all.rtt_unit.display}</h3>
				{#if view.look === 'color'}
					<DelayShades
						positions={measured}
						rtt={all.rtt_unit}
						window={all.window}
						now={all.generated_at}
					/>
				{:else if view.look === 'range'}
					<SmokeGraphs
						positions={measured}
						rtt={all.rtt_unit}
						window={all.window}
						now={all.generated_at}
						height={height * measured.length}
					/>
				{:else}
					<LatencyChart
						positions={measured}
						rtt={all.rtt_unit}
						window={all.window}
						now={all.generated_at}
						{height}
					/>
				{/if}
			</section>
		{/if}
	{/snippet}
</PageStatus>

<style>
	h3 {
		width: max-content;
		height: 1.5rem;
		margin: 0;
		line-height: 1.5rem;
	}
</style>
