<!--
@component
The top use or the top errors on the wall's overview, one line to each interface (DASH-003, DASH-004,
UI-013; Appendix E.62 #26).

Example: `<WallRanking kind="errors" view={o.top_errors} />`
-->
<script lang="ts">
	import type { ErrorRanking, UtilizationRanking } from '#lib/api/types.ts';
	import { dropsText } from '#lib/format/drops.ts';
	import { count, percent } from '#lib/format/units.ts';
	import FromCollector from '#lib/components/FromCollector.svelte';
	import MiddleCut from '#lib/components/MiddleCut.svelte';
	import WallBlock from './WallBlock.svelte';

	type Props =
		{ kind: 'utilization'; view: UtilizationRanking } | { kind: 'errors'; view: ErrorRanking };

	const props: Props = $props();
	const rows = $derived(
		props.kind === 'utilization'
			? props.view.rows.map((r) => ({
					ref: r.interface,
					position: r.position,
					first: percent(r.in_p95_pct),
					second: percent(r.out_p95_pct)
				}))
			: props.view.rows.map((r) => ({
					ref: r.interface,
					position: r.position,
					first: count(r.errors),
					second: dropsText(r)
				}))
	);
	const title = $derived(
		props.kind === 'utilization'
			? `Top use p95, ${props.view.window_name}`
			: `Top errors, ${props.view.window_name}`
	);
</script>

<WallBlock {title}>
	{#if !props.view.available}
		<p>Not available: {props.view.reason ?? 'telemetry cannot be read'}</p>
	{:else if rows.length === 0}
		<p>No interface qualifies in this window.</p>
	{/if}
	<table class="density-compact">
		<caption class="sr-only">{title}</caption>
		<thead class="sr-only">
			<tr>
				<th scope="col">Interface</th>
				<th scope="col">{props.kind === 'utilization' ? 'In' : 'Errors'}</th>
				<th scope="col">{props.kind === 'utilization' ? 'Out' : 'Drops'}</th>
			</tr>
		</thead>
		<tbody>
			{#each rows as { ref, position, first, second } (ref.interface_id)}
				<tr data-fit>
					<td class="cut">
						<div class="both">
							<MiddleCut text={ref.device} />
							<span class="port">{ref.name}</span>
							<FromCollector {position} />
						</div>
					</td>
					<td class="num">{first}</td>
					<td class="num">{second}</td>
				</tr>
			{/each}
		</tbody>
	</table>
</WallBlock>

<style>
	table {
		table-layout: auto;
	}
	.cut {
		width: 100%;
		max-width: 0;
	}
	/* The port is whole. It stands beside its device, and under a long name. */
	.both {
		display: flex;
		flex-wrap: wrap;
		gap: 0 0.4em;
	}
	.both > :global(.cut) {
		flex: 0 1 auto;
	}
	.port {
		flex: none;
	}
	.num {
		white-space: nowrap;
	}
</style>
