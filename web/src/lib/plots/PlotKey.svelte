<!--
@component
What the shapes of a plot mean (Appendix E.63 #19; WEB-T09).

Example: `<PlotKey {collectors} {who} states={['trouble', 'none']} />`
-->
<script lang="ts">
	import type { DelayCollector } from '#lib/api/types.ts';
	import { collectorName } from '#lib/format/collector-name.ts';
	import { STATE_WORDS, WIDE, type MarkState } from './marks.ts';
	import Shape from './Shape.svelte';

	interface Props {
		/** Every collector, in the order that gives the shapes. */
		collectors: DelayCollector[];
		/** Those that are drawn. */
		who: string[];
		/** The states that occur, besides a device that answers. */
		states: readonly MarkState[];
		/** The plot draws no marks for a device that is well, such as bars. */
		bars?: boolean;
	}

	const { collectors, who, states, bars = false }: Props = $props();
	const shown = $derived(
		(['trouble', 'none', 'apart'] as const).filter((s) => states.includes(s) && !bars)
	);
</script>

<ul class="key">
	{#each collectors as c, i (c.collector_id)}
		{#if who.includes(c.collector_id)}
			<li>
				<svg width="14" height="14" aria-hidden="true">
					<Shape state="well" collector={i} x={7} y={7} />
				</svg>
				from {collectorName(c)}
			</li>
		{/if}
	{/each}
	{#each shown as state (state)}
		<li>
			<svg width="14" height="14" aria-hidden="true">
				<Shape {state} collector={0} x={7} y={7} />
			</svg>
			{STATE_WORDS[state]}
		</li>
	{/each}
	{#if bars}
		<li>Amber, ▲: far from usual</li>
		<li>Bracket, {WIDE}: wide spread in the last 5 hours</li>
		<li>Thick mark: usual</li>
		<li>Thin line: lowest to highest of 24 h</li>
	{/if}
</ul>

<style>
	.key {
		display: flex;
		flex-wrap: wrap;
		gap: 0.1rem 1rem;
		margin: 0.3rem 0 0;
		padding: 0;
		list-style: none;
		color: var(--ink-secondary);
		font-size: 0.85rem;
	}
	li {
		display: inline-flex;
		gap: 0.3rem;
		align-items: center;
	}
</style>
