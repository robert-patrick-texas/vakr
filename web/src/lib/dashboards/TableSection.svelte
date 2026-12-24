<!--
@component
The sections that are a table: interfaces, WAN circuits, High priority, and what needs attention
(Appendix E.61 #4, #13; UI-004, UI-006, UI-008, DASH-002).

The rows come with the page's answer, in the order of their own page, and are drawn by that page's own
table. The next rows are read alone.

Example: `<TableSection {view} number={1} />`
-->
<script lang="ts">
	import type { SectionView } from '#lib/api/types.ts';
	import DeviceTable from '#lib/components/DeviceTable.svelte';
	import InterfaceTable from '#lib/components/InterfaceTable.svelte';
	import WanTable from '#lib/components/WanTable.svelte';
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
	const devices = $derived(view.kind === 'attention');
	const now = $derived(choice.view);
	const many = (v: SectionView) => (v.kind === 'attention' ? v.device_rows : v.interfaces).length;
</script>

{#if view.selection}<p class="muted">{view.selection.text}</p>{/if}
{#if many(now) === 0}
	<p>{devices ? 'No device needs attention.' : 'No interface matches.'}</p>
{:else if devices}
	<DeviceTable rows={now.device_rows} caption={view.title} hideCaption compact />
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
<SectionPager
	{choice}
	shown={many(now)}
	total={now.total}
	first={many(view)}
	noun={devices ? 'devices' : 'interfaces'}
/>

<style>
	p {
		margin: 0 0 0.3rem;
		font-size: 0.87rem;
	}
</style>
