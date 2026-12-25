<!--
@component
WAN circuits with carrier, carrier circuit ID, capacity, and current use (DASH-002, UI-008).

A circuit that is down and carried traffic lately comes first, then the fullest, by the higher of
in and out, unless another sort is chosen (E.59 #8). Paged by the API (500 per page), filterable by region, site, tag, group, and carrier,
and refreshed every 30 s. Each row has a compact graph of its last 24 hours, read a group
of rows at a time once the row is on screen (DASH-001, E.52).
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { filterOptions } from '#lib/query/options.svelte.ts';
	import { wanQuery, type InterfaceQuery } from '#lib/query/reads.ts';
	import { RecentGraphs } from '#lib/query/recent-graphs.svelte.ts';
	import { readInterfaceFilters, toQuery, WAN_SORT } from '#lib/state/filters.ts';
	import { CursorTrail } from '#lib/state/cursors.svelte.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import { leavesTrail, type TrailRow } from '#lib/state/trail.ts';
	import AddressNotice from '#lib/components/AddressNotice.svelte';
	import InterfaceFilters from '#lib/components/InterfaceFilters.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import Pager from '#lib/components/Pager.svelte';
	import RecentGraph from '#lib/components/RecentGraph.svelte';
	import WanTable from '#lib/components/WanTable.svelte';

	const options = filterOptions();
	const trail = new CursorTrail();
	const filters = $derived(readInterfaceFilters(page.url.searchParams, WAN_SORT));
	const request = $derived({
		sort: filters.sort,
		region: filters.region,
		site: filters.site,
		tag: filters.tag,
		group: filters.group,
		carrier: filters.carrier,
		interest: filters.interest,
		lifecycle: filters.lifecycle,
		include_retired: filters.include_retired,
		collector: filters.collector
	});
	const filtered = $derived(
		(['region', 'site', 'tag', 'group', 'carrier', 'interest', 'lifecycle'] as const).some(
			(name) => request[name]
		)
	);
	const query = createQuery(() => wanQuery({ ...request, cursor: trail.cursor }));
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

	/**
	 * Write filters or an order to the URL, and start again at the first page.
	 *
	 * @param next - The filters and the order; what a circuit list does not take is left out.
	 */
	function apply(next: InterfaceQuery): void {
		trail.reset();
		const shared = Object.keys(request) as (keyof typeof request)[];
		const q = toQuery(Object.fromEntries(shared.map((name) => [name, next[name]])), WAN_SORT);
		void goto(`/wan${q ? `?${q}` : ''}`, { replace: true, reset: false });
	}
</script>

{#snippet graph(row: InterfaceListRow)}<RecentGraph id={row.ref.interface_id} {graphs} />{/snippet}

<svelte:head><title>WAN circuits · vakr</title></svelte:head>

<div class="row head">
	<h1>WAN circuits</h1>
	{#if query.data}<span class="muted">
			Current values from position {query.data.position}.
		</span>{/if}
</div>
<AddressNotice read={request} />
<InterfaceFilters {filters} options={options.value} ranking circuits onChange={apply} />
<PageStatus
	state={shown}
	label="WAN circuits"
	emptyText={filtered
		? 'No WAN circuit matches these filters.'
		: 'No interface is marked as a WAN circuit.'}
>
	{#snippet children(d)}
		<div
			{@attach leavesTrail('interface', () => ({
				label: 'WAN circuits',
				href: `/wan${page.url.search}`,
				rows: d.rows.map((r): TrailRow => [r.ref.interface_id, `${r.ref.device} ${r.ref.name}`])
			}))}
		>
			<WanTable
				rows={d.rows}
				position={d.position}
				hideCaption
				sort={filters.sort}
				onSort={(sort) => apply({ ...filters, sort: sort as InterfaceQuery['sort'] })}
				{graph}
			/>
		</div>
		<Pager
			page={d.page}
			shown={d.rows.length}
			pageNumber={trail.number}
			noun="circuits"
			onNext={trail.next}
			onPrevious={trail.previous}
			onFirst={trail.reset}
		/>
	{/snippet}
</PageStatus>

<style>
	.head {
		margin-bottom: 0.4rem;
	}
	h1 {
		margin: 0;
	}
</style>
