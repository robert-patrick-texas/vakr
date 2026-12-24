<!--
@component
A device's interfaces: Primary interfaces in full, other and Ignored interfaces on demand, or
graph cards (UI-006, UI-016, UI-017; 12.4; WEB-T03, WEB-T11; E.45).

- Table view: three sections. The Primary interfaces, High priority ones first among them
  (META-011, E.42), are listed in full; the other interfaces load only
  when asked for, in pages of 25, searchable, sticky and WAN circuits
  first, optionally only those not yet classified (META-013); the Ignored
  interfaces load when asked for, in pages of 25. Each row shows its
  `ifIndex`, for display only (E.45 #22). An admin ticks rows, or all
  shown in a section, and changes their tier in one step (E.45 #20). An
  operator or an admin types numbers in the Order column of any section
  and saves them in one step (E.49 #14), unless somebody else changed them since the typing
  began (E.59 #14); a viewer sees no Order column.
- Graph view: one compact traffic card per interface, in the same order
  (High priority, Primary, then the rest), `CARDS_PER_PAGE` cards per
  page, each loading its graph only when it scrolls into view. Ignored
  interfaces have no card: vakr doesn't poll them (E.45 #18).

Example: `<DeviceInterfaces deviceId={id} total={detail.interfaces_total} view="table" />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { canSetOrder, isAdmin } from '#lib/api/session.svelte.ts';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import InterfaceOrderActions from '#lib/inventory/InterfaceOrderActions.svelte';
	import InterfaceTierActions from '#lib/inventory/InterfaceTierActions.svelte';
	import { numbersSeen } from '#lib/inventory/order.ts';
	import { deviceInterfacesQuery } from '#lib/query/reads.ts';
	import type { GraphParams } from '#lib/query/reads-history.ts';
	import { CursorTrail } from '#lib/state/cursors.svelte.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import GraphCards from './GraphCards.svelte';
	import InterfaceTable from './InterfaceTable.svelte';
	import PageStatus from './PageStatus.svelte';
	import Pager from './Pager.svelte';

	/** Graph cards per page (UI-016, Appendix E.31). */
	const CARDS_PER_PAGE = 12;
	const OTHER_PAGE = 25;

	interface Props {
		deviceId: string;
		view: 'table' | 'graphs';
		range: GraphParams;
	}

	const { deviceId, view, range }: Props = $props();
	let showOther = $state(false);
	let showIgnored = $state(false);
	let search = $state('');
	let applied = $state('');
	let unclassified = $state(false);
	const other = new CursorTrail();
	const ignoredTrail = new CursorTrail();
	const cards = new CursorTrail();
	const admin = $derived(isAdmin());
	let selected = $state<string[]>([]);
	const labels: Record<string, string> = {};
	const orderer = $derived(canSetOrder());
	let numbers = $state<Record<string, string>>({});
	/** The number of every row shown since the typing began, which the change names (E.59 #14). */
	let seen = $state<Record<string, number | null>>({});

	function number(row: InterfaceListRow, text: string): void {
		for (const { ref } of rows) labels[ref.interface_id] = ref.name;
		seen = numbersSeen(rows, seen);
		numbers = { ...numbers, [row.ref.interface_id]: text };
	}

	function select(row: InterfaceListRow, on: boolean): void {
		const id = row.ref.interface_id;
		labels[id] = row.ref.name;
		selected = on ? [...new Set([...selected, id])] : selected.filter((s) => s !== id);
	}
	const allOf = (rows: InterfaceListRow[]) =>
		rows.length > 0 && rows.every((r) => selected.includes(r.ref.interface_id));

	const primary = createQuery(() =>
		deviceInterfacesQuery(deviceId, { interest: 'primary', limit: 500 })
	);
	const rest = createQuery(() => ({
		...deviceInterfacesQuery(deviceId, {
			interest: 'secondary',
			search: applied,
			unclassified: unclassified || undefined,
			limit: OTHER_PAGE,
			cursor: other.cursor
		}),
		enabled: view === 'table' && showOther
	}));
	const ignored = createQuery(() => ({
		...deviceInterfacesQuery(deviceId, {
			interest: 'ignored',
			limit: OTHER_PAGE,
			cursor: ignoredTrail.cursor
		}),
		enabled: view === 'table' && showIgnored
	}));
	const cardPage = createQuery(() => ({
		...deviceInterfacesQuery(deviceId, { limit: CARDS_PER_PAGE, cursor: cards.cursor }),
		enabled: view === 'graphs'
	}));
	const isEmpty = (d: { rows: unknown[] }) => d.rows.length === 0;
	const rows = $derived([primary, rest, ignored].flatMap((q) => q.data?.rows ?? []));
	const shown = $derived(rows.map((r) => r.ref.interface_id));
	$effect(() => other.leaveEmpty(rest, isEmpty));
	$effect(() => ignoredTrail.leaveEmpty(ignored, isEmpty));
</script>

{#snippet section(rows: InterfaceListRow[], caption: string)}
	{#if admin}
		<label class="all">
			<input
				type="checkbox"
				checked={allOf(rows)}
				disabled={rows.length === 0}
				onchange={(e) => rows.forEach((r) => select(r, e.currentTarget.checked))}
			/>
			Select all {rows.length}
			{caption.toLowerCase()} shown
		</label>
	{/if}
	<InterfaceTable
		{caption}
		hideCaption
		{rows}
		showIfIndex
		{selected}
		onSelect={admin ? select : undefined}
		{numbers}
		onNumber={orderer ? number : undefined}
	/>
{/snippet}

{#if view === 'table'}
	{#if admin}
		<InterfaceTierActions {deviceId} {selected} {labels} {shown} onClear={() => (selected = [])} />
	{/if}
	{#if orderer}
		<InterfaceOrderActions
			{deviceId}
			{numbers}
			{seen}
			{labels}
			onDone={() => {
				numbers = {};
				seen = {};
			}}
			onStale={(now) => (seen = numbersSeen(now))}
		/>
	{/if}
	<h3>Primary interfaces</h3>
	<PageStatus
		state={pageState(primary, { isEmpty })}
		label="Primary interfaces"
		emptyText="This device has no Primary interfaces."
	>
		{#snippet children(d)}
			{@render section(d.rows, 'Primary interfaces')}
		{/snippet}
	</PageStatus>

	<h3>Other interfaces</h3>
	{#if !showOther}
		<button type="button" onclick={() => (showOther = true)}>Show other interfaces</button>
	{:else}
		<form
			class="row"
			role="search"
			onsubmit={(e) => {
				e.preventDefault();
				applied = search.trim();
				other.reset();
			}}
		>
			<label>Find an interface <input type="search" maxlength="256" bind:value={search} /></label>
			<button type="submit">Search</button>
			<label>
				<input
					type="checkbox"
					checked={unclassified}
					onchange={(e) => {
						unclassified = e.currentTarget.checked;
						other.reset();
					}}
				/> Only not yet classified
			</label>
		</form>
		<PageStatus
			state={pageState(rest, { isEmpty })}
			label="Other interfaces"
			emptyText="No other interface matches."
		>
			{#snippet children(d)}
				{@render section(d.rows, 'Other interfaces')}
				<Pager
					page={d.page}
					shown={d.rows.length}
					pageNumber={other.number}
					noun="interfaces"
					onNext={other.next}
					onPrevious={other.previous}
					onFirst={other.reset}
				/>
			{/snippet}
		</PageStatus>
	{/if}

	<h3>Ignored interfaces</h3>
	{#if !showIgnored}
		<button type="button" onclick={() => (showIgnored = true)}>Show ignored interfaces</button>
	{:else}
		<PageStatus
			state={pageState(ignored, { isEmpty })}
			label="Ignored interfaces"
			emptyText="This device has no Ignored interfaces."
		>
			{#snippet children(d)}
				{@render section(d.rows, 'Ignored interfaces')}
				<Pager
					page={d.page}
					shown={d.rows.length}
					pageNumber={ignoredTrail.number}
					noun="interfaces"
					onNext={ignoredTrail.next}
					onPrevious={ignoredTrail.previous}
					onFirst={ignoredTrail.reset}
				/>
			{/snippet}
		</PageStatus>
	{/if}
{:else}
	<PageStatus state={pageState(cardPage, { isEmpty })} label="Interface graphs">
		{#snippet children(d)}
			<GraphCards rows={d.rows} {range} />
			<Pager
				page={d.page}
				shown={d.rows.length}
				pageNumber={cards.number}
				noun="interface graphs"
				onNext={cards.next}
				onPrevious={cards.previous}
				onFirst={cards.reset}
			/>
		{/snippet}
	</PageStatus>
{/if}

<style>
	.all {
		display: inline-flex;
		gap: 0.3rem;
		align-items: center;
		margin: 0.3rem 0;
	}
</style>
