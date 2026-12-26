<!--
@component
A device's ping strips and its delay graph (12.4, 12.6, ICMP-009, MPOS-008, WEB-T05; Appendix
E.58 #4 to #7).

One strip and one graph or line for each collector, never merged. A collector with no
reading in the window has one line of words, and no empty graph. `DelayNumbers`
has the numbers, the notes and the exports of the same answer, once.

Example: `<ReachabilitySection deviceId={id} params={{ range: '24h' }} drawing="range" />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import DelayShades from '#lib/charts/DelayShades.svelte';
	import { hasReading } from '#lib/charts/latency.ts';
	import LatencyChart from '#lib/charts/LatencyChart.svelte';
	import PingStrips from '#lib/charts/PingStrips.svelte';
	import SmokeGraphs from '#lib/charts/SmokeGraphs.svelte';
	import { knownZone } from '#lib/format/time.ts';
	import { reachabilityQuery, type GraphParams } from '#lib/query/reads-history.ts';
	import { completenessNotes, pageState } from '#lib/state/page-state.ts';
	import PageStatus from './PageStatus.svelte';

	interface Props {
		deviceId: string;
		params: GraphParams;
		/** The smoke (`range`, the name that browsers keep), the median alone, or steps of colour. */
		drawing: 'range' | 'line' | 'colour';
		/** Since when the device is down (UTC), as the page says it. */
		down?: string | null | undefined;
	}

	const { deviceId, params, drawing, down = null }: Props = $props();
	/** Height of the smoke, and what each collector after the first adds: the first window has room for two (E.58 #2). */
	const SMOKE = 200;
	const MORE = 40;
	const query = createQuery(() => reachabilityQuery(deviceId, params));
	const shown = $derived(
		pageState(query, {
			isEmpty: (d) => d.available && !d.positions.some(hasReading),
			partial: (d) => completenessNotes(d, 'latency graph')
		})
	);
</script>

<PageStatus
	state={shown}
	label="Reachability"
	emptyText="No collector has latency data in this window."
>
	{#snippet children(view)}
		{const measured = $derived(view.positions.filter(hasReading))}
		{const zone = $derived(knownZone(view.window.timezone) ? view.window.timezone : 'UTC')}
		{const shared = $derived({
			positions: measured,
			rtt: view.rtt_unit,
			window: view.window,
			now: view.generated_at
		})}
		{#if measured.length > 0}
			<PingStrips {view} {zone} {down} />
			<section class="delay" aria-labelledby="delay-h" data-graph="delay">
				<h3 id="delay-h">Delay, {view.rtt_unit.display}</h3>
				{#if drawing === 'colour'}
					<DelayShades {...shared} />
				{:else if drawing === 'range'}
					<SmokeGraphs {...shared} height={SMOKE + MORE * (measured.length - 1)} />
				{:else}
					<LatencyChart {...shared} />
				{/if}
			</section>
		{/if}
	{/snippet}
</PageStatus>

<style>
	.delay {
		margin-top: 0.3rem;
	}
	h3 {
		width: max-content;
		height: 1.5rem;
		margin: 0;
		line-height: 1.5rem;
	}
</style>
