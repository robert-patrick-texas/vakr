<!--
@component
Interface rows as 12.5 lists them, two values to a cell, so that no laptop scrolls the table
sideways: names and marks, state, rates, use, packets, errors above dropped packets, capacity,
addresses, and age
(UI-002, UI-006, E.59 #1). `InterfaceLines` is the same list with one line to a row.

The rows come in the API's order: High priority first, then Primary
(UI-006, E.42), unless the user sorts. Every value is the API's `Reading`: a missing
rate says why ("first sample; a rate needs two"), never 0. Marks are words, not
only icons. `showDevice` adds the device column for the global list; `onSelect` adds a
labelled checkbox per row for bulk tagging (META-013) or bulk tiers (E.45), and
`onSelectPage` the box in the head that ticks every row (E.59 #11). `showIfIndex`
adds the `ifIndex` of the last discovery, for display only: it can change after a device
restarts, and vakr never uses it as identity (invariant 6, E.45 #22). `onNumber` adds a labelled
number box per row: the number that orders the interface inside its tier (E.49 #14). `graph`
adds a column beside the use for each row's compact recent graph, which the page draws
(DASH-001, E.52), so no other page loads the chart; the addresses then stand under the name.

A kiosk display has fewer columns (E.59 #13); the page of interfaces has them all.

Example: `<InterfaceTable rows={page.rows} sort="priority" onSort={setSort} showDevice />`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { InterfaceListRow, Reading } from '#lib/api/types.ts';
	import {
		aboutInterface,
		NAME_SORTS,
		STATE_SORTS,
		TRAFFIC_SORTS,
		USE_SORTS
	} from '#lib/format/interfaces.ts';
	import { interfaceHref } from '#lib/links.ts';
	import { RECENT_LABEL } from '#lib/query/reads-history.ts';
	import { inHalfWidth } from '#lib/state/half-width.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import AgeCell from './AgeCell.svelte';
	import CapacityCell from './CapacityCell.svelte';
	import DataTable from './DataTable.svelte';
	import DeviceName from './DeviceName.svelte';
	import ErrorsCell from './ErrorsCell.svelte';
	import InterfaceMarks from './InterfaceMarks.svelte';
	import Link from './Link.svelte';
	import MarksKey from './MarksKey.svelte';
	import PickAll from './PickAll.svelte';
	import PortCell from './PortCell.svelte';
	import UsePercent from './UsePercent.svelte';
	import ValueText from './ValueText.svelte';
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
		/** Adds the selection column; called with the box when it changes. */
		onSelect?: (row: InterfaceListRow, on: boolean, box: HTMLInputElement) => void;
		/** Ticks or clears every row, from the head of the selection column. */
		onSelectPage?: (on: boolean, box: HTMLInputElement) => void;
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
		onSelectPage,
		numbers = {},
		onNumber,
		graph
	}: Props = $props();

	/** Nobody scrolls a wall: it leaves out the packets and the addresses (E.59 #13). */
	const kiosk = inKiosk();
	/** A section of half the width has less room yet (E.63 #5). */
	const half = inHalfWidth();
	const tight = kiosk || half;
</script>

{#snippet pick(r: InterfaceListRow)}
	<input
		type="checkbox"
		aria-label="Select {r.ref.device} {r.ref.name}"
		checked={selected.includes(r.ref.interface_id)}
		onchange={(e) => onSelect?.(r, e.currentTarget.checked, e.currentTarget)}
	/>
{/snippet}
{#snippet pickAll()}
	<PickAll
		keys={rows.map((r) => r.ref.interface_id)}
		{selected}
		onChange={(on, box) => onSelectPage?.(on, box)}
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
{#snippet device(r: InterfaceListRow)}
	<DeviceName id={r.ref.device_id} name={r.ref.device} />
	<div class="muted small">{r.ref.site ?? 'no site'}</div>
{/snippet}
{#snippet name(r: InterfaceListRow)}
	{const about = $derived(aboutInterface(r.ref))}
	<div class={{ name: !tight }}>
		<Link href={interfaceHref(r.ref.interface_id, keep)}>{r.ref.name}</Link>
		<InterfaceMarks of={r.ref} />
	</div>
	{#if about}<div class="muted small">{about}</div>{/if}
	{#if graph && !compact && r.addresses.length > 0}
		<div class="mono small">{r.addresses.join(', ')}</div>
	{/if}
{/snippet}
{#snippet ifIndex(r: InterfaceListRow)}{r.if_index ?? '—'}{/snippet}
{#snippet state(r: InterfaceListRow)}<PortCell current={r.current} />{/snippet}
{#snippet pair(inbound: Reading, outbound: Reading)}
	<div><ValueText reading={inbound} side="in" agedRow /></div>
	<div><ValueText reading={outbound} side="out" agedRow /></div>
{/snippet}
{#snippet traffic(r: InterfaceListRow)}{@render pair(
		r.current.in_rate,
		r.current.out_rate
	)}{/snippet}
{#snippet use(r: InterfaceListRow)}
	<div><UsePercent reading={r.current.in_util} side="in" agedRow /></div>
	<div><UsePercent reading={r.current.out_util} side="out" agedRow /></div>
{/snippet}
{#snippet packets(r: InterfaceListRow)}{@render pair(r.current.in_pps, r.current.out_pps)}{/snippet}
{#snippet errors(r: InterfaceListRow)}<ErrorsCell current={r.current} />{/snippet}
{#snippet capacity(r: InterfaceListRow)}<CapacityCell current={r.current} />{/snippet}
{#snippet addresses(r: InterfaceListRow)}
	<div class="mono small addresses">{r.addresses.join(', ') || '—'}</div>
	{#if !showIfIndex}<div class="small muted">ifIndex {r.if_index ?? '—'}</div>{/if}
{/snippet}
{#snippet age(r: InterfaceListRow)}
	<AgeCell reading={r.current.age} lifecycle={half ? undefined : r.current.lifecycle} />
{/snippet}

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
		...(onSelect
			? [{ id: 'select', header: 'Select', cell: pick, head: onSelectPage && pickAll }]
			: []),
		...(onNumber ? [{ id: 'order', header: 'Order', cell: order }] : []),
		...(showDevice ? [{ id: 'device', header: 'Device', under: 'Site', cell: device }] : []),
		{ id: 'name', header: 'Interface', cell: name, sorts: NAME_SORTS },
		...(showIfIndex ? [{ id: 'ifindex', header: 'ifIndex', cell: ifIndex, numeric: true }] : []),
		{ id: 'state', header: 'State', cell: state, sorts: STATE_SORTS },
		{
			id: 'traffic',
			header: 'Traffic',
			under: 'in / out',
			cell: traffic,
			numeric: true,
			sorts: TRAFFIC_SORTS
		},
		{ id: 'use', header: 'Use', under: 'in / out', cell: use, numeric: true, sorts: USE_SORTS },
		...(graph ? [{ id: 'recent', header: RECENT_LABEL, cell: graph }] : []),
		...(tight
			? []
			: [{ id: 'packets', header: 'Packets', under: 'in / out', cell: packets, numeric: true }]),
		{ id: 'errors', header: 'Errors', under: 'Drops', cell: errors, numeric: true },
		...(half ? [] : [{ id: 'capacity', header: 'Capacity', under: 'Source', cell: capacity }]),
		...(compact || graph || tight
			? []
			: [
					{
						id: 'addresses',
						header: 'Addresses',
						under: showIfIndex ? undefined : 'ifIndex',
						cell: addresses
					}
				]),
		{
			id: 'age',
			header: 'Age',
			under: half ? undefined : 'Lifecycle',
			cell: age,
			numeric: true
		}
	] satisfies Column<InterfaceListRow>[]}
/>
<MarksKey {rows} />

<style>
	.small {
		font-size: 0.85em;
	}
	/* The name and its marks keep one line: the columns with a second value give way first. */
	.name {
		white-space: nowrap;
	}
	.order {
		width: 6rem;
	}
	/* An address that is longer than the column breaks inside it. */
	.addresses {
		min-width: 5.7rem;
		overflow-wrap: anywhere;
	}
</style>
