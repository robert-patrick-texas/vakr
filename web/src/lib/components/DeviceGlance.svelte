<!--
@component
One device of a site at a glance: its state, a line of facts, its pings and its delay, and its first
interfaces (UI-003, UI-006, MPOS-008; Appendix E.62 #11).

It stands at the right of the list, or under the row that was pressed. **Open device** goes to its page,
and the time range goes along.

Example: `<DeviceGlance {row} {params} />`
-->
<script lang="ts">
	import { page } from '$app/state';
	import { createQuery, useQueryClient } from '@tanstack/svelte-query';
	import { masterZone } from '#lib/api/session.svelte.ts';
	import type { DeviceRow } from '#lib/api/types.ts';
	import { downWords, sinceWords } from '#lib/format/since.ts';
	import NoteInPlace from '#lib/inventory/NoteInPlace.svelte';
	import { deviceNotes } from '#lib/inventory/notes.ts';
	import { deviceHref } from '#lib/links.ts';
	import { deviceInterfacesQuery } from '#lib/query/reads.ts';
	import type { GraphParams } from '#lib/query/reads-history.ts';
	import { deviceRecordQuery } from '#lib/query/reads-inventory.ts';
	import { kindOf } from '#lib/sites/groups.ts';
	import { noteOf, pageState } from '#lib/state/page-state.ts';
	import { keptRange } from '#lib/state/range.ts';
	import InterfaceTable from './InterfaceTable.svelte';
	import PageStatus from './PageStatus.svelte';
	import ReachabilitySection from './ReachabilitySection.svelte';
	import StatusBadge from './StatusBadge.svelte';

	/** Interfaces beside a chosen device (E.62). */
	const FIRST = 4;

	interface Props {
		row: DeviceRow;
		params: GraphParams;
	}

	const { row, params }: Props = $props();
	const record = createQuery(() => deviceRecordQuery(row.device_id));
	const notes = deviceNotes(useQueryClient(), () => row.device_id);
	const interfaces = createQuery(() => deviceInterfacesQuery(row.device_id, { limit: FIRST }));
	const shown = $derived(pageState(interfaces, { isEmpty: (d) => d.rows.length === 0 }));
	const since = $derived.by(() => {
		const now = new Date();
		if (row.status.color === 'red')
			return downWords(row.status_since, undefined, masterZone(), now);
		return sinceWords(row.status_since, masterZone(), now);
	});
	const href = $derived(deviceHref(row.device_id, keptRange(page.url.searchParams)));
</script>

<section class="glance" aria-label={row.name} data-glance={row.name}>
	<div class="row">
		<h3>{row.name}</h3>
		<StatusBadge color={row.status.color} icon={row.status.icon} label={row.status.label} small />
		{#if since}<span class="small">{since}</span>{/if}
		<a class="t-button open" {href}>Open device</a>
	</div>
	<p class="facts small">
		<span class="mono">{row.address}</span>
		<span>{kindOf(row).replaceAll('-', ' ')}</span>
		<span>loss {row.loss.text}, delay {row.latency.text}</span>
		{#if row.operator}<span>{row.operator}</span>{/if}
		<span>
			tags
			{#if record.data}
				<NoteInPlace note="tags" of={row.name} record={record.data} {notes} />
			{:else}{row.tags.join(', ') || '—'}{/if}
		</span>
		<span>
			comment:
			{#if record.data}
				<NoteInPlace note="comment" of={row.name} record={record.data} {notes} />
			{:else}{noteOf(pageState(record), () => '')}{/if}
		</span>
	</p>
	<ReachabilitySection deviceId={row.device_id} {params} drawing="line" />
	<PageStatus state={shown} label="Interfaces" emptyText="vakr knows no interface of this device.">
		{#snippet children(d)}
			<InterfaceTable
				caption="The first interfaces of {row.name}"
				hideCaption
				rows={d.rows}
				compact
			/>
			{#if (d.page.total ?? 0) > d.rows.length}
				<p class="small"><a {href}>All {d.page.total} interfaces</a></p>
			{/if}
		{/snippet}
	</PageStatus>
</section>

<style>
	.glance {
		min-width: 0;
	}
	.row {
		gap: 0.2rem 0.7rem;
	}
	h3 {
		margin: 0;
		font-size: 1.1rem;
		overflow-wrap: anywhere;
	}
	.open {
		margin-left: auto;
		padding: 0.15rem 0.6rem;
	}
	.small {
		font-size: 0.87rem;
	}
	.facts {
		display: flex;
		flex-wrap: wrap;
		gap: 0 0.9rem;
		margin: 0.15rem 0 0.3rem;
		color: var(--ink-secondary);
	}
</style>
