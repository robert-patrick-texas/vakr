<!--
@component
Draws a plot of latency by its look (Appendix E.63 #14 to #18).

A map with several collectors is one map for each, side by side. A ranking draws the first ones, and
the others after a button. A look that this release does not know says so.

Example: `<Drawing look="radar" rows={rows} {who} size={480} full … />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import type { DelayRow, Moves } from '#lib/api/types.ts';
	import Link from '#lib/components/Link.svelte';
	import DeviceName from '#lib/components/DeviceName.svelte';
	import { frameOf } from '#lib/dashboards/page-frame.ts';
	import { remembered } from '#lib/dashboards/page-memory.ts';
	import { siteTroubleQuery } from '#lib/query/reads-page.ts';
	import { groupsOf } from '#lib/query/recent-graphs.svelte.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import DotLines from './DotLines.svelte';
	import LatencyMap from './LatencyMap.svelte';
	import LossPlot from './LossPlot.svelte';
	import { collectorName } from '#lib/format/collector-name.ts';
	import Radar from './Radar.svelte';
	import RankedBars from './RankedBars.svelte';
	import RankedColumns from './RankedColumns.svelte';
	import { ranked, rankEnd, split, type Rank } from './ranks.ts';
	import UsualPlot from './UsualPlot.svelte';

	interface Props {
		look: string;
		rows: DelayRow[];
		who: string[];
		size: number;
		full: boolean;
		shadow: 'shadow' | 'trail' | 'off';
		moves: Moves;
		perSite: 'one' | 'two' | 'all';
		/** A map of one site alone. */
		alone: boolean;
	}

	const { look, rows, who, size, full, shadow, moves, perSite, alone }: Props = $props();
	/** What is drawn before a reader asks for all (E.63 #18). */
	const FIRST: Record<string, number> = { bars: 20, columns: 24, dots: 18 };
	const page = frameOf();
	const kiosk = inKiosk();
	const collectors = $derived(page().collectors);
	const order = $derived(collectors.map((c) => c.collector_id));
	const all = remembered('every', false);
	const every = $derived(all.value);
	const parts = $derived(split(ranked(rows, who, perSite === 'one')));
	const ranks = $derived(parts.ranked);
	/** Devices without a delay that are named before "and more". */
	const NAMED = 6;
	const most = $derived(full ? 24 : 12);
	const first = $derived(look === 'columns' ? most : (FIRST[look] ?? 0));
	const shown = $derived(every ? ranks : ranks.slice(0, first));
	/** Those with a wide spread are named, also where the first bars leave them out (E.63 #28). */
	const wide = $derived(ranks.slice(shown.length).filter((r) => r.wide));
	/** One device stands for a site, so the map asks how the others there are (E.63 #15). */
	const sites = createQuery(() => ({
		...siteTroubleQuery(page().moment),
		enabled: look === 'map' && perSite !== 'all' && !alone
	}));
</script>

{#snippet names(list: Rank[])}
	{#each list.slice(0, NAMED) as r, i (r.row.device_id)}{i > 0 ? ', ' : ''}{#if r.ofSite}<Link
				href={r.href}
			>
				{r.name}
			</Link>{:else}<DeviceName id={r.row.device_id} name={r.name} />{/if}{/each}{list.length >
	NAMED
		? ` and ${list.length - NAMED} more`
		: ''}
{/snippet}

{#if look === 'radar'}
	<Radar {rows} {who} {order} {size} {shadow} />
{:else if look === 'map'}
	<div class={['maps', { several: who.length > 1 }]}>
		{#each who as id (id)}
			{const place = $derived(order.indexOf(id))}
			{const from = $derived(collectorName(collectors[place] ?? { position: 'a collector' }))}
			<div>
				{#if who.length > 1}<h3>From {from}</h3>{/if}
				<LatencyMap
					{rows}
					collector={id}
					{place}
					{from}
					{size}
					{shadow}
					{alone}
					trouble={sites.data}
				/>
			</div>
		{/each}
	</div>
	{#if sites.data}
		<p class="muted">The numbers beside a site: its devices that need attention, of all it has.</p>
	{/if}
{:else if look === 'usual'}
	<UsualPlot {rows} {who} {order} {moves} />
{:else if look === 'delay_loss'}
	<LossPlot {rows} {who} {order} />
	<p class="muted">A square around a mark: the jitter, not the delay.</p>
{:else if look === 'bars'}
	<RankedBars ranks={shown} {who} {order} />
{:else if look === 'columns'}
	{#each groupsOf( shown.map((r) => r.row.device_id), most ) as ids, i (i)}
		<RankedColumns
			ranks={shown.slice(i * most, i * most + ids.length)}
			{who}
			{order}
			end={rankEnd(ranks)}
			width={full ? 1240 : 620}
			{most}
		/>
	{/each}
{:else if look === 'dots'}
	<DotLines ranks={shown} {who} {order} />
{:else}
	<p>This release cannot draw “{look}”.</p>
{/if}
{#if look in FIRST && parts.silent.length > 0}
	<p data-testid="no-delay">
		No delay to rank: {@render names(parts.silent)}.
	</p>
{/if}
{#if look in FIRST && wide.length > 0}
	<p data-testid="wide-below">
		A wide spread in the last 5 hours too: {@render names(wide)}.
	</p>
{/if}
{#if look in FIRST && ranks.length > first}
	<p class="muted">
		{every
			? `All ${ranks.length}.`
			: `The first ${first} of ${ranks.length}, the highest delay first.`}
		{#if !kiosk}
			<button type="button" aria-pressed={every} onclick={() => (all.value = !every)}>
				{every ? 'Show fewer' : 'Show all'}
			</button>
		{/if}
	</p>
{/if}

<style>
	.several {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(min(26rem, 100%), 1fr));
		gap: 0.6rem;
	}
	h3 {
		margin: 0;
		text-align: center;
	}
	p {
		margin: 0.2rem 0 0;
		font-size: 0.87rem;
	}
	button {
		margin-left: 0.4rem;
		padding: 0.1rem 0.6rem;
	}
</style>
