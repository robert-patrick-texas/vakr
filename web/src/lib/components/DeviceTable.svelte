<!--
@component
The device list's columns as 12.3 requires them (UI-005, WEB-T01), two to a cell where they go
together, so that no laptop scrolls the table sideways (E.59 #1).

State is colour, icon, and words together, in few words (E.59 #5). Under it stands what each collector
sees, where several do or a person set one to Off (E.86 #4). The rows keep the API's order:
Attention, then Active, then Offline/Retired, then severity and natural
name (7.7). Sortable headers ask the API for its other orders (name, site,
age). Values from stale evidence say "(stale)" in text; a missing value
says why. `onSelect` adds a labelled checkbox per row for bulk changes
(E.37): every device takes a state (ADR-040); the API refuses a move or a
retirement of a device that a file or hirdir manages (META-020). `hardware` adds the maker's
one name (E.76), the PID and serial number that the device reports (ADR-038, E.46 #67), and the
model that vakr recognizes from the catalog, which links to the list of that model (E.49 #1, #2).

`onSelectPage` puts the box that ticks every row in that column's head (E.59 #11).

Example: `<DeviceTable rows={page.rows} sort="status" onSort={setSort} />`
-->
<script lang="ts">
	import { masterZone } from '#lib/api/session.svelte.ts';
	import type { DeviceRow } from '#lib/api/types.ts';
	import { positionWords } from '#lib/format/status.ts';
	import { formatZoned, shortInstant } from '#lib/format/time.ts';
	import { modelHref } from '#lib/links.ts';
	import { inHalfWidth } from '#lib/state/half-width.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import DataTable from './DataTable.svelte';
	import DeviceName from './DeviceName.svelte';
	import Link from './Link.svelte';
	import PickAll from './PickAll.svelte';
	import SiteLink from './SiteLink.svelte';
	import StatusBadge from './StatusBadge.svelte';
	import ValueText from './ValueText.svelte';
	import type { Column } from './table.ts';

	interface Props {
		rows: DeviceRow[];
		sort?: string | null;
		onSort?: (key: string) => void;
		compact?: boolean;
		caption?: string;
		hideCaption?: boolean;
		/** Selected device UUIDs, with `onSelect`. */
		selected?: string[];
		/** Adds the selection column; called with the box when it changes. */
		onSelect?: (row: DeviceRow, on: boolean, box: HTMLInputElement) => void;
		/** Ticks or clears every row, from the head of the selection column. */
		onSelectPage?: (on: boolean, box: HTMLInputElement) => void;
		/** Adds the maker's one name (E.76), the device's PID and serial number, and the model. */
		hardware?: boolean;
	}

	const {
		rows,
		sort = null,
		onSort,
		compact = false,
		caption = 'Devices',
		hideCaption = false,
		selected = [],
		onSelect,
		onSelectPage,
		hardware = false
	}: Props = $props();

	/** Nobody scrolls a wall: it leaves out the collector and the interval (E.59 #13). */
	const kiosk = inKiosk();
	/** A section of half the width has the state, the place and the ping alone (E.63 #5). */
	const half = inHalfWidth();
</script>

{#snippet pick(r: DeviceRow)}
	<input
		type="checkbox"
		aria-label="Select {r.name}"
		checked={selected.includes(r.device_id)}
		onchange={(e) => onSelect?.(r, e.currentTarget.checked, e.currentTarget)}
	/>
{/snippet}

{#snippet pickAll()}
	<PickAll
		keys={rows.map((r) => r.device_id)}
		{selected}
		onChange={(on, box) => onSelectPage?.(on, box)}
	/>
{/snippet}

{#snippet status(r: DeviceRow)}
	{const seen = $derived(r.positions.filter((p) => p.age.value !== null || p.mode === 'off'))}
	<StatusBadge color={r.status.color} icon={r.status.icon} label={r.status.label} narrow />
	{#if r.status_since && r.status.color !== 'green'}
		<div class="small" title={formatZoned(r.status_since, masterZone())}>
			since {shortInstant(r.status_since, masterZone())}
		</div>
	{/if}
	{#if seen.length > 1}
		<div class="positions small">
			{#each seen as p (p.collector_id)}
				<span>{p.position}: {positionWords(p)}</span>
			{/each}
		</div>
	{/if}
{/snippet}
{#snippet name(r: DeviceRow)}
	<DeviceName id={r.device_id} name={r.name} />
	<div class="mono small">{r.address}</div>
{/snippet}
{#snippet site(r: DeviceRow)}
	{#if r.site.value === null}<ValueText reading={r.site} />{:else}
		<SiteLink
			name={String(r.site.value)}
			region={r.region.value === null ? null : String(r.region.value)}
		/>
	{/if}
	{#if r.region.value !== null}<div class="small muted">{r.region.text}</div>{/if}
{/snippet}
{#snippet icmp(r: DeviceRow)}
	<ValueText reading={r.icmp} />
	<div class="small"><ValueText reading={r.loss} /> loss</div>
{/snippet}
{#snippet snmp(r: DeviceRow)}
	<ValueText reading={r.snmp} />
	<div class="small"><ValueText reading={r.uptime} /></div>
{/snippet}
{#snippet interfaces(r: DeviceRow)}<ValueText reading={r.interfaces} />{/snippet}
{#snippet lastPoll(r: DeviceRow)}
	<span title={r.last_poll.value === null ? r.last_poll.reason : undefined}>
		{r.last_poll.text}
	</span>
	<div class="small"><ValueText reading={r.age} />, <ValueText reading={r.freshness} /></div>
{/snippet}
{#snippet collector(r: DeviceRow)}
	<ValueText reading={r.collector} />
	<div class="small"><ValueText reading={r.interval} /></div>
	{#if hardware}<div class="small">{r.tags.join(', ')}</div>{/if}
{/snippet}
{#snippet tags(r: DeviceRow)}{r.tags.join(', ') || '—'}{/snippet}
{#snippet observed(reading: DeviceRow['observed_pid'])}
	{#if reading?.value === null}<ValueText {reading} />
	{:else if reading}<span class="seen" title={reading.text}>{reading.text}</span>
	{:else}—{/if}
{/snippet}
{#snippet vendor(r: DeviceRow)}
	{@render observed(r.observed_vendor)}
	<div class="small">{@render observed(r.observed_pid)}</div>
{/snippet}
{#snippet model(r: DeviceRow)}
	{#if r.observed_catalog_entry_hid && r.observed_model}
		<Link href={modelHref(r.observed_catalog_entry_hid)}>{@render observed(r.observed_model)}</Link>
	{:else}{@render observed(r.observed_model)}{/if}
	<div class="small">{@render observed(r.observed_serial_number)}</div>
{/snippet}

{const polled = $derived([
	{
		id: 'interfaces',
		header: 'Interfaces',
		under: 'Active/total',
		cell: interfaces,
		numeric: true
	},
	{
		id: 'last',
		header: 'Last poll',
		under: 'Evidence age',
		cell: lastPoll,
		sorts: [
			{
				key: 'age',
				label: 'Evidence age',
				direction: 'descending',
				words: 'never observed and oldest first'
			}
		]
	},
	...(kiosk
		? []
		: [
				{
					id: 'collector',
					header: 'Collector',
					under: hardware ? 'Interval, tags' : 'Interval',
					cell: collector
				}
			]),
	...(hardware ? [] : [{ id: 'tags', header: 'Tags', cell: tags }])
] satisfies Column<DeviceRow>[])}
<!-- The table builds its columns once, so a change of `hardware` builds a new one. -->
{#key hardware}
	<DataTable
		{caption}
		{rows}
		{selected}
		{sort}
		{onSort}
		{compact}
		{hideCaption}
		rowKey={(r) => r.device_id}
		columns={[
			...(onSelect
				? [{ id: 'select', header: 'Select', cell: pick, head: onSelectPage && pickAll }]
				: []),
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
				under: 'Poll address',
				cell: name,
				sortKey: 'name',
				sortDirection: 'ascending',
				sortWords: 'A to Z'
			},
			{
				id: 'site',
				header: 'Site',
				under: 'Region',
				cell: site,
				sortKey: 'site',
				sortDirection: 'ascending',
				sortWords: 'A to Z, devices without a site last'
			},
			...(hardware
				? [
						{ id: 'vendor', header: 'Vendor', under: 'PID', cell: vendor },
						{ id: 'model', header: 'Model', under: 'Serial', cell: model }
					]
				: []),
			{ id: 'icmp', header: 'ICMP', under: 'Loss', cell: icmp },
			{ id: 'snmp', header: 'SNMP', under: 'Agent uptime', cell: snmp },
			...(half ? [] : polled)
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
	/* Text from a device: a long one is cut with "…" after three lines, and kept whole in the title. */
	.seen {
		display: -webkit-box;
		min-width: 4.5rem;
		max-width: 11rem;
		overflow: hidden;
		overflow-wrap: anywhere;
		-webkit-box-orient: vertical;
		-webkit-line-clamp: 3;
		line-clamp: 3;
	}
</style>
