<!--
@component
The section "Interface graphs": a graph for each interface, all on one width and one time (Appendix
E.61 #9, E.63 #3; UI-010, UI-016).

Traffic, use of the capacity, packets, errors with the dropped packets under them, or the admin and the oper
state (#29). Each collector counts
the same traffic, so the section shows one position at a time. A graph is read when it comes near
the window.

Example: `<InterfaceGraphs {view} number={4} />`
-->
<script lang="ts">
	import type { InterfaceListRow, SectionView } from '#lib/api/types.ts';
	import Link from '#lib/components/Link.svelte';
	import PortLabel from '#lib/components/PortLabel.svelte';
	import { interfaceHref } from '#lib/links.ts';
	import { perRequest } from '#lib/query/reads-sections.ts';
	import { groupsOf } from '#lib/query/recent-graphs.svelte.ts';
	import CollectorSwitch from './CollectorSwitch.svelte';
	import Near from './Near.svelte';
	import { frameOf } from './page-frame.ts';
	import PortGraph from './PortGraph.svelte';
	import SectionPager from './SectionPager.svelte';
	import { SectionChoice } from './section-choice.svelte.ts';
	import { beside } from './section-tools.svelte.ts';
	import StateGraph from './StateGraph.svelte';
	import TrafficGraph from './TrafficGraph.svelte';
	import { DROPS, GRAPH_HEIGHT, POINTS } from './window.ts';

	interface Props {
		view: SectionView;
		number: number;
	}

	const { view, number }: Props = $props();
	const page = frameOf();
	const choice = new SectionChoice(
		() => view,
		() => number,
		true
	);
	const rows = $derived(choice.view.interfaces);
	const groups = $derived(
		groupsOf(
			rows.map((r) => r.ref.interface_id),
			perRequest(page().window)
		)
	);
	const height = $derived(GRAPH_HEIGHT[view.height]);
	/** The room of a graph that has more than its drawing, before it is made. */
	const rooms = $derived<Record<string, number>>({ errors: height + DROPS + 26, state: 190 });
	const points = $derived(POINTS[view.width]);
	const collector = $derived(choice.collector);
	// The device is in the page's own head, on a page for one device.
	const nameOf = (r: InterfaceListRow) =>
		page().device ? r.ref.name : `${r.ref.device} ${r.ref.name}`;
	const groupOf = (id: string) => groups.find((g) => g.includes(id)) ?? [id];
	beside(() => who);
</script>

{#snippet who()}
	<CollectorSwitch value={choice.who} mix={choice.own} onChoose={choice.choose} />
{/snippet}

{#each rows as r (r.ref.interface_id)}
	{const id = $derived(r.ref.interface_id)}
	<article class="one">
		<p class="about">
			<Link href={interfaceHref(id)}>
				{#if page().device}{r.ref.name}{:else}<PortLabel
						device={r.ref.device}
						port={r.ref.name}
					/>{/if}
			</Link>
			{#if r.ref.alias}<span class="muted">{r.ref.alias}</span>{/if}
		</p>
		<Near height={rooms[view.look] ?? height + 26}>
			{#if view.look === 'errors' || view.look === 'packets'}
				<PortGraph {id} kind={view.look} name={nameOf(r)} {collector} {points} {height} />
			{:else if view.look === 'state'}
				<StateGraph {id} name={nameOf(r)} {collector} />
			{:else}
				<TrafficGraph
					{id}
					group={groupOf(id)}
					name={view.look === 'use' ? 'Use' : 'Traffic'}
					subject={nameOf(r)}
					use={view.look === 'use'}
					{collector}
					{points}
					{height}
				/>
			{/if}
		</Near>
	</article>
{:else}
	<p class="muted">No interface to draw.</p>
{/each}
<SectionPager
	{choice}
	shown={rows.length}
	total={choice.view.total}
	first={view.interfaces.length}
	noun="interfaces"
/>

<style>
	.one {
		margin-bottom: 0.4rem;
	}
	.about {
		display: flex;
		gap: 0 0.8rem;
		margin: 0;
		font-size: 0.93rem;
	}
	.about span {
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
</style>
