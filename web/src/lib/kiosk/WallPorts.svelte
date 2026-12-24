<!--
@component
Interfaces on the wall's overview, one line to each: the device and the port, its state, and the use in
and out (UI-008, UI-013, DASH-002; Appendix E.62 #26).

Example: `<WallPorts title="WAN circuits, fullest first" rows={o.wan.rows} total={o.wan.total} circuits />`
-->
<script lang="ts">
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import DeviceName from '#lib/components/DeviceName.svelte';
	import MarksKey from '#lib/components/MarksKey.svelte';
	import PortCell from '#lib/components/PortCell.svelte';
	import UsePercent from '#lib/components/UsePercent.svelte';
	import WallBlock from './WallBlock.svelte';

	interface Props {
		title: string;
		rows: InterfaceListRow[];
		/** How many there are in all. */
		total: number;
		/** Names the circuit instead of the port. */
		circuits?: boolean;
	}

	const { title, rows, total, circuits = false }: Props = $props();

	/**
	 * What a line calls the interface.
	 *
	 * @param row - The interface.
	 * @returns Such as `ACME, ACME-1001`, or `Gi0/0/3`.
	 */
	function nameOf(row: InterfaceListRow): string {
		const { carrier, carrier_circuit_id: circuit, name } = row.ref;
		return (circuits && [carrier, circuit].filter(Boolean).join(', ')) || name;
	}
</script>

{#snippet foot()}<div class="foot"><MarksKey {rows} counts={false} /></div>{/snippet}

<WallBlock {title} more={total - rows.length} {foot}>
	{#if rows.length === 0}<p>None.</p>{/if}
	<table class="density-compact">
		<caption class="sr-only">{title}</caption>
		<thead class="sr-only">
			<tr>
				<th scope="col">Device</th>
				<th scope="col">Interface</th>
				<th scope="col">State</th>
				<th scope="col">Use in</th>
				<th scope="col">Use out</th>
			</tr>
		</thead>
		<tbody>
			{#each rows as row (row.ref.interface_id)}
				<tr data-fit>
					<td><DeviceName id={row.ref.device_id} name={row.ref.device} /></td>
					<td class="cut">{nameOf(row)}</td>
					<td><PortCell current={row.current} brief /></td>
					<td class="num"><UsePercent reading={row.current.in_util} side="in" /></td>
					<td class="num"><UsePercent reading={row.current.out_util} side="out" /></td>
				</tr>
			{/each}
		</tbody>
	</table>
</WallBlock>

<style>
	/* The port gives way before the device's name does. */
	.cut {
		max-width: 11em;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.foot {
		font-size: 0.8em;
	}
</style>
