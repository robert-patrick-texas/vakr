<!--
@component
The section "Stacked bands": what one to four circuits carry together, and the volume of each in
the window (Appendix E.63 #23, #24; E.60 #13; the owner, 2026-12-24).

Inbound, outbound, both together, or three graphs on one scale. The table has the octets that the
counters grew by, the share of each circuit, and the time that was not measured.

Example: `<BandsSection {view} number={0} />`
-->
<script lang="ts">
	import { createQueries } from '@tanstack/svelte-query';
	import type { GraphView, InterfaceListRow, SectionView } from '#lib/api/types.ts';
	import { FLOW_WORDS, gapWords, rateUnit, stackOf, type Flow } from '#lib/charts/bands.ts';
	import { isMeasured } from '#lib/charts/sum-steps.ts';
	import StackedBands from '#lib/charts/StackedBands.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { noteNames, plotName } from '#lib/plots/plot-names.svelte.ts';
	import { keepEach } from '#lib/query/keep.ts';
	import { perRequest, trafficsQuery } from '#lib/query/reads-sections.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import { groupsOf } from '#lib/query/recent-graphs.svelte.ts';
	import BandsVolume from './BandsVolume.svelte';
	import CollectorSwitch from './CollectorSwitch.svelte';
	import { frameOf } from './page-frame.ts';
	import { SectionChoice } from './section-choice.svelte.ts';
	import { beside } from './section-tools.svelte.ts';
	import { GRAPH_HEIGHT, isCounted, POINTS } from './window.ts';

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
	const read = createQueries(() => ({
		queries: groupsOf(ids, perRequest(page().window)).map((g) =>
			trafficsQuery(g, page().window, POINTS[view.width], collector)
		)
	}));
	const one = $derived(read[0]);
	const keep = keepEach<GraphView>((view) => view.subject_id);
	/** A circuit keeps its own last graph of this collector until the new one is there. */
	const views = $derived(
		keep(
			collector ?? '',
			ids,
			read.flatMap((q) => q.data ?? []),
			read.some((q) => q.isPending || q.isError)
		)
	);
	const shown = $derived(
		pageState({
			data: read.every((q) => q.data) || views.length === ids.length ? views : undefined,
			error: read.find((q) => q.error)?.error ?? null,
			isPending: read.some((q) => q.isPending),
			dataUpdatedAt: one?.dataUpdatedAt ?? 0
		})
	);

	/**
	 * Name a circuit so that no two of a stack read the same.
	 *
	 * @param r - Its row.
	 * @param whole - With the whole name of the device, for its title and for a screen reader.
	 * @returns The carrier with its circuit ID, else the interface.
	 */
	function nameOf(r: InterfaceListRow, whole = false): string {
		const circuit = [r.ref.carrier, r.ref.carrier_circuit_id].filter(Boolean).join(' ');
		const device = whole ? r.ref.device : plotName(r.ref.device);
		return circuit || `${device} ${r.ref.name}`;
	}

	const circuits = $derived(
		rows.map((r) => ({
			id: r.ref.interface_id,
			name: nameOf(r),
			whole: nameOf(r, true),
			view: views.find((v) => v.subject_id === r.ref.interface_id)
		}))
	);
	const stacks = $derived(
		(FLOWS[view.look] ?? ['in']).map((flow) => ({ flow, stack: stackOf(circuits, flow, span) }))
	);
	const top = $derived(Math.max(0, ...stacks.map((s) => s.stack.highest)));
	const span = $derived(
		[page().window.start, page().window.end].map((t) => Date.parse(t) / 1000) as [number, number]
	);
	/** Of the last graph: with three of them it has both directions, and so every gap. */
	const gaps = $derived.by(() => {
		const last = stacks.at(-1);
		return last ? gapWords(last.stack, page().zone, span[1]) : '';
	});
	const missing = $derived(circuits.filter((c) => !isMeasured(c.view)).map((c) => c.name));
	beside(() => who);
</script>

{#snippet who()}
	<CollectorSwitch value={choice.who} onChoose={choice.choose} />
{/snippet}

{#if rows.length === 0}
	<p class="muted">No circuit to draw.</p>
{:else}
	<PageStatus state={shown} label="Traffic">
		{#if missing.length > 0}
			<p class="notice t-message t-attention" role="note">
				Not measured in this window, so not in the sum: {missing.join(', ')}.
			</p>
		{/if}
		{#if gaps}
			<p class="muted whose" data-testid="whose-gaps">
				Grey: no sum, because a circuit was not measured. {gaps}.
			</p>
		{/if}
		{#if missing.length < circuits.length}
			{#each stacks as { flow, stack } (flow)}
				<StackedBands
					{stack}
					name={FLOW_WORDS[flow]}
					{top}
					unit={rateUnit(top)}
					now={views[0]?.generated_at ?? page().moment}
					{span}
					zone={page().zone}
					height={GRAPH_HEIGHT[view.height]}
				/>
			{/each}
		{/if}
	</PageStatus>
	{#if isCounted(page().window)}
		<BandsVolume
			circuits={circuits.map(({ id, name, whole }) => ({ id, name, whole }))}
			{collector}
		/>
	{:else}
		<p class="muted">The volume is counted for at most 90 days.</p>
	{/if}
{/if}

<style>
	.whose {
		margin: 0 0 0.3rem;
		font-size: 0.87rem;
	}
</style>
