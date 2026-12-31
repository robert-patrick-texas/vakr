<!--
@component
The section "Delay of a group": the delay of up to eight devices in one graph, a line for each, with
their ping strips under it (Appendix E.79; UI-004, UI-010, ICMP-009, MPOS-008).

One collector is drawn at a time, and nothing is a mean of devices. A selection of more devices has parts of
eight, and a line says how many are left out. The answer has every collector, so another one costs no
request.

Example: `<DelayGroupSection {view} number={0} />`
-->
<script lang="ts">
	import { createQueries } from '@tanstack/svelte-query';
	import type { LatencyView, SectionView } from '#lib/api/types.ts';
	import { groupDelay } from '#lib/charts/group-delay.ts';
	import GroupDelayGraph from '#lib/charts/GroupDelayGraph.svelte';
	import GroupStrips from '#lib/charts/GroupStrips.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { noteNames, plotName } from '#lib/plots/plot-names.svelte.ts';
	import { keepEach } from '#lib/query/keep.ts';
	import { perRequest, pingsQuery } from '#lib/query/reads-sections.ts';
	import { groupsOf } from '#lib/query/recent-graphs.svelte.ts';
	import { completenessNotes, pageState } from '#lib/state/page-state.ts';
	import CollectorSwitch from './CollectorSwitch.svelte';
	import { frameOf } from './page-frame.ts';
	import { sameScale } from './same-scale.svelte.ts';
	import { SectionChoice } from './section-choice.svelte.ts';
	import SectionPager from './SectionPager.svelte';
	import { beside } from './section-tools.svelte.ts';
	import { GRAPH_HEIGHT, inWindow, POINTS } from './window.ts';

	interface Props {
		view: SectionView;
		/** Its place on the page, from 0. */
		number: number;
	}

	const { view, number }: Props = $props();
	/** Devices of one graph (`MAX_GROUP` of the API). */
	const MOST = 8;
	/** Most room of a name in the key, in pixels: about 28 letters. */
	const NAME = 190;
	const page = frameOf();
	const scale = sameScale();
	const choice = new SectionChoice(
		() => view,
		() => number
	);
	const devices = $derived(choice.view.selection?.devices ?? []);
	const total = $derived(choice.view.selection?.total ?? 0);
	const ids = $derived(devices.map((d) => d.device_id));
	noteNames(() => devices.map((d) => d.name));
	const read = createQueries(() => ({
		queries: groupsOf(ids, perRequest(page().window)).map((group) =>
			pingsQuery(group, page().window, POINTS[view.width])
		)
	}));
	const keep = keepEach<LatencyView>((one) => one.device_id);
	/** A device keeps its own last answer until the new one is there. */
	const views = $derived(
		keep(
			'',
			ids,
			read.flatMap((q) => q.data ?? []),
			read.some((q) => q.isPending || q.isError)
		)
	);
	const shown = $derived(
		pageState(
			{
				data: read.every((q) => q.data) || views.length === ids.length ? views : undefined,
				error: read.find((q) => q.error)?.error ?? null,
				isPending: read.some((q) => q.isPending),
				dataUpdatedAt: read[0]?.dataUpdatedAt ?? 0
			},
			{
				isEmpty: (all) => all.length === 0,
				partial: (all) => all.flatMap((one) => completenessNotes(one, 'graph'))
			}
		)
	);
	const collector = $derived(choice.who[0]);
	const answer = $derived(views[0] ? inWindow(views[0], page()) : null);
	/** Those whose telemetry could be read: of the others nothing is known, and a note says why. */
	const members = $derived(
		devices.flatMap(({ device_id: id, name: whole }) => {
			const one = views.find((v) => v.device_id === id);
			const position = one?.positions.find((p) => p.collector_id === collector);
			if (one && !one.available) return [];
			return [{ id, whole, name: plotName(whole, NAME), position }];
		})
	);
	const group = $derived(answer && groupDelay(members, answer.rtt_unit, answer.window));
	const silent = $derived(members.filter((m) => !group?.lines.some((l) => l.id === m.id)));
	$effect(() => {
		if (group) scale?.note(number, group.highest);
	});
	beside(() => who);
</script>

{#snippet who()}
	<CollectorSwitch value={choice.who} onChoose={choice.choose} />
{/snippet}

{#if devices.length === 0}
	<p class="muted">No device to draw.</p>
{:else}
	{#if total > devices.length}
		<p class="muted rest" data-testid="left-out">
			{total - devices.length} of {total} devices are not in this graph.
		</p>
	{/if}
	<PageStatus state={shown} label="Delay" emptyText="Not measured in this window.">
		{#if answer && group && members.length > 0}
			{#if group.lines.length > 0}
				<GroupDelayGraph
					{group}
					rtt={answer.rtt_unit}
					window={answer.window}
					now={answer.generated_at}
					name={view.title}
					top={scale?.top ?? null}
					height={GRAPH_HEIGHT[view.height]}
				/>
			{/if}
			<GroupStrips {group} {silent} window={answer.window} zone={page().zone} />
		{/if}
	</PageStatus>
	<SectionPager {choice} shown={devices.length} {total} first={MOST} noun="devices" />
{/if}

<style>
	.rest {
		margin: 0 0 0.3rem;
		font-size: 0.87rem;
	}
</style>
