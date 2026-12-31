<!--
@component
The device list (12.3, UI-005, UI-009, WEB-T01).

Default order is the 7.7 order: Attention, then Active, then
Offline/Retired. Filters, sort, page size, and density live in the URL; a
change starts again at the first page. "Show hardware" adds the maker's one name (E.76), the PID and
serial number that each device reports, and the model that vakr recognizes, off at first
(`columns=hardware`, E.46 #67, E.49 #1). Browsing by region, site, tag, group, carrier, admin state, or model (`model=`, a
link in the Model column, E.49 #2) is the same list with that filter (UI-009), named at the
top. `/devices?hid=`, the address that hirdir links to, opens the device with that key
(META-016). The list refreshes every 30 s in place. Operators and
admins can select devices, on any page, and set their state at once (ADR-040); admins
can also move them to a site or retire them (E.37). The panel shows from the first tick
(E.59 #11) and then stays, so it says what a change did when that change empties the list
(E.55 #16). With
hirdir as the inventory source, it adds the devices; those take a state, but a move or a
retirement is hirdir's (META-020).
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import { holdInPlace } from '#lib/a11y/hold.ts';
	import { canSetState, isAdmin } from '#lib/api/session.svelte.ts';
	import type { DeviceRow } from '#lib/api/types.ts';
	import AddedThere from '#lib/inventory/AddedThere.svelte';
	import BulkDevices from '#lib/inventory/BulkDevices.svelte';
	import { inventorySource } from '#lib/inventory/source.ts';
	import { devicesQuery, type DeviceQuery } from '#lib/query/reads.ts';
	import { filterOptions } from '#lib/query/options.svelte.ts';
	import { readDeviceFilters, toQuery } from '#lib/state/filters.ts';
	import { CursorTrail } from '#lib/state/cursors.svelte.ts';
	import { healthNotes, completenessNotes, pageState } from '#lib/state/page-state.ts';
	import { leavesTrail, type TrailRow } from '#lib/state/trail.ts';
	import AddressNotice from '#lib/components/AddressNotice.svelte';
	import DeviceFilters from '#lib/components/DeviceFilters.svelte';
	import DeviceTable from '#lib/components/DeviceTable.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import Pager from '#lib/components/Pager.svelte';

	const options = filterOptions();
	const trail = new CursorTrail();
	const filters = $derived(readDeviceFilters(page.url.searchParams));
	const compact = $derived(page.url.searchParams.get('density') === 'compact');
	const hardware = $derived(page.url.searchParams.get('columns') === 'hardware');
	const key = $derived(toQuery(filters, 'status'));
	let lastKey = '';

	$effect(() => {
		// A different filter set starts at the first page.
		if (key !== lastKey) {
			lastKey = key;
			trail.reset();
		}
	});

	const query = createQuery(() => devicesQuery({ ...filters, cursor: trail.cursor }));
	const isEmpty = (d: { rows: unknown[] }) => d.rows.length === 0;
	$effect(() => trail.leaveEmpty(query, isEmpty));
	const shown = $derived(
		pageState(query, {
			isEmpty,
			partial: (d) => [...healthNotes(d.health), ...completenessNotes(d, 'device list')]
		})
	);
	$effect(() => {
		// A key names one device, so its page is the answer; without one the list says so.
		const found = filters.hid && !query.isPlaceholderData ? query.data?.rows : undefined;
		const [only, another] = found ?? [];
		if (only && !another) void goto(`/devices/${only.device_id}`, { replace: true });
	});
	// Every row of a model's list names the model; with none, the key does.
	const modelName = $derived(query.data?.rows[0]?.observed_model?.text);
	const browsing = $derived(
		[
			['region', options.value.regions],
			['site', options.value.sites],
			['tag', options.value.tags],
			['group', options.value.groups],
			['collector', options.value.collectors]
		]
			.map(([name, list]) => {
				const id = filters[name as 'site'];
				const found = (list as { id: string; name: string }[]).find((x) => x.id === id);
				return id ? `${name} ${found?.name ?? id}` : null;
			})
			.concat(filters.carrier ? [`carrier ${filters.carrier}`] : [])
			.concat(filters.operator ? [`operator ${filters.operator}`] : [])
			.concat(filters.hid ? [`hirdir key ${filters.hid}`] : [])
			.concat(filters.model ? [`model ${modelName ?? filters.model}`] : [])
			.concat(filters.admin_state ? [`admin state ${filters.admin_state}`] : [])
			.filter((x): x is string => x !== null)
	);

	const rows = $derived(query.data?.rows ?? []);
	let selected = $state<string[]>([]);
	/** Whether a row was ever selected: from then on the panel stays (E.55 #16). */
	let used = $state(false);
	const labels: Record<string, string> = {};

	/**
	 * Select or unselect rows. The panel that the first tick opens moves no row away.
	 *
	 * @param some - The rows.
	 * @param on - Selected or not.
	 * @param box - The box that changed: a browser may give a clicked box no focus.
	 */
	function select(some: DeviceRow[], on: boolean, box: HTMLInputElement): void {
		for (const row of some) labels[row.device_id] = row.name;
		const ids = some.map((r) => r.device_id);
		void holdInPlace(box, () => {
			used = true;
			const others = selected.filter((s) => !ids.includes(s));
			selected = on ? [...others, ...ids] : others;
		});
	}

	/**
	 * Write the view choices as the address holds them.
	 *
	 * @param dense - Compact rows.
	 * @param shown - The hardware columns.
	 * @returns `density` and `columns`; `null` for off.
	 */
	function view(dense: boolean, shown: boolean) {
		return { density: dense ? 'compact' : null, columns: shown ? 'hardware' : null };
	}

	/**
	 * Write new filters to the URL, keeping focus and scroll.
	 *
	 * @param next - The filters.
	 * @param dense - Compact rows.
	 * @param shown - The hardware columns.
	 */
	function apply(next: DeviceQuery, dense: boolean, shown: boolean): void {
		const q = toQuery({ ...next, ...view(dense, shown) }, 'status');
		void goto(`/devices${q ? `?${q}` : ''}`, {
			reset: false,
			replace: true
		});
	}
</script>

<svelte:head><title>Devices · vakr</title></svelte:head>

<div class="row head">
	<h1>Devices</h1>
	{#if query.data}
		{const counts = $derived(query.data.counts)}
		<p class="row counts" role="group" aria-label="Matching devices by bucket">
			<span>Attention: <strong>{counts.attention}</strong></span>
			<span>Active: <strong>{counts.active}</strong></span>
			<span>Offline/Retired: <strong>{counts.offline}</strong></span>
		</p>
	{/if}
	{#if isAdmin() && !inventorySource()}<a class="add" href="/devices/new">Add a device</a>{/if}
</div>
{#if isAdmin() && inventorySource()}<AddedThere places={false} />{/if}
{#if browsing.length > 0}
	<p class="notice t-message t-neutral" data-testid="browsing">
		Browsing by {browsing.join(', ')}. <a href="/devices">Show all devices</a>
	</p>
{/if}
<AddressNotice read={{ ...filters, ...view(compact, hardware) }} />
<DeviceFilters
	{filters}
	options={options.value}
	{compact}
	{hardware}
	operators={query.data?.operators ?? []}
	onChange={apply}
/>
<!-- Outside PageStatus, which shows no content for an empty list. -->
{#if canSetState() && used}
	<BulkDevices {rows} {selected} {labels} admin={isAdmin()} onClear={() => (selected = [])} />
{/if}
<PageStatus state={shown} label="Devices" emptyText="No device matches these filters.">
	{#snippet children(d)}
		<div
			{@attach leavesTrail('device', () => ({
				label: 'Devices',
				href: `/devices${page.url.search}`,
				rows: d.rows.map((r): TrailRow => [r.device_id, r.name])
			}))}
		>
			<DeviceTable
				rows={d.rows}
				hideCaption
				sort={filters.sort ?? 'status'}
				{compact}
				onSort={(sort) =>
					apply({ ...filters, sort: sort as DeviceQuery['sort'] }, compact, hardware)}
				{selected}
				onSelect={canSetState() ? (row, on, box) => select([row], on, box) : undefined}
				onSelectPage={(on, box) => select(d.rows, on, box)}
				{hardware}
			/>
		</div>
		<Pager
			page={d.page}
			shown={d.rows.length}
			pageNumber={trail.number}
			noun="devices"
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
	h1,
	.counts {
		margin: 0;
	}
	.add {
		margin-left: auto;
	}
</style>
