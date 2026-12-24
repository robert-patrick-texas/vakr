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
  shown in a section, and changes their tier in one step (E.45 #20); that panel shows from the
  first tick and then stays (E.59 #11). For an operator or an admin, **Order** opens a column of
  number boxes in every section with the panel that saves them in one step (E.49 #14, E.59 #14),
  unless somebody else changed them since the typing began. Closed, it keeps what was typed and says
  how many are not saved; the page asks before it is left with them. A viewer sees no Order.
- Graph view: one compact traffic card per interface, in the same order
  (High priority, Primary, then the rest), `CARDS_PER_PAGE` cards per
  page, each loading its graph only when it scrolls into view. Ignored
  interfaces have no card: vakr doesn't poll them (E.45 #18).

Example: `<DeviceInterfaces deviceId={id} total={detail.interfaces_total} view="table" />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { holdInPlace } from '#lib/a11y/hold.ts';
	import { canSetOrder, isAdmin } from '#lib/api/session.svelte.ts';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import InterfaceOrderActions from '#lib/inventory/InterfaceOrderActions.svelte';
	import InterfaceTierActions from '#lib/inventory/InterfaceTierActions.svelte';
	import { numbersSeen, unsavedNumbers } from '#lib/inventory/order.ts';
	import { deviceInterfacesQuery } from '#lib/query/reads.ts';
	import type { GraphParams } from '#lib/query/reads-history.ts';
	import { CursorTrail } from '#lib/state/cursors.svelte.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import { guardUnsaved } from '#lib/state/unsaved.ts';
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
	/** Whether a row was ever ticked: from then on the panel stays (E.55 #16). */
	let used = $state(false);
	const labels: Record<string, string> = {};
	const orderer = $derived(canSetOrder());
	let ordering = $state(false);
	let numbers = $state<Record<string, string>>({});
	/** The number of every row shown since the typing began, which the change names (E.59 #14). */
	let seen = $state<Record<string, number | null>>({});
	const unsaved = $derived(unsavedNumbers(numbers, seen));
	guardUnsaved(() => unsaved > 0);

	function number(row: InterfaceListRow, text: string): void {
		for (const { ref } of rows) labels[ref.interface_id] = ref.name;
		seen = numbersSeen(rows, seen);
		numbers = { ...numbers, [row.ref.interface_id]: text };
	}

	/**
	 * Tick or clear rows. The panel that the first tick opens moves no row away.
	 *
	 * @param some - The rows.
	 * @param on - Ticked or not.
	 * @param box - The box that changed: a browser may give a clicked box no focus.
	 */
	function select(some: InterfaceListRow[], on: boolean, box: HTMLInputElement): void {
		for (const { ref } of some) labels[ref.interface_id] = ref.name;
		const ids = some.map((r) => r.ref.interface_id);
		void holdInPlace(box, () => {
			used = true;
			const others = selected.filter((s) => !ids.includes(s));
			selected = on ? [...others, ...ids] : others;
		});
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
				onchange={(e) => select(rows, e.currentTarget.checked, e.currentTarget)}
			/>
			Select all {rows.length}
			{caption.toLowerCase()} shown
		</label>
	{/if}
	<!-- A table keeps the columns that it was built with. -->
	{#key ordering}
		<InterfaceTable
			{caption}
			hideCaption
			{rows}
			showIfIndex
			{selected}
			onSelect={admin ? (row, on, box) => select([row], on, box) : undefined}
			{numbers}
			onNumber={orderer && ordering ? number : undefined}
		/>
	{/key}
{/snippet}

{#if view === 'table'}
	{#if admin && used}
		<InterfaceTierActions {deviceId} {selected} {labels} {shown} onClear={() => (selected = [])} />
	{/if}
	<div class="row head">
		<h3>Primary interfaces</h3>
		{#if orderer}
			<button
				type="button"
				aria-expanded={ordering}
				aria-controls="order-panel"
				onclick={() => (ordering = !ordering)}
			>
				Order{!ordering && unsaved > 0 ? ` (${unsaved} not saved)` : ''}
			</button>
		{/if}
	</div>
	<div id="order-panel" hidden={!ordering}>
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
	</div>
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
	.head h3 {
		margin: 0.4rem 0;
	}
	.head button {
		padding: 0.2rem 0.6rem;
	}
	.all {
		display: inline-flex;
		gap: 0.3rem;
		align-items: center;
		margin: 0.3rem 0;
	}
</style>
