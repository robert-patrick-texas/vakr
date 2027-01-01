<!--
@component
A pinned-interfaces widget's table, in the admin's order (UI-004).

Each pinned interface keeps its row. A live one shows its current values
from the API (`Reading`: a missing rate says why, never 0), with its state and its use as
the interface lists word them (E.59 #3, #6); a retired one
shows its names and "retired"; one that no longer exists says so. Nothing
disappears silently. On a kiosk display names are plain text and the
table's scroll area takes keyboard focus (`scrollRegion`).

Example: `<PinnedTable title="Uplinks" entries={widget.entries} />`
-->
<script lang="ts">
	import type { PinnedEntry } from '#lib/api/types.ts';
	import { interfaceHref } from '#lib/links.ts';
	import { inKiosk, scrollRegion } from '#lib/state/kiosk-context.ts';
	import AgeCell from '#lib/components/AgeCell.svelte';
	import DeviceName from '#lib/components/DeviceName.svelte';
	import ErrorsCell from '#lib/components/ErrorsCell.svelte';
	import FromCollector from '#lib/components/FromCollector.svelte';
	import Link from '#lib/components/Link.svelte';
	import PortLabel from '#lib/components/PortLabel.svelte';
	import MarksKey from '#lib/components/MarksKey.svelte';
	import PortCell from '#lib/components/PortCell.svelte';
	import UsePercent from '#lib/components/UsePercent.svelte';
	import ValueText from '#lib/components/ValueText.svelte';

	interface Props {
		title: string;
		entries: PinnedEntry[];
	}

	const { title, entries }: Props = $props();
	const kiosk = inKiosk();
</script>

<div class="table-wrap" {...scrollRegion(kiosk, title)}>
	<table class="density-compact">
		<caption class="sr-only">{title}</caption>
		<thead>
			<tr>
				<th scope="col">Interface</th>
				<th scope="col">State</th>
				<th scope="col" class="num">In bit/s</th>
				<th scope="col" class="num">Out bit/s</th>
				<th scope="col" class="num">Use in / out</th>
				<th scope="col" class="num">Errors, drops</th>
				<th scope="col" class="num">Age</th>
			</tr>
		</thead>
		<tbody>
			{#each entries as e (e.interface_id)}
				<tr data-pinned={e.note ?? 'live'}>
					{#if e.row}
						{const r = $derived(e.row)}
						<th scope="row" class="stacked">
							<DeviceName id={r.ref.device_id} name={r.ref.device} />
							<Link href={interfaceHref(r.ref.interface_id)}>{r.ref.name}</Link>
							<FromCollector position={r.position} />
							{#if r.ref.alias}<div class="muted small">{r.ref.alias}</div>{/if}
						</th>
						<td><PortCell current={r.current} /></td>
						<td class="num"><ValueText reading={r.current.in_rate} agedRow /></td>
						<td class="num"><ValueText reading={r.current.out_rate} agedRow /></td>
						<td class="num">
							<UsePercent reading={r.current.in_util} side="in" agedRow /> /
							<UsePercent reading={r.current.out_util} side="out" agedRow />
						</td>
						<td class="num"><ErrorsCell current={r.current} /></td>
						<td class="num"><AgeCell reading={r.current.age} /></td>
					{:else}
						<th scope="row">
							{#if e.ref}<PortLabel device={e.ref.device} port={e.ref.name} />{:else}Interface
								<span class="mono small">{e.interface_id.slice(0, 8)}</span>{/if}
						</th>
						<td colspan="6" class="muted">
							{e.note === 'retired'
								? 'Retired: no current values. An admin can remove it from this dashboard.'
								: 'No longer exists. An admin can remove it from this dashboard.'}
						</td>
					{/if}
				</tr>
			{/each}
		</tbody>
	</table>
</div>
<MarksKey rows={entries.flatMap((e) => (e.row ? [e.row] : []))} />

<style>
	.small {
		font-size: 0.85em;
	}
	/* The device's name never wraps; the interface goes under it where the row has no room. */
	tbody th {
		white-space: normal;
	}
</style>
