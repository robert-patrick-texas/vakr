<!--
@component
WAN circuits with carrier, carrier circuit ID, capacity, and current use (DASH-002, UI-008).

Shared by the WAN page and its kiosk dashboard; on a kiosk display the
device and interface names are plain text (UI-013). Every value is the
API's `Reading`, so a missing rate says why, never 0. Use over the capacity
has a mark and words (E.54 #4). A site has its region's
path under it, because two sites may share a name (META-015).

Example: `<WanTable rows={page.rows} position={page.position} />`
-->
<script lang="ts">
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { deviceHref, interfaceHref } from '#lib/links.ts';
	import { inKiosk, scrollRegion } from '#lib/state/kiosk-context.ts';
	import CapacityText from './CapacityText.svelte';
	import Link from './Link.svelte';
	import OverCapacity from './OverCapacity.svelte';
	import ReadingText from './ReadingText.svelte';

	type Circuit = InterfaceListRow;

	interface Props {
		rows: Circuit[];
		/** The position the current values come from. */
		position: string;
	}

	const { rows, position }: Props = $props();
	const kiosk = inKiosk();
</script>

<div class="table-wrap" {...scrollRegion(kiosk, 'WAN circuits')}>
	<table class="density-compact">
		<caption>WAN circuits (current values from {position})</caption>
		<thead>
			<tr>
				<th scope="col">Circuit</th>
				<th scope="col">Carrier</th>
				<th scope="col">Device and interface</th>
				<th scope="col">Site</th>
				<th scope="col">Capacity</th>
				<th scope="col" class="num">In / out</th>
				<th scope="col" class="num">Util. in / out</th>
				<th scope="col">Admin/oper</th>
				<th scope="col" class="num">Age</th>
			</tr>
		</thead>
		<tbody>
			{#each rows as r (r.ref.interface_id)}
				<tr>
					<th scope="row">{r.ref.carrier_circuit_id ?? '—'}</th>
					<td>{r.ref.carrier ?? '—'}</td>
					<td>
						<Link href={deviceHref(r.ref.device_id)}>{r.ref.device}</Link>
						<Link href={interfaceHref(r.ref.interface_id, { from: '/wan' })}>{r.ref.name}</Link>
					</td>
					<td>
						{r.ref.site ?? '—'}
						{#if r.ref.region}<div class="region muted">{r.ref.region}</div>{/if}
					</td>
					<td><CapacityText current={r.current} compact /></td>
					<td class="num">
						<ReadingText reading={r.current.in_rate} compact />&nbsp;/
						<ReadingText reading={r.current.out_rate} compact />
					</td>
					<td class="num">
						<ReadingText reading={r.current.in_util} compact />&nbsp;/
						<ReadingText reading={r.current.out_util} compact />
						<OverCapacity use={[r.current.in_util.value, r.current.out_util.value]} />
					</td>
					<td><ReadingText reading={r.current.state} compact /></td>
					<td class="num"><ReadingText reading={r.current.age} compact /></td>
				</tr>
			{/each}
		</tbody>
	</table>
</div>

<style>
	.region {
		font-size: 0.85em;
	}
</style>
