<!--
@component
The sections that are a table: interfaces, WAN circuits, High priority, and what needs attention
(Appendix E.61 #4, #13; UI-004, UI-006, UI-008, DASH-002).

The rows come with the page's answer, in the order of their own page, and are drawn by that page's own
table. The next rows are read alone. What needs attention is the list by name of the overview.

Example: `<TableSection {view} number={1} />`
-->
<script lang="ts">
	import { page as here } from '$app/state';
	import type { SectionView } from '#lib/api/types.ts';
	import InterfaceTable from '#lib/components/InterfaceTable.svelte';
	import TroubleNames from '#lib/components/TroubleNames.svelte';
	import WanTable from '#lib/components/WanTable.svelte';
	import { STRIPS_PER_REQUEST } from '#lib/query/reads-sites.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import { frameOf } from './page-frame.ts';
	import SectionPager from './SectionPager.svelte';
	import { SectionChoice } from './section-choice.svelte.ts';

	interface Props {
		view: SectionView;
		number: number;
	}

	const { view, number }: Props = $props();
	const page = frameOf();
	const choice = new SectionChoice(
		() => view,
		() => number
	);
	const now = $derived(choice.view);
	const kiosk = inKiosk();
</script>

{#if view.selection}<p class="muted">{view.selection.text}</p>{/if}
{#if view.kind === 'attention'}
	<TroubleNames
		view={{ sites: view.selection?.board ?? [], generated_at: page().moment }}
		first={Math.max(Math.min(view.device_rows.length, kiosk ? Infinity : STRIPS_PER_REQUEST), 1)}
		brief={view.width === 'half'}
		from={{ label: view.title, href: `${here.url.pathname}${here.url.search}` }}
	/>
{:else if now.interfaces.length === 0}
	<p>No interface matches.</p>
{:else if view.kind === 'wan_circuits'}
	<WanTable rows={now.interfaces} position={page().position} hideCaption />
{:else}
	<InterfaceTable
		rows={now.interfaces}
		caption={view.title}
		hideCaption
		compact
		showDevice={page().device === null}
	/>
{/if}
{#if view.kind !== 'attention'}
	<SectionPager
		{choice}
		shown={now.interfaces.length}
		total={now.total}
		first={view.interfaces.length}
		noun="interfaces"
	/>
{/if}

<style>
	p {
		margin: 0 0 0.3rem;
		font-size: 0.87rem;
	}
</style>
