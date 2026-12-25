<!--
@component
The global interface list (12.5, UI-002, UI-006; WEB-T03).

A watched port that is down comes first, then High priority, then Primary (E.42, E.59 #7),
unless another sort is chosen. The list has two views, two lines to a cell or one line to a row, with a switch
(E.59 #2). Filters, sort, view, and page size live in the URL, and links to an
interface keep them, so Back returns to the same filtered list. Pages are
the API's (at most 500 rows, E.19); nothing loads every interface. Admins
can select interfaces and add or remove vakr tags on them at once, with
"Only not yet classified" narrowing the list to what is left (META-013). The panel shows
from the first tick (E.59 #11) and then stays, so it says what a change did when that change
empties the list (E.55 #16).
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import { holdInPlace } from '#lib/a11y/hold.ts';
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { sentences } from '#lib/format/sentences.ts';
	import BulkTag from '#lib/inventory/BulkTag.svelte';
	import { interfacesQuery, type InterfaceQuery } from '#lib/query/reads.ts';
	import { filterOptions } from '#lib/query/options.svelte.ts';
	import { readInterfaceFilters, toQuery } from '#lib/state/filters.ts';
	import { CursorTrail } from '#lib/state/cursors.svelte.ts';
	import {
		INTERFACE_VIEWS,
		interfaceView,
		keepInterfaceView,
		type InterfaceView
	} from '#lib/state/interface-view.ts';
	import { completenessNotes, pageState } from '#lib/state/page-state.ts';
	import { leavesTrail, type TrailRow } from '#lib/state/trail.ts';
	import AddressNotice from '#lib/components/AddressNotice.svelte';
	import InterfaceFilters from '#lib/components/InterfaceFilters.svelte';
	import InterfaceLines from '#lib/components/InterfaceLines.svelte';
	import InterfaceTable from '#lib/components/InterfaceTable.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import Pager from '#lib/components/Pager.svelte';
	import ViewSwitch from '#lib/components/ViewSwitch.svelte';

	/** The page's own order: the watched ports that are down, then as every list (E.59 #7). */
	const DOWN_FIRST = 'attention';
	const options = filterOptions();
	const trail = new CursorTrail();
	const filters = $derived(readInterfaceFilters(page.url.searchParams, DOWN_FIRST));
	const key = $derived(toQuery(filters, DOWN_FIRST));
	const view = $derived(interfaceView(page.url.searchParams));
	/** The view as the address has it, so that a link and Back keep it. */
	const named = $derived(page.url.searchParams.get('view') === view ? view : null);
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

	/** With one state chosen: how many ports nobody knows, which may be in that state too (E.59 #7). */
	const unknown = $derived(filters.state === 'Unknown' ? 0 : (query.data?.unknown ?? 0));
	const unknownText = $derived(
		unknown > 0
			? `${unknown} ${unknown === 1 ? 'is' : 'are'} Unknown, and may be in this state too.`
			: ''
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
	function select(some: InterfaceListRow[], on: boolean, box: HTMLInputElement): void {
		for (const { ref } of some) labels[ref.interface_id] = `${ref.device} ${ref.name}`;
		const ids = some.map((r) => r.ref.interface_id);
		void holdInPlace(box, () => {
			used = true;
			const others = selected.filter((s) => !ids.includes(s));
			selected = on ? [...others, ...ids] : others;
		});
	}

	/**
	 * Write new filters to the URL, keeping focus and scroll.
	 *
	 * @param next - The filters.
	 * @param as - The view to name in the address, if any.
	 */
	function apply(next: InterfaceQuery, as: InterfaceView | null = named): void {
		const q = toQuery({ ...next, view: as }, DOWN_FIRST);
		void goto(`/interfaces${q ? `?${q}` : ''}`, { replace: true, reset: false });
	}
</script>

<svelte:head><title>Interfaces · vakr</title></svelte:head>

{#snippet table(rows: InterfaceListRow[])}
	{const shared = $derived({
		rows,
		hideCaption: true,
		sort: filters.sort,
		onSort: (sort: string) => apply({ ...filters, sort: sort as InterfaceQuery['sort'] }),
		keep: { from: `/interfaces?${toQuery({ ...filters, view: named }, DOWN_FIRST)}` },
		selected,
		onSelect: isAdmin()
			? (row: InterfaceListRow, on: boolean, box: HTMLInputElement) => select([row], on, box)
			: undefined,
		onSelectPage: (on: boolean, box: HTMLInputElement) => select(rows, on, box)
	})}
	{#if view === 'one'}<InterfaceLines {...shared} />{:else}<InterfaceTable
			{...shared}
			showDevice
		/>{/if}
{/snippet}

<div class="row head">
	<h1>Interfaces</h1>
	{#if query.data}<span class="muted">
			Current values from position {query.data.position}.
		</span>{/if}
	<div class="view">
		<ViewSwitch
			label="View"
			choices={INTERFACE_VIEWS}
			value={view}
			onChoose={(next) => {
				keepInterfaceView(next);
				apply(filters, next);
			}}
		/>
	</div>
</div>
<AddressNotice read={{ ...filters, view }} />
<InterfaceFilters
	{filters}
	options={options.value}
	onChange={(next) => apply(next)}
	states
	classify
/>
<!-- Outside PageStatus, which shows no content for an empty list. -->
{#if isAdmin() && used}
	<BulkTag {rows} {selected} {labels} onClear={() => (selected = [])} />
{/if}
<PageStatus
	state={shown}
	label="Interfaces"
	emptyText={sentences('No interface matches these filters.', unknownText)}
>
	{#snippet children(d)}
		{#if unknownText}<p class="muted unknown" data-testid="unknown-ports">{unknownText}</p>{/if}
		<div
			{@attach leavesTrail('interface', () => ({
				label: 'Interfaces',
				href: `/interfaces${page.url.search}`,
				rows: d.rows.map((r): TrailRow => [r.ref.interface_id, `${r.ref.device} ${r.ref.name}`])
			}))}
		>
			{@render table(d.rows)}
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

<style>
	.head {
		margin-bottom: 0.4rem;
	}
	h1 {
		margin: 0;
	}
	.unknown {
		margin: 0.2rem 0;
	}
	.view {
		margin-left: auto;
	}
</style>
