<!--
@component
One interface's admin and oper state over the page's window (Appendix E.63 #29; UI-002, 12.5).

The timeline of the interface's own page, on the time axis of the other graphs. The API keeps the last 7
days of a window, so a longer one says so, and what came before is empty.

Example: `<StateGraph id="…" name="core1 Gi0/0/1" collector={null} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import StatusTimeline from '#lib/charts/StatusTimeline.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { stateQuery } from '#lib/query/reads-sections.ts';
	import { completenessNotes, pageState } from '#lib/state/page-state.ts';
	import { frameOf } from './page-frame.ts';
	import { inWindow, isLong } from './window.ts';

	interface Props {
		/** Interface UUID. */
		id: string;
		/** Names the interface on the page's slider. */
		name: string;
		collector: string | null;
	}

	const { id, name, collector }: Props = $props();
	const page = frameOf();
	const query = createQuery(() => ({
		...stateQuery(id, page().window, collector),
		select: (view) => inWindow(view, page())
	}));
	const shown = $derived(
		pageState(query, {
			isEmpty: (d) => d.available && d.segments.length === 0,
			partial: (d) => completenessNotes(d, 'state timeline')
		})
	);
</script>

<section class="graph" data-graph="state" data-interface={id}>
	<h3>State</h3>
	<PageStatus state={shown} label="State" emptyText="No samples in this window.">
		{#snippet children(view)}
			{#if view.available}
				{#if isLong(page().window) && view.notes.length === 0}
					<p class="muted">The last 7 days of the window.</p>
				{/if}
				<StatusTimeline {view} subject={name} />
				{#each view.notes as note (note)}<p class="muted">{note}</p>{/each}
			{/if}
		{/snippet}
	</PageStatus>
</section>

<style>
	.graph {
		min-width: 0;
	}
	h3 {
		height: 1.5rem;
		margin: 0;
		font-size: 0.95rem;
		line-height: 1.5rem;
	}
	p {
		margin: 0;
		font-size: 0.87rem;
	}
</style>
