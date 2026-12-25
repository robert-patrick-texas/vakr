<!--
@component
The sections of the overview: counts by state, recent events, collectors and databases, and browse
(Appendix E.61 #4, E.63 #1; UI-008, OBS-003).

The counts are those of the chosen devices, from the page's own answer. The other three read the
overview's answer once for all of them.

Example: `<OverviewSection {view} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import type { SectionView } from '#lib/api/types.ts';
	import HealthPanel from '#lib/components/HealthPanel.svelte';
	import OverviewPanels from '#lib/components/OverviewPanels.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { overviewQuery } from '#lib/query/reads.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import { frameOf } from './page-frame.ts';

	interface Props {
		view: SectionView;
	}

	const { view }: Props = $props();
	/** The overview's own window; none of these sections shows a ranking. */
	const WINDOW = '15m';
	const NOTHING = { events: [], filters: { wan_circuits: 0, carriers: [], regions: [], sites: [], tags: [], groups: [] } }; // prettier-ignore
	/** The words of a section without a choice: its counts are those of the device list. */
	const EVERY = 'every device';
	const page = frameOf();
	const kiosk = inKiosk();
	const query = createQuery(() => ({
		...overviewQuery(WINDOW),
		enabled: view.kind !== 'counts'
	}));
	const shown = $derived(pageState(query));
</script>

{#if view.kind === 'counts'}
	{#if view.selection}<p class="muted">{view.selection.text}</p>{/if}
	{#if view.summary}
		<OverviewPanels
			overview={{ devices: view.summary, ...NOTHING }}
			zone={page().zone}
			only="counts"
			links={view.selection?.text === EVERY}
		/>
	{/if}
{:else}
	<PageStatus state={shown} label="Overview">
		{#snippet children(o)}
			{#if view.kind === 'health'}
				<HealthPanel health={o.health} />
			{:else if view.kind === 'events'}
				<OverviewPanels overview={o} zone={page().zone} only="events" />
			{:else if kiosk}
				<p class="muted">A wall display has no links to browse.</p>
			{:else}
				<OverviewPanels overview={o} zone={page().zone} only="browse" />
			{/if}
		{/snippet}
	</PageStatus>
{/if}
