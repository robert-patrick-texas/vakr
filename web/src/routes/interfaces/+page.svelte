<!--
@component
The global interface list (12.5, UI-002, UI-006; WEB-T03).

High priority interfaces come first, then Primary (E.42), unless another sort
is chosen. Filters, sort, and page size live in the URL, and links to an
interface keep them, so Back returns to the same filtered list. Pages are
the API's (at most 500 rows, E.19); nothing loads every interface. Admins
can select interfaces and add or remove vakr tags on them at once, with
"Only not yet classified" narrowing the list to what is left (META-013). From the
first selection the panel stays, so it says what a change did when that change
empties the list (E.55 #16).
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import BulkTag from '#lib/inventory/BulkTag.svelte';
	import { interfacesQuery, type InterfaceQuery } from '#lib/query/reads.ts';
	import { filterOptions } from '#lib/query/options.svelte.ts';
	import { readInterfaceFilters, toQuery } from '#lib/state/filters.ts';
	import { CursorTrail } from '#lib/state/cursors.svelte.ts';
	import { completenessNotes, pageState } from '#lib/state/page-state.ts';
	import AddressNotice from '#lib/components/AddressNotice.svelte';
	import InterfaceFilters from '#lib/components/InterfaceFilters.svelte';
	import InterfaceTable from '#lib/components/InterfaceTable.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import Pager from '#lib/components/Pager.svelte';

	const options = filterOptions();
	const trail = new CursorTrail();
	const filters = $derived(readInterfaceFilters(page.url.searchParams));
	const key = $derived(toQuery(filters, 'priority'));
	let lastKey = '';

	$effect(() => {
		if (key !== lastKey) {
			lastKey = key;
			trail.reset();
		}
	});

	const query = createQuery(() => interfacesQuery({ ...filters, cursor: trail.cursor }));
	const isEmpty = (d: { rows: unknown[] }) => d.rows.length === 0;
	$effect(() => trail.leaveEmpty(query, isEmpty));
	const shown = $derived(
		pageState(query, {
			isEmpty,
			partial: (d) => [
				...(d.telemetry.value === 'ok'
					? []
					: [`Current values unavailable: ${d.telemetry.reason ?? d.telemetry.text}.`]),
				...completenessNotes(d, 'interface list')
			]
		})
	);

	const rows = $derived(query.data?.rows ?? []);
	let selected = $state<string[]>([]);
	/** Whether a row was ever selected: from then on the panel stays (E.55 #16). */
	let used = $state(false);
	const labels: Record<string, string> = {};

	/**
	 * Select or unselect one row.
	 *
	 * @param row - The row.
	 * @param on - Selected or not.
	 */
	function select(row: InterfaceListRow, on: boolean): void {
		const id = row.ref.interface_id;
		labels[id] = `${row.ref.device} ${row.ref.name}`;
		used = true;
		selected = on ? [...new Set([...selected, id])] : selected.filter((s) => s !== id);
	}

	/**
	 * Write new filters to the URL, keeping focus and scroll.
	 *
	 * @param next - The filters.
	 */
	function apply(next: InterfaceQuery): void {
		const q = toQuery(next, 'priority');
		void goto(`/interfaces${q ? `?${q}` : ''}`, { replace: true, reset: false });
	}
</script>

<svelte:head><title>Interfaces · vakr</title></svelte:head>

<h1>Interfaces</h1>
<AddressNotice read={filters} />
<InterfaceFilters {filters} options={options.value} onChange={apply} classify />
<!-- Outside PageStatus, which shows no content for an empty list. -->
{#if isAdmin() && (rows.length > 0 || used)}
	<BulkTag
		{rows}
		{selected}
		{labels}
		onSelectPage={(on) => rows.forEach((r) => select(r, on))}
		onClear={() => (selected = [])}
	/>
{/if}
<PageStatus state={shown} label="Interfaces" emptyText="No interface matches these filters.">
	{#snippet children(d)}
		<p class="muted">Current values from position {d.position}.</p>
		<InterfaceTable
			rows={d.rows}
			showDevice
			sort={filters.sort ?? 'priority'}
			onSort={(sort) => apply({ ...filters, sort: sort as InterfaceQuery['sort'] })}
			keep={{ from: `/interfaces?${key}` }}
			{selected}
			onSelect={isAdmin() ? select : undefined}
		/>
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
