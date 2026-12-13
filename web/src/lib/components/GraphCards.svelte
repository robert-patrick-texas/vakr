<!--
@component
Interface graph cards side by side, lined up along each row (UI-016, WEB-T11).

A card has four parts: its name, its numbers, its description, and its graph
with the slider. The parts of the cards in one row share their heights, so a
long description moves no graph out of line. The master time zone is named
once above the cards, not in each (TIME-003, ADR-039).

Example: `<GraphCards rows={page.rows} range={{ range: '24h' }} />`
-->
<script lang="ts">
	import { masterZone } from '#lib/api/session.svelte.ts';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { zoneLabel } from '#lib/format/time.ts';
	import type { GraphParams } from '#lib/query/reads-history.ts';
	import InterfaceGraphCard from './InterfaceGraphCard.svelte';

	interface Props {
		rows: InterfaceListRow[];
		range: GraphParams;
	}

	const { rows, range }: Props = $props();
</script>

<p class="muted zone" data-testid="zone">{zoneLabel(masterZone())}</p>
<div class="cards">
	{#each rows as row (row.ref.interface_id)}
		<InterfaceGraphCard {row} {range} />
	{/each}
</div>

<style>
	.zone {
		font-size: 0.85rem;
		margin: 0.5rem 0 0.3rem;
	}
	.cards {
		display: grid;
		gap: var(--gap);
		grid-template-columns: repeat(auto-fill, minmax(min(22rem, 100%), 1fr));
	}
</style>
