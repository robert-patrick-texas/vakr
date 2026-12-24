<!--
@component
The four kinds that dashboards had first: pinned interfaces, interfaces and devices by filters, and
rankings (UI-004, DASH-T06; Appendix E.31).

Pinned interfaces show a table and, when the section asks for them, lazy graph cards for `cards`, the
rows that the page has room for (UI-016). Selections use the tables of the normal pages, say how many more
matched, and name their filters.

Example: `<ListSection {view} cards={rows} />`
-->
<script lang="ts">
	import type { InterfaceListRow, SectionView, WidgetView } from '#lib/api/types.ts';
	import DeviceTable from '#lib/components/DeviceTable.svelte';
	import GraphCards from '#lib/components/GraphCards.svelte';
	import InterfaceTable from '#lib/components/InterfaceTable.svelte';
	import RankingTables from '#lib/components/RankingTables.svelte';
	import { completenessNotes } from '#lib/state/page-state.ts';
	import { frameOf } from './page-frame.ts';
	import PinnedTable from './PinnedTable.svelte';

	interface Props {
		view: Exclude<WidgetView, SectionView>;
		cards: InterfaceListRow[];
	}

	const { view: w, cards }: Props = $props();
	const page = frameOf();
	/** The cards show the range that the reader chose. */
	const range = $derived(page().preset ? { range: page().preset ?? '24h' } : page().window);

	/**
	 * Say how many matches a selection did not show.
	 *
	 * @param more - Matches not shown.
	 * @param total - Matches in all.
	 * @returns A sentence.
	 */
	function moreNote(more: number, total: number): string {
		return `Showing ${total - more} of ${total}; ${more} more not shown.`;
	}
</script>

{#if w.kind === 'pinned_interfaces'}
	<PinnedTable title={w.title} entries={w.entries} />
	{#if cards.length > 0}<GraphCards rows={cards} {range} />{/if}
{:else if w.kind === 'interface_selection'}
	<p class="muted">Interfaces: {w.criteria.text}.</p>
	{#if w.rows.length === 0}
		<p>No interface matches.</p>
	{:else}
		<InterfaceTable rows={w.rows} caption={w.title} hideCaption showDevice compact />
	{/if}
	{#if w.more > 0}
		<p class="muted" data-testid="widget-more">{moreNote(w.more, w.total)}</p>
	{/if}
{:else if w.kind === 'device_selection'}
	<p class="muted">
		Devices: {w.criteria.text} · {w.counts.attention} attention, {w.counts.active} active,
		{w.counts.offline} offline.
	</p>
	{#if w.rows.length === 0}
		<p>No device matches.</p>
	{:else}
		<DeviceTable rows={w.rows} caption={w.title} compact />
	{/if}
	{#if w.more > 0}
		<p class="muted" data-testid="widget-more">{moreNote(w.more, w.total)}</p>
	{/if}
{:else if w.kind === 'ranking'}
	{const ranking = $derived(w.utilization ?? w.errors)}
	<p class="muted">Ranked among: {w.criteria.text}.</p>
	{#if ranking}
		{#each completenessNotes(ranking, 'ranking') as note (note)}<p class="muted">{note}</p>{/each}
	{/if}
	{#if w.utilization}
		<RankingTables kind="utilization" view={w.utilization} limit={w.utilization.rows.length} />
	{:else if w.errors}
		<RankingTables kind="errors" view={w.errors} limit={w.errors.rows.length} />
	{/if}
{/if}
