<!--
@component
The section "A graph for each site", the site with the worst device first (Appendix E.61 #11,
E.63 #2, #3, #22; UI-004, MPOS-008).

The sites stand in two columns while the section has the full width. A site is read and drawn when it
comes near the window, a few sites in one request, and taken away when it is far.

Example: `<SiteGraphs {view} number={0} />`
-->
<script lang="ts">
	import type { SectionView } from '#lib/api/types.ts';
	import { GRAPHS_PER_REQUEST } from '#lib/query/reads-history.ts';
	import { perRequest } from '#lib/query/reads-sections.ts';
	import { groupsOf } from '#lib/query/recent-graphs.svelte.ts';
	import CollectorSwitch from './CollectorSwitch.svelte';
	import Near from './Near.svelte';
	import { frameOf } from './page-frame.ts';
	import SectionPager from './SectionPager.svelte';
	import { SectionChoice } from './section-choice.svelte.ts';
	import SiteGraph from './SiteGraph.svelte';
	import { GRAPH_HEIGHT, POINTS } from './window.ts';

	interface Props {
		view: SectionView;
		number: number;
	}

	const { view, number }: Props = $props();
	/** What a graph has around its drawing: its heading. */
	const HEAD = 26;
	const page = frameOf();
	const choice = new SectionChoice(
		() => view,
		() => number
	);
	const wan = $derived(view.look === 'ping_wan');
	const height = $derived(GRAPH_HEIGHT[view.height]);
	const sites = $derived(choice.view.sites);
	const size = $derived(perRequest(page().window));
	const pings = $derived(
		groupsOf(
			sites.map((s) => s.device.device_id),
			size
		)
	);
	/** The circuits of the sites of one group are read together, too. */
	const circuits = $derived(
		pings.map((_, g) =>
			groupsOf(
				sites
					.slice(g * size, (g + 1) * size)
					.flatMap((s) => s.circuits.map((r) => r.ref.interface_id)),
				size === 1 ? 1 : GRAPHS_PER_REQUEST
			)
		)
	);
	/** The room of a site before it is drawn. */
	const room = $derived((many: number) => 34 + (height + HEAD) * choice.who.length + (wan ? Math.max(1, many) * (height + 2 * HEAD) : 0)); // prettier-ignore
</script>

<div class="line">
	<span class="muted">The worst first. Every graph has the same width and the same time.</span>
	<span class="end"><CollectorSwitch value={choice.who} together onChoose={choice.choose} /></span>
</div>
<div class={['sites', { full: view.width === 'full' }]}>
	{#each sites as site, i (site.site_id ?? 'none')}
		{const g = $derived(Math.floor(i / size))}
		<Near height={room(site.circuits.length)}>
			<SiteGraph
				{site}
				who={choice.who}
				pings={pings[g] ?? []}
				circuits={circuits[g] ?? []}
				{wan}
				points={POINTS.half}
				{height}
			/>
		</Near>
	{:else}
		<p class="muted">No site to draw.</p>
	{/each}
</div>
<SectionPager
	{choice}
	shown={sites.length}
	total={choice.view.total}
	first={view.sites.length}
	noun="sites"
/>

<style>
	.line {
		display: flex;
		flex-wrap: wrap;
		gap: 0.2rem 0.8rem;
		align-items: center;
		margin-bottom: 0.3rem;
		font-size: 0.87rem;
	}
	.end {
		margin-left: auto;
	}
	.sites {
		display: grid;
		grid-template-columns: minmax(0, 1fr);
		gap: 0.6rem;
	}
	@media (min-width: 60rem) {
		.full {
			grid-template-columns: repeat(2, minmax(0, 1fr));
		}
	}
</style>
