<!--
@component
The states of one interface of a sum as a thin strip on the time axis of the graphs, with its name and its
words over it (UI-002, 12.5; Appendix E.80 #5).

The API keeps the last 7 days, so in a longer window the strip starts there, and its words say so. Make it
only while it is near the window (`Near`): it reads the timeline when it is made.

Example: `<PortStrip port={named} collector={null} patterns={id} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import PingRect from '#lib/charts/PingRect.svelte';
	import { LOSS_AXIS, stretchOf } from '#lib/charts/plot-area.ts';
	import { plotRoom } from '#lib/charts/plot-room.ts';
	import { PORT_LOOK, portStretches, stateWords } from '#lib/charts/port-states.ts';
	import { epoch } from '#lib/charts/series.ts';
	import TimeTrack from '#lib/charts/TimeTrack.svelte';
	import Link from '#lib/components/Link.svelte';
	import { interfaceHref } from '#lib/links.ts';
	import { stateQuery } from '#lib/query/reads-sections.ts';
	import { noteOf, pageState } from '#lib/state/page-state.ts';
	import { frameOf } from './page-frame.ts';
	import type { Named } from './sum-names.ts';
	import { isLong } from './window.ts';

	interface Props {
		port: Named;
		collector: string | null;
		/** The ID of the `StatePatterns` around it. */
		patterns: string;
	}

	const { port, collector, patterns }: Props = $props();
	const page = frameOf();
	const room = plotRoom();
	const query = createQuery(() => stateQuery(port.id, page().window, collector));
	const span = $derived<[number, number]>([epoch(page().window.start), epoch(page().window.end)]);
	const stretches = $derived(portStretches(query.data?.segments ?? [], query.data?.truncated));
	const words = $derived(
		noteOf(pageState(query), (d) => {
			if (!d.available) return `not available, ${d.reason ?? 'no telemetry'}`;
			const { zone, preset, window } = page();
			const [long, live] = [isLong(window), preset !== null];
			return stateWords(stretches, { zone, end: span[1], live, long, cut: d.truncated });
		})
	);
</script>

<div class="port" data-port-state={port.id}>
	<p>
		<Link href={interfaceHref(port.id)}><span title={port.whole}>{port.name}</span></Link>:
		<span class="muted">{words}</span>
	</p>
	<TimeTrack
		track="port"
		name=""
		{span}
		lossAxis={room() === LOSS_AXIS}
		words="State of {port.whole}: {words}"
	>
		{#each stretches as s (s.start)}
			{const place = $derived(stretchOf([s.start, s.end], span))}
			{#if place}<PingRect state={PORT_LOOK[s.state]} {...place} {patterns} />{/if}
		{/each}
	</TimeTrack>
</div>

<style>
	.port {
		margin-bottom: 0.2rem;
	}
	p {
		margin: 0;
		overflow: hidden;
		font-size: 0.87rem;
		line-height: 1.25rem;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
</style>
