<!--
@component
Interfaces on the wall's overview, one line to each: the device and the port, its state, and the use in
and out (UI-008, UI-013, DASH-002; Appendix E.62 #26). The names give way before the state and the use:
each is cut in its middle, and the port goes under a long device name where the block is narrow.

Example: `<WallPorts title="WAN circuits, fullest first" rows={o.wan.rows} total={o.wan.total} circuits />`
-->
<script lang="ts">
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import FromCollector from '#lib/components/FromCollector.svelte';
	import MarksKey from '#lib/components/MarksKey.svelte';
	import MiddleCut from '#lib/components/MiddleCut.svelte';
	import PortCell from '#lib/components/PortCell.svelte';
	import UsePercent from '#lib/components/UsePercent.svelte';
	import WallBlock from './WallBlock.svelte';

	interface Props {
		title: string;
		rows: InterfaceListRow[];
		/** How many there are in all. */
		total: number;
		/** Names the circuit instead of the port, in a column of its own. */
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
				{#if circuits}<th scope="col">Device</th>{/if}
				<th scope="col">{circuits ? 'Circuit' : 'Device and interface'}</th>
				<th scope="col">State</th>
				<th scope="col">Use in</th>
				<th scope="col">Use out</th>
			</tr>
		</thead>
		<tbody>
			{#each rows as row (row.ref.interface_id)}
				<tr data-fit>
					{#if circuits}
						<td class="cut">
							<div class="named">
								<MiddleCut text={row.ref.device} />
								<FromCollector position={row.position} />
							</div>
						</td>
						<td class="cut"><MiddleCut text={nameOf(row)} of="circuit" /></td>
					{:else}
						<td class="cut both">
							<div>
								<MiddleCut text={row.ref.device} />
								<span class="port">{nameOf(row)}</span>
								<FromCollector position={row.position} />
							</div>
						</td>
					{/if}
					<td class="whole"><PortCell current={row.current} brief /></td>
					<td class="num"><UsePercent reading={row.current.in_util} side="in" agedRow /></td>
					<td class="num"><UsePercent reading={row.current.out_util} side="out" /></td>
				</tr>
			{/each}
		</tbody>
	</table>
</WallBlock>

<style>
	/* The names share what the state and the use leave, and give way first: they are cut, never those. */
	.cut {
		width: 50%;
		max-width: 0;
		overflow: hidden;
		white-space: nowrap;
	}
	.named {
		display: flex;
		gap: 0 0.4em;
	}
	.named > :global(.cut) {
		flex: 0 1 auto;
	}
	.both {
		width: 100%;
	}
	.both div {
		display: flex;
		flex-wrap: wrap;
		gap: 0 0.6em;
	}
	.port {
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.whole,
	.num {
		white-space: nowrap;
	}
	.foot {
		font-size: 0.8em;
	}
</style>
