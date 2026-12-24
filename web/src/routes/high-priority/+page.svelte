<!--
@component
High-priority interfaces: every interface marked High priority (UI-008, META-011, E.42).

Paged by the API, refreshed every 30 s, with current values from the local
collector unless another position is chosen. Each row has a compact graph of
its last 24 hours (DASH-001), read a group of rows at a time once the row is on
screen (E.52).
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { highPriorityQuery } from '#lib/query/reads.ts';
	import { RecentGraphs } from '#lib/query/recent-graphs.svelte.ts';
	import { CursorTrail } from '#lib/state/cursors.svelte.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import { leavesTrail, type TrailRow } from '#lib/state/trail.ts';
	import InterfaceTable from '#lib/components/InterfaceTable.svelte';
	import RecentGraph from '#lib/components/RecentGraph.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import Pager from '#lib/components/Pager.svelte';

	const trail = new CursorTrail();
	const query = createQuery(() => highPriorityQuery(trail.cursor, 100));
	const graphs = new RecentGraphs(() => (query.data?.rows ?? []).map((r) => r.ref.interface_id));
	const shown = $derived(
		pageState(query, {
			isEmpty: (d) => d.rows.length === 0,
			partial: (d) =>
				d.telemetry.value === 'ok'
					? []
					: [`Current values unavailable: ${d.telemetry.reason ?? d.telemetry.text}.`]
		})
	);
</script>

{#snippet graph(row: InterfaceListRow)}<RecentGraph id={row.ref.interface_id} {graphs} />{/snippet}

<svelte:head><title>High-priority interfaces · vakr</title></svelte:head>

<h1>High-priority interfaces</h1>
<PageStatus
	state={shown}
	label="High-priority interfaces"
	emptyText="No interface is marked High priority."
>
	{#snippet children(d)}
		<div
			{@attach leavesTrail('interface', () => ({
				label: 'High-priority interfaces',
				href: '/high-priority',
				rows: d.rows.map((r): TrailRow => [r.ref.interface_id, `${r.ref.device} ${r.ref.name}`])
			}))}
		>
			<InterfaceTable
				caption="High-priority interfaces"
				hideCaption
				rows={d.rows}
				showDevice
				keep={{ from: '/high-priority' }}
				{graph}
			/>
		</div>
		<Pager
			page={d.page}
			shown={d.rows.length}
			pageNumber={trail.number}
			noun="interfaces"
			onNext={trail.next}
			onPrevious={trail.previous}
			onFirst={trail.reset}
		/>
	{/snippet}
</PageStatus>
