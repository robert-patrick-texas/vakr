<!--
@component
Interface rows as 12.5 lists them: indicators, names, state, rates, utilization, packets, errors,
capacity, addresses, and age (UI-002, UI-006).

The rows come in the API's order: High priority first, then Primary
(UI-006, E.42), unless the user sorts by name, traffic, or
utilization. Every value is the API's `Reading`: a missing rate says why
("first sample; a rate needs two"), never 0. Indicators are words, not
only icons. `showDevice` adds the device column for the global list; `onSelect` adds a
labelled checkbox per row for bulk tagging (META-013) or bulk tiers (E.45). `showIfIndex`
adds the `ifIndex` of the last discovery, for display only: it can change after a device
restarts, and vakr never uses it as identity (invariant 6, E.45 #22). `onNumber` adds a labelled
number box per row: the number that orders the interface inside its tier (E.49 #14). `graph`
adds a column beside utilization for each row's compact recent graph, which the page draws
(DASH-001, E.52), so no other page loads the chart.

Example: `<InterfaceTable rows={page.rows} sort="priority" onSort={setSort} showDevice />`
-->
<script lang="ts">
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { markerWord } from '#lib/format/tiers.ts';
	import { deviceHref, interfaceHref } from '#lib/links.ts';
	import type { Snippet } from 'svelte';
	import { RECENT_LABEL } from '#lib/query/reads-history.ts';
	import DataTable from './DataTable.svelte';
	import CapacityText from './CapacityText.svelte';
	import Link from './Link.svelte';
	import OverCapacity from './OverCapacity.svelte';
	import ReadingText from './ReadingText.svelte';
	import type { Column } from './table.ts';

	interface Props {
		rows: InterfaceListRow[];
		caption?: string;
		sort?: string | null;
		onSort?: (key: string) => void;
		showDevice?: boolean;
		/** Adds the ifIndex column (a device's page). */
		showIfIndex?: boolean;
		compact?: boolean;
		hideCaption?: boolean;
		/** Extra query parameters kept on links to the detail page (WEB-T03: filters survive). */
		keep?: Record<string, string>;
		/** Selected interface UUIDs, with `onSelect`. */
		selected?: string[];
		/** Adds the selection column; called when a row's checkbox changes. */
		onSelect?: (row: InterfaceListRow, on: boolean) => void;
		/** Interface UUID to what its number box holds, with `onNumber`. */
		numbers?: Record<string, string>;
		/** Adds the Order column; called when a row's number box changes (E.49). */
		onNumber?: (row: InterfaceListRow, text: string) => void;
		/** Adds the recent graph column; draws one row's graph (DASH-001). */
		graph?: Snippet<[InterfaceListRow]>;
	}

	const {
		rows,
		caption = 'Interfaces',
		sort = null,
		onSort,
		showDevice = false,
		showIfIndex = false,
		compact = false,
		hideCaption = false,
		keep = {},
		selected = [],
		onSelect,
		numbers = {},
		onNumber,
		graph
	}: Props = $props();
</script>

{#snippet pick(r: InterfaceListRow)}
	<input
		type="checkbox"
		aria-label="Select {r.ref.device} {r.ref.name}"
		checked={selected.includes(r.ref.interface_id)}
		onchange={(e) => onSelect?.(r, e.currentTarget.checked)}
	/>
{/snippet}
{#snippet order(r: InterfaceListRow)}
	<input
		class="order"
		inputmode="numeric"
		maxlength="7"
		aria-label="Order of {r.ref.device} {r.ref.name}"
		value={numbers[r.ref.interface_id] ?? r.display_rank ?? ''}
		oninput={(e) => onNumber?.(r, e.currentTarget.value)}
	/>
{/snippet}
{#snippet indicators(r: InterfaceListRow)}
	{#each r.ref.markers as m (m)}<span class="tag t-badge">{markerWord(m)}</span>{/each}
	{#if r.ref.keyword}<span class="muted small">by keyword {r.ref.keyword}</span>{/if}
{/snippet}
{#snippet device(r: InterfaceListRow)}<Link href={deviceHref(r.ref.device_id)}>
		{r.ref.device}
	</Link>{/snippet}
{#snippet name(r: InterfaceListRow)}
	<Link href={interfaceHref(r.ref.interface_id, keep)}>{r.ref.name}</Link>
	{#if r.ref.alias}<div class="muted small">{r.ref.alias}</div>{/if}
	{#if r.ref.description && r.ref.description !== r.ref.name}<div class="muted small">
			{r.ref.description}
		</div>{/if}
	{#if r.ref.carrier || r.ref.carrier_circuit_id}<div class="small">
			{[r.ref.carrier, r.ref.carrier_circuit_id].filter(Boolean).join(' · ')}
		</div>{/if}
{/snippet}
{#snippet ifIndex(r: InterfaceListRow)}{r.if_index ?? '—'}{/snippet}
{#snippet state(r: InterfaceListRow)}<ReadingText reading={r.current.state} compact />{/snippet}
{#snippet lifecycle(r: InterfaceListRow)}{r.current.lifecycle}{/snippet}
{#snippet inRate(r: InterfaceListRow)}<ReadingText reading={r.current.in_rate} compact />{/snippet}
{#snippet outRate(r: InterfaceListRow)}<ReadingText
		reading={r.current.out_rate}
		compact
	/>{/snippet}
{#snippet util(r: InterfaceListRow)}
	<ReadingText reading={r.current.in_util} compact /> /
	<ReadingText reading={r.current.out_util} compact />
{/snippet}
{#snippet pps(r: InterfaceListRow)}
	<ReadingText reading={r.current.in_pps} compact /> /
	<ReadingText reading={r.current.out_pps} compact />
{/snippet}
{#snippet errors(r: InterfaceListRow)}<ReadingText reading={r.current.errors} compact />{/snippet}
{#snippet capacity(r: InterfaceListRow)}
	<CapacityText current={r.current} compact />
	<!-- Here and not under the use: that column is narrower than the mark. -->
	<OverCapacity use={[r.current.in_util.value, r.current.out_util.value]} />
{/snippet}
{#snippet addresses(r: InterfaceListRow)}<span class="mono small">
		{r.addresses.join(', ') || '—'}
	</span>{/snippet}
{#snippet age(r: InterfaceListRow)}<ReadingText reading={r.current.age} compact />{/snippet}

<DataTable
	{caption}
	{rows}
	{selected}
	{sort}
	{onSort}
	{compact}
	{hideCaption}
	rowKey={(r) => r.ref.interface_id}
	columns={[
		...(onSelect ? [{ id: 'select', header: 'Select', cell: pick }] : []),
		...(onNumber ? [{ id: 'order', header: 'Order', cell: order }] : []),
		{
			id: 'indicators',
			header: 'Indicators',
			cell: indicators,
			sortKey: 'priority',
			sortWords: 'High priority first, then Primary'
		},
		...(showDevice ? [{ id: 'device', header: 'Device', cell: device }] : []),
		{
			id: 'name',
			header: 'Interface',
			cell: name,
			sortKey: 'name',
			sortDirection: 'ascending',
			sortWords: 'A to Z'
		},
		...(showIfIndex ? [{ id: 'ifindex', header: 'ifIndex', cell: ifIndex, numeric: true }] : []),
		{ id: 'state', header: 'Admin/oper', cell: state },
		{ id: 'lifecycle', header: 'Lifecycle', cell: lifecycle },
		{
			id: 'in',
			header: 'In bit/s',
			cell: inRate,
			numeric: true,
			sortKey: 'traffic',
			sortDirection: 'descending',
			sortWords: 'busiest first'
		},
		{ id: 'out', header: 'Out bit/s', cell: outRate, numeric: true },
		{
			id: 'util',
			header: 'Util. in / out',
			cell: util,
			numeric: true,
			sortKey: 'utilization',
			sortDirection: 'descending',
			sortWords: 'highest utilization first'
		},
		...(graph ? [{ id: 'recent', header: RECENT_LABEL, cell: graph }] : []),
		{ id: 'pps', header: 'In / out pps', cell: pps, numeric: true },
		{ id: 'errors', header: 'Errors', cell: errors, numeric: true },
		{ id: 'capacity', header: 'Capacity', cell: capacity },
		...(compact ? [] : [{ id: 'addresses', header: 'Addresses', cell: addresses }]),
		{ id: 'age', header: 'Age', cell: age, numeric: true }
	] satisfies Column<InterfaceListRow>[]}
/>

<style>
	.tag {
		display: inline-block;
		padding: 0 0.3rem;
		margin: 0 0.2rem 0.1rem 0;
		font-size: 0.8em;
		white-space: nowrap;
	}
	.small {
		font-size: 0.85em;
	}
	.order {
		width: 6rem;
	}
</style>
