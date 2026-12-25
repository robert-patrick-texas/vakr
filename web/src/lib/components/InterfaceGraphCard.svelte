<!--
@component
One compact traffic graph card, for a device's interface graphs and a dashboard (UI-016, WEB-T11).

From the top: the name, which links to the full history; In, Out and Errors;
the description, at most two lines of it; the graph; its slider. `GraphCards`
lays the cards out, and gives each of these parts one height in a row of
cards, so that the graphs line up.

The card asks for its graph only once it scrolls into view (an
`IntersectionObserver`), with a small point cap (`CARD_POINTS`, E.31), so a
page of cards never issues one unbounded request for every interface. The
graph follows the same rules as the full one: gaps stay gaps, inbound is
solid and outbound dashed.

A graph that is not available says so in two words: the reason is in the title, and the page says it
once (E.59 #17).

The numbers are the latest reading. While the pointer is on the graph, or
the slider is in use, they are the values at that moment, which is named
under the slider. The card then asks for its error graph too, the first time.

Example: `<InterfaceGraphCard row={row} range={{ range: '24h' }} />`
-->
<script lang="ts">
	import { onMount } from 'svelte';
	import { createQuery } from '@tanstack/svelte-query';
	import type { GraphView, InterfaceListRow } from '#lib/api/types.ts';
	import { errorsAt, ratesAt } from '#lib/charts/point.ts';
	import TimeSeriesChart from '#lib/charts/TimeSeriesChart.svelte';
	import { onCustomPage } from '#lib/dashboards/page-frame.ts';
	import { markerWord } from '#lib/format/tiers.ts';
	import { interfaceHref } from '#lib/links.ts';
	import { graphGate } from '#lib/query/gate.ts';
	import {
		CARD_POINTS,
		interfaceGraphQuery,
		whenVisible,
		type GraphParams
	} from '#lib/query/reads-history.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import Link from './Link.svelte';
	import PageStatus from './PageStatus.svelte';
	import ReadingText from './ReadingText.svelte';

	interface Props {
		row: InterfaceListRow;
		range: GraphParams;
	}

	const { row, range }: Props = $props();
	/** On a custom page the one slider moves the mark of the cards too, and all requests take turns. */
	const joins = onCustomPage();
	let card: HTMLElement;
	let visible = $state(false);
	/** The moment the cursor is on, in Unix seconds; null shows the latest reading. */
	let at = $state<number | null>(null);
	let pointed = $state(false);

	onMount(() => whenVisible(card, () => (visible = true)));

	const bounded = $derived({ ...range, max_points: CARD_POINTS });
	const query = createQuery(() =>
		inTurn(interfaceGraphQuery(row.ref.interface_id, 'traffic', bounded, visible))
	);
	const errors = createQuery(() =>
		inTurn(interfaceGraphQuery(row.ref.interface_id, 'errors', bounded, pointed))
	);
	const shown = $derived(pageState(query));
	const now = $derived.by(() => {
		if (at === null || !query.data)
			return {
				in: row.current.in_rate,
				out: row.current.out_rate,
				errors: row.current.errors,
				errorsLabel: 'Errors'
			};
		return {
			...ratesAt(query.data.series, at),
			errors: errorsAt(errors.data, at),
			errorsLabel: 'Errors/s'
		};
	});

	/**
	 * Let a read wait for its turn on a custom page (E.63 #3).
	 *
	 * @param options - The read.
	 * @returns The same read, through the page's gate.
	 */
	function inTurn<Q extends { queryFn: () => Promise<GraphView> }>(options: Q): Q {
		if (!joins) return options;
		return { ...options, queryFn: () => graphGate.run(options.queryFn) };
	}

	/**
	 * Follow the cursor.
	 *
	 * @param moment - Unix seconds, or null when the cursor has left.
	 */
	function follow(moment: number | null): void {
		at = moment;
		if (moment !== null) pointed = true;
	}
</script>

<article class="card t-panel graph-card" bind:this={card} data-interface={row.ref.name}>
	<h3>
		<Link href={interfaceHref(row.ref.interface_id, range)}>{row.ref.name}</Link>
		{#each row.ref.markers as m (m)}<span class="tag t-badge">{markerWord(m)}</span>{/each}
	</h3>
	<p class="now" data-testid="figures">
		<span>In <ReadingText reading={now.in} compact /></span>
		<span>Out <ReadingText reading={now.out} compact /></span>
		<span>{now.errorsLabel} <ReadingText reading={now.errors} compact /></span>
	</p>
	<p class="muted alias" title={row.ref.alias || null}>{row.ref.alias}</p>
	<div class="graph">
		{#if visible}
			<PageStatus state={shown} label="Graph">
				{#snippet children(view)}
					{#if view.available}
						<TimeSeriesChart {view} height={120} compact {joins} onpoint={follow} />
					{:else}
						<p class="muted deferred" title={view.reason} data-state="partial">Not available</p>
					{/if}
				{/snippet}
			</PageStatus>
		{:else}
			<p class="muted deferred" data-state="deferred">The graph loads when this card is shown.</p>
		{/if}
	</div>
</article>

<style>
	/* The four parts stand on the rows of `GraphCards`, so each has one height along a row. */
	.graph-card {
		display: grid;
		grid-row: span 4;
		grid-template-rows: subgrid;
		grid-template-columns: minmax(0, 1fr);
		row-gap: 0.1rem;
	}
	.graph-card h3 {
		margin: 0;
		font-size: 0.95rem;
	}
	.alias,
	.now {
		margin: 0;
		font-size: 0.85rem;
	}
	.now {
		display: flex;
		flex-wrap: wrap;
		column-gap: 0.8rem;
	}
	.alias {
		align-self: start;
		display: -webkit-box;
		-webkit-box-orient: vertical;
		-webkit-line-clamp: 2;
		line-clamp: 2;
		overflow: hidden;
		overflow-wrap: anywhere;
	}
	.tag {
		font-size: 0.75rem;
		font-weight: 400;
		padding: 0 0.25rem;
		margin-left: 0.3rem;
	}
</style>
