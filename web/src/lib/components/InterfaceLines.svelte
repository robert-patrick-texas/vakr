<!--
@component
The interface list with one line to a row (12.5, UI-002, E.59 #2). A button at the start of a
row opens the rest of it: tier and marks, description, circuit, admin and oper state,
lifecycle, `ifIndex`, packets, dropped packets, capacity with its source, addresses and age. `InterfaceTable`
shows the same values with two lines to a cell.

Every value is the API's `Reading`: a missing one says why, and is never 0.

Example: `<InterfaceLines rows={page.rows} sort="priority" onSort={setSort} />`
-->
<script lang="ts">
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { NAME_SORTS, STATE_SORTS, TRAFFIC_SORTS, USE_SORTS } from '#lib/format/interfaces.ts';
	import { parted } from '#lib/format/readings.ts';
	import { interfaceHref } from '#lib/links.ts';
	import CapacityCell from './CapacityCell.svelte';
	import DataTable from './DataTable.svelte';
	import DeviceName from './DeviceName.svelte';
	import FromCollector from './FromCollector.svelte';
	import InterfaceMarks from './InterfaceMarks.svelte';
	import Link from './Link.svelte';
	import MarksKey from './MarksKey.svelte';
	import PickAll from './PickAll.svelte';
	import PortCell from './PortCell.svelte';
	import SiteLink from './SiteLink.svelte';
	import UsePercent from './UsePercent.svelte';
	import ValueText from './ValueText.svelte';
	import type { Column } from './table.ts';

	interface Props {
		rows: InterfaceListRow[];
		caption?: string;
		sort?: string | null;
		onSort?: (key: string) => void;
		hideCaption?: boolean;
		/** Extra query parameters kept on links to the detail page (WEB-T03: filters survive). */
		keep?: Record<string, string>;
		/** Selected interface UUIDs, with `onSelect`. */
		selected?: string[];
		/** Adds the selection column; called with the box when it changes. */
		onSelect?: (row: InterfaceListRow, on: boolean, box: HTMLInputElement) => void;
		/** Ticks or clears every row, from the head of the selection column. */
		onSelectPage?: (on: boolean, box: HTMLInputElement) => void;
	}

	const {
		rows,
		caption = 'Interfaces',
		sort = null,
		onSort,
		hideCaption = false,
		keep = {},
		selected = [],
		onSelect,
		onSelectPage
	}: Props = $props();

	const [highest, trafficIn, trafficOut] = TRAFFIC_SORTS;
	const [fullest, useIn, useOut] = USE_SORTS;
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
{#snippet device(r: InterfaceListRow)}<DeviceName
		id={r.ref.device_id}
		name={r.ref.device}
	/>{/snippet}
{#snippet name(r: InterfaceListRow)}
	<span class="line">
		<Link href={interfaceHref(r.ref.interface_id, keep)}>{r.ref.name}</Link>
		<FromCollector position={r.position} />
	</span>
{/snippet}
{#snippet alias(r: InterfaceListRow)}
	<div class="alias" title={r.ref.alias}><span>{r.ref.alias || '—'}</span></div>
{/snippet}
{#snippet state(r: InterfaceListRow)}<PortCell current={r.current} brief />{/snippet}
{#snippet inRate(r: InterfaceListRow)}<ValueText reading={r.current.in_rate} />{/snippet}
{#snippet outRate(r: InterfaceListRow)}<ValueText reading={r.current.out_rate} />{/snippet}
{#snippet inUse(r: InterfaceListRow)}<UsePercent reading={r.current.in_util} />{/snippet}
{#snippet outUse(r: InterfaceListRow)}<UsePercent reading={r.current.out_util} />{/snippet}
{#snippet errors(r: InterfaceListRow)}<ValueText reading={r.current.errors} />{/snippet}
{#snippet capacity(r: InterfaceListRow)}
	{const both = $derived(
		[r.current.in_capacity, r.current.out_capacity].map((c) => parted(c.text)[0])
	)}
	<span class="line">{both[0] === both[1] ? both[0] : both.join(' / ')}</span>
{/snippet}

{#snippet more(r: InterfaceListRow)}
	<dl class="more">
		<div>
			<dt>Tier and marks</dt>
			<dd>
				{#if r.ref.markers.length > 0 || r.ref.keyword}<InterfaceMarks
						of={r.ref}
					/>{:else}Other{/if}
			</dd>
		</div>
		<div>
			<dt>Site</dt>
			<dd><SiteLink name={r.ref.site} region={r.ref.region} /></dd>
		</div>
		<div>
			<dt>Alias</dt>
			<dd>{r.ref.alias || '—'}</dd>
		</div>
		<div>
			<dt>Description</dt>
			<dd>{r.ref.description || '—'}</dd>
		</div>
		<div>
			<dt>Circuit</dt>
			<dd>{[r.ref.carrier, r.ref.carrier_circuit_id].filter(Boolean).join(' · ') || '—'}</dd>
		</div>
		<div>
			<dt>State</dt>
			<dd><PortCell current={r.current} /></dd>
		</div>
		<div>
			<dt>Lifecycle</dt>
			<dd>{r.current.lifecycle}</dd>
		</div>
		<div>
			<dt>ifIndex</dt>
			<dd>{r.if_index ?? '—'}</dd>
		</div>
		<div>
			<dt>Packets in / out</dt>
			<dd><ValueText reading={r.current.in_pps} /> / <ValueText reading={r.current.out_pps} /></dd>
		</div>
		<div>
			<dt>Dropped packets in/out</dt>
			<dd><ValueText reading={r.current.discards} /></dd>
		</div>
		<div>
			<dt>Capacity</dt>
			<dd><CapacityCell current={r.current} /></dd>
		</div>
		<div>
			<dt>Addresses</dt>
			<dd class="mono">{r.addresses.join(', ') || '—'}</dd>
		</div>
		<div>
			<dt>Age</dt>
			<dd><ValueText reading={r.current.age} /></dd>
		</div>
	</dl>
{/snippet}

<DataTable
	{caption}
	{rows}
	{selected}
	{sort}
	{onSort}
	{hideCaption}
	{more}
	rowName={(r) => `${r.ref.device} ${r.ref.name}`}
	rowKey={(r) => r.ref.interface_id}
	columns={[
		...(onSelect
			? [{ id: 'select', header: 'Select', cell: pick, head: onSelectPage && pickAll }]
			: []),
		{ id: 'device', header: 'Device', cell: device },
		{ id: 'name', header: 'Interface', cell: name, sorts: NAME_SORTS },
		{ id: 'alias', header: 'Alias', cell: alias },
		{ id: 'state', header: 'State', cell: state, sorts: STATE_SORTS },
		{
			id: 'in',
			header: 'In',
			cell: inRate,
			numeric: true,
			sorts: [
				{ ...trafficIn, label: 'In' },
				{ ...highest, label: 'higher', name: 'Traffic, the higher direction' }
			]
		},
		{
			id: 'out',
			header: 'Out',
			cell: outRate,
			numeric: true,
			sorts: [{ ...trafficOut, label: 'Out' }]
		},
		{
			id: 'use-in',
			header: 'Use in',
			cell: inUse,
			numeric: true,
			sorts: [
				{ ...useIn, label: 'Use in' },
				{ ...fullest, label: 'higher', name: 'Use, the higher direction' }
			]
		},
		{
			id: 'use-out',
			header: 'Use out',
			cell: outUse,
			numeric: true,
			sorts: [{ ...useOut, label: 'Use out' }]
		},
		{ id: 'errors', header: 'Errors', under: 'in/out', cell: errors, numeric: true },
		{ id: 'capacity', header: 'Capacity', cell: capacity, numeric: true }
	] satisfies Column<InterfaceListRow>[]}
/>
<MarksKey {rows} />

<style>
	.line {
		white-space: nowrap;
	}
	/* The alias has the room that is left, on one line; it is whole in the row that opens. */
	.alias {
		display: grid;
		grid-template-columns: minmax(3.2rem, 1fr);
	}
	.alias span {
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.more {
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem 1.6rem;
		margin: 0;
	}
	.more dt {
		font-size: 0.85em;
		color: var(--ink-secondary);
	}
	.more dd {
		margin: 0;
		overflow-wrap: anywhere;
	}
</style>
