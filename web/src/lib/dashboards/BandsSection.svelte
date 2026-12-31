<!--
@component
The section "Stacked bands": what one to four circuits carry together, and the volume of each in
the window (Appendix E.63 #23, #24; E.60 #13; the owner, 2026-12-24).

Inbound, outbound, both together, or three graphs on one scale. The lines above them say which circuit the
sum lacks, and when (`SumNotes`). The table has the octets that the
counters grew by, the share of each circuit, and the time that was not measured.

Example: `<BandsSection {view} number={0} />`
-->
<script lang="ts">
	import type { SectionView } from '#lib/api/types.ts';
	import { FLOW_WORDS, rateUnit, stackOf, type Flow } from '#lib/charts/bands.ts';
	import StackedBands from '#lib/charts/StackedBands.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { noteNames } from '#lib/plots/plot-names.svelte.ts';
	import BandsVolume from './BandsVolume.svelte';
	import CollectorSwitch from './CollectorSwitch.svelte';
	import KeepRoom from './KeepRoom.svelte';
	import { frameOf } from './page-frame.ts';
	import { roomOf } from './rooms.ts';
	import { SectionChoice } from './section-choice.svelte.ts';
	import { beside } from './section-tools.svelte.ts';
	import { sumNames } from './sum-names.ts';
	import { SumRead } from './sum-read.svelte.ts';
	import SumNotes from './SumNotes.svelte';
	import { GRAPH_HEIGHT, POINTS } from './window.ts';

	interface Props {
		view: SectionView;
		number: number;
	}

	const { view, number }: Props = $props();
	const FLOWS: Record<string, Flow[]> = {
		inbound: ['in'],
		outbound: ['out'],
		together: ['both'],
		three: ['in', 'out', 'both']
	};
	const page = frameOf();
	const choice = new SectionChoice(
		() => view,
		() => number
	);
	const rows = $derived(view.interfaces);
	const ids = $derived(rows.map((r) => r.ref.interface_id));
	noteNames(() => rows.map((r) => r.ref.device));
	const collector = $derived(choice.who[0] ?? null);
	/** The graphs of one window: the last ones of this range stay until every request has its answer. */
	const read = new SumRead(() => ({
		kind: 'traffic',
		ids,
		points: POINTS[view.width],
		collector,
		drawn: true
	}));
	const names = $derived(sumNames(rows));
	const circuits = $derived(
		names.map((n) => ({ ...n, view: read.views.find((v) => v.subject_id === n.id) }))
	);
	const stacks = $derived(
		(FLOWS[view.look] ?? ['in']).map((flow) => ({ flow, stack: stackOf(circuits, flow) }))
	);
	const top = $derived(Math.max(0, ...stacks.map((s) => s.stack.highest)));
	const span = $derived(
		[page().window.start, page().window.end].map((t) => Date.parse(t) / 1000) as [number, number]
	);
	const sums = $derived(stacks.flatMap(({ stack }) => stack.total ?? []));
	const measured = $derived(stacks.some(({ stack }) => stack.circuits.length > 0));
	beside(() => who);
</script>

{#snippet who()}
	<CollectorSwitch value={choice.who} onChoose={choice.choose} />
{/snippet}

{#if rows.length === 0}
	<p class="muted">No circuit to draw.</p>
{:else}
	<KeepRoom loading={read.state.kind === 'loading'} guess={roomOf(view)}>
		<PageStatus state={read.state} label="Traffic">
			<SumNotes {sums} interfaces={circuits} />
			{#if measured}
				{#each stacks as { flow, stack } (flow)}
					<StackedBands
						{stack}
						name={FLOW_WORDS[flow]}
						{top}
						unit={rateUnit(top)}
						now={read.views[0]?.generated_at ?? page().moment}
						{span}
						zone={page().zone}
						height={GRAPH_HEIGHT[view.height]}
					/>
				{/each}
			{/if}
		</PageStatus>
	</KeepRoom>
	<BandsVolume circuits={names} {collector} />
{/if}
