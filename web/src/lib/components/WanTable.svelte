<!--
@component
WAN circuits with carrier, carrier circuit ID, capacity, and current use (DASH-002, UI-008).

Shared by the WAN page and its kiosk dashboard; on a kiosk display the
device and interface names are plain text (UI-013). Every value is the
API's `Reading`, so a missing rate says why, never 0. A use from 80% and from 95% has
a mark, and a small bar stands beside each (E.59 #3, #8); a wall has no room for the bars
(E.59 #13). A site has its region's
path under it, because two sites may share a name (META-015). `graph` adds the last 24
hours of each row, which the page draws; a kiosk has no graph.

Example: `<WanTable rows={page.rows} position={page.position} sort={WAN_SORT} />`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { STATE_SORTS, TRAFFIC_SORTS, WAN_USE_SORTS } from '#lib/format/interfaces.ts';
	import { interfaceHref } from '#lib/links.ts';
	import { RECENT_LABEL } from '#lib/query/reads-history.ts';
	import { inHalfWidth } from '#lib/state/half-width.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import AgeCell from './AgeCell.svelte';
	import CapacityCell from './CapacityCell.svelte';
	import DataTable from './DataTable.svelte';
	import DeviceName from './DeviceName.svelte';
	import ErrorsCell from './ErrorsCell.svelte';
	import Link from './Link.svelte';
	import MarksKey from './MarksKey.svelte';
	import PortCell from './PortCell.svelte';
	import SiteLink from './SiteLink.svelte';
	import UsePercent from './UsePercent.svelte';
	import ValueText from './ValueText.svelte';
	import type { Column } from './table.ts';

	type Circuit = InterfaceListRow;

	interface Props {
		rows: Circuit[];
		/** The position the current values come from. */
		position: string;
		sort?: string | null;
		onSort?: (key: string) => void;
		hideCaption?: boolean;
		/** Adds the recent graph column; draws one row's graph (DASH-001). */
		graph?: Snippet<[Circuit]>;
	}

	const { rows, position, sort = null, onSort, hideCaption = false, graph }: Props = $props();
	const kiosk = inKiosk();
	/** A section of half the width has room for the circuit and what it does (E.63 #5). */
	const half = inHalfWidth();
	const bar = !kiosk && !half;
</script>

{#snippet circuit(r: Circuit)}
	<strong>{r.ref.carrier_circuit_id ?? '—'}</strong>
	<div class="small">{r.ref.carrier ?? '—'}</div>
{/snippet}
{#snippet site(r: Circuit)}
	<SiteLink name={r.ref.site} region={r.ref.region} />
	{#if r.ref.region}<div class="small muted">{r.ref.region}</div>{/if}
{/snippet}
{#snippet port(r: Circuit)}
	<div class="link"><DeviceName id={r.ref.device_id} name={r.ref.device} /></div>
	<div class="link">
		<Link href={interfaceHref(r.ref.interface_id, { from: '/wan' })}>{r.ref.name}</Link>
	</div>
{/snippet}
{#snippet state(r: Circuit)}<PortCell current={r.current} />{/snippet}
{#snippet traffic(r: Circuit)}
	<div><ValueText reading={r.current.in_rate} side="in" agedRow /></div>
	<div><ValueText reading={r.current.out_rate} side="out" agedRow /></div>
{/snippet}
{#snippet use(r: Circuit)}
	<div><UsePercent reading={r.current.in_util} side="in" {bar} agedRow /></div>
	<div><UsePercent reading={r.current.out_util} side="out" {bar} agedRow /></div>
{/snippet}
{#snippet errors(r: Circuit)}<ErrorsCell current={r.current} />{/snippet}
{#snippet capacity(r: Circuit)}<CapacityCell current={r.current} />{/snippet}
{#snippet age(r: Circuit)}<AgeCell reading={r.current.age} />{/snippet}

<DataTable
	caption="WAN circuits (current values from {position})"
	{rows}
	{sort}
	{onSort}
	{hideCaption}
	compact
	rowKey={(r) => r.ref.interface_id}
	columns={[
		{
			id: 'circuit',
			header: 'Circuit',
			under: 'Carrier',
			cell: circuit,
			rowHeader: true
		},
		...(half ? [] : [{ id: 'site', header: 'Site', under: 'Region', cell: site }]),
		{
			id: 'port',
			header: 'Device',
			under: 'Interface',
			cell: port,
			sortKey: 'name',
			sortDirection: 'ascending',
			sortWords: 'A to Z'
		},
		{ id: 'state', header: 'State', cell: state, sorts: STATE_SORTS },
		{
			id: 'traffic',
			header: 'Traffic',
			under: 'in / out',
			cell: traffic,
			numeric: true,
			sorts: TRAFFIC_SORTS
		},
		{ id: 'use', header: 'Use', under: 'in / out', cell: use, numeric: true, sorts: WAN_USE_SORTS },
		...(graph ? [{ id: 'recent', header: RECENT_LABEL, cell: graph }] : []),
		{ id: 'errors', header: 'Errors', under: 'Drops', cell: errors, numeric: true },
		...(half ? [] : [{ id: 'capacity', header: 'Capacity', under: 'Source', cell: capacity }]),
		{ id: 'age', header: 'Age', cell: age, numeric: true }
	] satisfies Column<Circuit>[]}
/>
<MarksKey {rows} />

<style>
	.small {
		font-size: 0.85em;
	}
	/* Two links, one above the other: each is at least 24 px high (WCAG 2.5.8). */
	.link :global(a) {
		display: inline-block;
		min-height: 24px;
	}
</style>
