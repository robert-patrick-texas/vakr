<!--
@component
One site (UI-009, 12.1; Appendix E.62 #8 to #14).

Its name with the worst state in words and one line of facts, then its WAN circuits, those that are down
first and then the fullest, each with its last 24 hours, and then its devices in two views. A site that
has no circuit or no polled device says so. Everybody who is signed in sees it.
-->
<script lang="ts">
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { sitesQuery } from '#lib/query/reads-catalog.ts';
	import { siteDevicesQuery } from '#lib/query/reads-sites.ts';
	import { wanQuery } from '#lib/query/reads.ts';
	import { RecentGraphs } from '#lib/query/recent-graphs.svelte.ts';
	import { WAN_SORT } from '#lib/state/filters.ts';
	import { completenessNotes, healthNotes, pageState } from '#lib/state/page-state.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import Places from '#lib/components/Places.svelte';
	import RecentGraph from '#lib/components/RecentGraph.svelte';
	import SiteDevices from '#lib/components/SiteDevices.svelte';
	import SiteHead from '#lib/components/SiteHead.svelte';
	import WanTable from '#lib/components/WanTable.svelte';

	const id = $derived((page.params['id'] ?? '').toLowerCase());
	const sites = createQuery(() => sitesQuery());
	const devices = createQuery(() => siteDevicesQuery(id));
	const wan = createQuery(() => wanQuery({ site: id, sort: WAN_SORT }));
	const graphs = new RecentGraphs(() => (wan.data?.rows ?? []).map((r) => r.ref.interface_id));
	const site = $derived(sites.data?.items.find((s) => s.id === id) ?? null);
	const found = $derived(pageState(sites, { isEmpty: () => site === null }));
	const listed = $derived(
		pageState(devices, {
			isEmpty: (d) => d.rows.length === 0,
			partial: (d) => [...healthNotes(d.health), ...completenessNotes(d, 'devices')]
		})
	);
	const circuits = $derived(
		pageState(wan, {
			isEmpty: (d) => d.rows.length === 0,
			partial: (d) =>
				d.telemetry.value === 'ok'
					? []
					: [`Current values unavailable: ${d.telemetry.reason ?? d.telemetry.text}.`]
		})
	);
</script>

{#snippet graph(row: InterfaceListRow)}<RecentGraph id={row.ref.interface_id} {graphs} />{/snippet}

<svelte:head><title>{site?.name ?? 'Site'} · vakr</title></svelte:head>

<PageStatus state={found} label="Site" emptyText="vakr has no such site.">
	{#if site}
		<Places site={site.name} region={site.region?.path ?? null} name={site.name} />
		<SiteHead {site} rows={devices.data?.rows} />
		<section aria-labelledby="wan-h">
			<h2 id="wan-h" class="sr-only">WAN circuits</h2>
			<PageStatus
				state={circuits}
				label="WAN circuits"
				emptyText="No WAN circuit is recorded for this site."
			>
				{#snippet children(d)}
					<WanTable rows={d.rows} position={d.position} sort={WAN_SORT} {graph} />
					{#if (d.page.total ?? 0) > d.rows.length}
						<p><a href="/wan?site={site.id}">All {d.page.total} WAN circuits</a></p>
					{/if}
				{/snippet}
			</PageStatus>
		</section>
		<section aria-label="Devices">
			<PageStatus state={listed} label="Devices" emptyText="No device names this site.">
				{#snippet children(d)}
					{#key site.id}<SiteDevices {site} answer={d} />{/key}
				{/snippet}
			</PageStatus>
		</section>
	{/if}
</PageStatus>
