<!--
@component
What a section of a custom page shows, by its kind (ADR-041; Appendix E.61 #4, E.63 #1).

Each kind is drawn by the component of the standard page that has it. The notes of the answer always
stand on top: they say why a section is empty, or what it leaves out. A kind that this release does not know
says so. The code of the three kinds that draw several subjects in one graph loads when a section of its kind
is drawn, so no other page weighs more for them (E.82). What is about one device is made anew for another one, so no open
box and no typed text goes along (#8).

Example: `<SectionBody {view} number={0} cards={[]} />`
-->
<script lang="ts">
	import type { Component } from 'svelte';
	import type { InterfaceListRow, SectionView, WidgetView } from '#lib/api/types.ts';
	import { setHalfWidth } from '#lib/state/half-width.ts';
	import DeviceSection from './DeviceSection.svelte';
	import InterfaceGraphs from './InterfaceGraphs.svelte';
	import { kindName } from './kinds.ts';
	import ListSection from './ListSection.svelte';
	import OverviewSection from './OverviewSection.svelte';
	import { frameOf } from './page-frame.ts';
	import PingSection from './PingSection.svelte';
	import PlotSection from './PlotSection.svelte';
	import { roomOf } from './rooms.ts';
	import SiteFacts from './SiteFacts.svelte';
	import SiteGraphs from './SiteGraphs.svelte';
	import TableSection from './TableSection.svelte';

	interface Props {
		view: WidgetView;
		/** Its place on the page, from 0. */
		number: number;
		/** The pinned interfaces that get a graph card (UI-016). */
		cards: InterfaceListRow[];
	}

	const { view, number, cards }: Props = $props();
	const FIRST = ['pinned_interfaces', 'interface_selection', 'device_selection', 'ranking'];
	type Drawing = Component<{ view: SectionView; number: number }>;
	/** Kinds with a chunk of their own. */
	const APART: Record<string, () => Promise<{ default: Drawing }>> = {
		bands: () => import('./BandsSection.svelte'),
		combined: () => import('./CombinedSection.svelte'),
		group_delay: () => import('./DelayGroupSection.svelte')
	};
	const page = frameOf();
	// The grid makes the body anew when the width changes.
	// svelte-ignore state_referenced_locally
	setHalfWidth(view.width === 'half');
	const device = $derived(page().device?.device_id ?? null);
	const first = $derived(FIRST.includes(view.kind));
	/** The same function after a refresh: with another one the section would be made anew. */
	const load = $derived(APART[view.kind]);
</script>

{#snippet noDevice()}<p class="muted">Choose a device at the top of the page.</p>{/snippet}

{#snippet section(w: SectionView)}
	{#each w.notes as note (note)}
		<p class="notice t-message t-attention" role="note" data-testid="section-note">{note}.</p>
	{/each}
	{#if w.kind === 'note'}
		<p class="note">{w.text}</p>
	{:else if w.kind === 'devices'}
		<PlotSection view={w} {number} />
	{:else if w.kind === 'site_graphs'}
		<SiteGraphs view={w} {number} />
	{:else if load}
		{#await load()}
			<!-- With the room that the page kept for it, or a reader far down is thrown up. -->
			<div style:min-height="{roomOf(w)}px">
				<p class="muted" data-state="loading">Loading…</p>
			</div>
		{:then { default: Section }}
			<Section view={w} {number} />
		{:catch}
			<p data-state="failed">Load failed: this section. Load the page again.</p>
		{/await}
	{:else if w.kind === 'interface_graphs'}
		<InterfaceGraphs view={w} {number} />
	{:else if ['interface_table', 'attention', 'wan_circuits', 'high_priority'].includes(w.kind)}
		<TableSection view={w} {number} />
	{:else if ['counts', 'events', 'health', 'browse'].includes(w.kind)}
		<OverviewSection view={w} />
	{:else if w.kind === 'site_facts'}
		{#if w.site}<SiteFacts id={w.site.site_id} name={w.site.name} />{/if}
	{:else if ['ping_strips', 'delay_graph', 'ping_graph', 'graph_numbers'].includes(w.kind)}
		{#if device}
			{#key device}<PingSection view={w} {number} deviceId={device} />{/key}
		{:else}{@render noDevice()}{/if}
	{:else if w.kind === 'head' || w.kind === 'key_figures' || w.kind === 'facts' || w.kind === 'hardware' || w.kind === 'discovery'}
		{#if device}
			{#key device}<DeviceSection kind={w.kind} deviceId={device} />{/key}
		{:else}{@render noDevice()}{/if}
	{:else}
		<p data-testid="unknown-kind">This release does not know the section “{kindName(w.kind)}”.</p>
	{/if}
{/snippet}

{#if first}
	<ListSection view={view as Exclude<WidgetView, SectionView>} {cards} />
{:else}
	{@render section(view as SectionView)}
{/if}

<style>
	/* A person's own words, with the lines and tabs that they typed. */
	.note {
		margin: 0;
		white-space: pre-wrap;
		overflow-wrap: anywhere;
	}
</style>
