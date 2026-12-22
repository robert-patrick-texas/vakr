<!--
@component
The device list's columns as 12.3 requires them (UI-005, WEB-T01).

State is colour, icon, and words together; the rows keep the API's order:
Attention, then Active, then Offline/Retired, then severity and natural
name (7.7). Sortable headers ask the API for its other orders (name, site,
age). Values from stale evidence say "(stale)" in text; a missing value
says why. `onSelect` adds a labelled checkbox per row for bulk changes
(E.37): every device takes a state (ADR-040); the API refuses a move or a
retirement of a device that a file or hirdir manages (META-020). `hardware` adds the vendor,
PID and serial number that the device reports (ADR-038, E.46 #67), and the model that vakr
recognizes from the catalog, which links to the list of that model (E.49 #1, #2).

Example: `<DeviceTable rows={page.rows} sort="status" onSort={setSort} />`
-->
<script lang="ts">
	import type { DeviceRow } from '#lib/api/types.ts';
	import { deviceHref, modelHref } from '#lib/links.ts';
	import DataTable from './DataTable.svelte';
	import Link from './Link.svelte';
	import ReadingText from './ReadingText.svelte';
	import StatusBadge from './StatusBadge.svelte';
	import type { Column } from './table.ts';

	interface Props {
		rows: DeviceRow[];
		sort?: string | null;
		onSort?: (key: string) => void;
		compact?: boolean;
		caption?: string;
		/** Selected device UUIDs, with `onSelect`. */
		selected?: string[];
		/** Adds the selection column; called when a row's checkbox changes. */
		onSelect?: (row: DeviceRow, on: boolean) => void;
		/** Adds the vendor, PID and serial number that the device reports, and the model. */
		hardware?: boolean;
	}

	const {
		rows,
		sort = null,
		onSort,
		compact = false,
		caption = 'Devices',
		selected = [],
		onSelect,
		hardware = false
	}: Props = $props();
</script>

{#snippet pick(r: DeviceRow)}
	<input
		type="checkbox"
		aria-label="Select {r.name}"
		checked={selected.includes(r.device_id)}
		onchange={(e) => onSelect?.(r, e.currentTarget.checked)}
	/>
{/snippet}

{#snippet status(r: DeviceRow)}
	{const seen = $derived(r.positions.filter((p) => p.age.value !== null))}
	<StatusBadge color={r.status.color} icon={r.status.icon} label={r.status.label} small />
	{#if seen.length > 1}
		<div class="positions small">
			{#each seen as p (p.collector_id)}
				<span>{p.position}: {p.status.icon} {p.status.label}</span>
			{/each}
		</div>
	{/if}
{/snippet}
{#snippet name(r: DeviceRow)}<Link href={deviceHref(r.device_id)}>{r.name}</Link>{/snippet}
{#snippet address(r: DeviceRow)}<span class="mono">{r.address}</span>{/snippet}
{#snippet site(r: DeviceRow)}
	<ReadingText reading={r.site} compact />
	{#if r.region.value !== null}<div class="small muted">{r.region.text}</div>{/if}
{/snippet}
{#snippet icmp(r: DeviceRow)}
	<ReadingText reading={r.icmp} compact />
	<div class="small"><ReadingText reading={r.loss} compact /> loss</div>
{/snippet}
{#snippet snmp(r: DeviceRow)}<ReadingText reading={r.snmp} compact />{/snippet}
{#snippet uptime(r: DeviceRow)}<ReadingText reading={r.uptime} compact />{/snippet}
{#snippet interfaces(r: DeviceRow)}<ReadingText reading={r.interfaces} compact />{/snippet}
{#snippet lastPoll(r: DeviceRow)}<ReadingText reading={r.last_poll} compact />{/snippet}
{#snippet age(r: DeviceRow)}
	<ReadingText reading={r.age} compact />
	<div class="small"><ReadingText reading={r.freshness} compact /></div>
{/snippet}
{#snippet collector(r: DeviceRow)}<ReadingText reading={r.collector} compact />{/snippet}
{#snippet tags(r: DeviceRow)}{r.tags.join(', ') || '—'}{/snippet}
{#snippet interval(r: DeviceRow)}<ReadingText reading={r.interval} compact />{/snippet}
{#snippet observed(reading: DeviceRow['observed_pid'])}
	{#if reading}<span class="seen" title={reading.value === null ? undefined : reading.text}>
			<ReadingText {reading} compact />
		</span>{:else}—{/if}
{/snippet}
{#snippet vendor(r: DeviceRow)}{@render observed(r.observed_vendor)}{/snippet}
{#snippet pid(r: DeviceRow)}{@render observed(r.observed_pid)}{/snippet}
{#snippet serial(r: DeviceRow)}{@render observed(r.observed_serial_number)}{/snippet}
{#snippet model(r: DeviceRow)}
	{#if r.observed_catalog_entry_hid && r.observed_model}
		<Link href={modelHref(r.observed_catalog_entry_hid)}>{@render observed(r.observed_model)}</Link>
	{:else}{@render observed(r.observed_model)}{/if}
{/snippet}

<!-- The table builds its columns once, so a change of `hardware` builds a new one. -->
{#key hardware}
	<DataTable
		{caption}
		{rows}
		{selected}
		{sort}
		{onSort}
		{compact}
		rowKey={(r) => r.device_id}
		columns={[
			...(onSelect ? [{ id: 'select', header: 'Select', cell: pick }] : []),
			{
				id: 'status',
				header: 'State',
				cell: status,
				sortKey: 'status',
				sortDirection: 'ascending',
				sortWords: 'Attention first, then Active, then Offline'
			},
			{
				id: 'name',
				header: 'Name',
				cell: name,
				sortKey: 'name',
				sortDirection: 'ascending',
				sortWords: 'A to Z'
			},
			{ id: 'address', header: 'Poll address', cell: address },
			...(hardware
				? [
						{ id: 'vendor', header: 'Vendor', cell: vendor },
						{ id: 'pid', header: 'PID', cell: pid },
						{ id: 'serial', header: 'Serial', cell: serial },
						{ id: 'model', header: 'Model', cell: model }
					]
				: []),
			{
				id: 'site',
				header: 'Site',
				cell: site,
				sortKey: 'site',
				sortDirection: 'ascending',
				sortWords: 'A to Z, devices without a site last'
			},
			{ id: 'icmp', header: 'ICMP / loss', cell: icmp },
			{ id: 'snmp', header: 'SNMP', cell: snmp },
			{ id: 'uptime', header: 'Agent uptime', cell: uptime, numeric: true },
			{ id: 'interfaces', header: 'Interfaces active/total', cell: interfaces, numeric: true },
			{ id: 'last', header: 'Last poll', cell: lastPoll },
			{
				id: 'age',
				header: 'Evidence age',
				cell: age,
				numeric: true,
				sortKey: 'age',
				sortDirection: 'descending',
				sortWords: 'never observed and oldest first'
			},
			{ id: 'collector', header: 'Collector', cell: collector },
			{ id: 'tags', header: 'Tags', cell: tags },
			{ id: 'interval', header: 'Interval', cell: interval, numeric: true }
		] satisfies Column<DeviceRow>[]}
	/>
{/key}

<style>
	.small {
		font-size: 0.85em;
	}
	.positions {
		display: grid;
		margin-top: 0.15rem;
	}
	/* Text from a device: a long one is cut with "…" on screen, and kept whole in the title. */
	.seen {
		display: inline-block;
		max-width: 16rem;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
		vertical-align: top;
	}
</style>
