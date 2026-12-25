<!--
@component
The facts of a plot as a table, closed under it (Appendix E.63 #19; 12.8, WEB-T08, MPOS-008).

One line for each device and collector, so nothing is joined. The table is made when it is opened.

Example: `<PlotTable rows={rows} who={['…']} />`
-->
<script lang="ts">
	import type { DelayRow } from '#lib/api/types.ts';
	import DeviceName from '#lib/components/DeviceName.svelte';
	import SiteLink from '#lib/components/SiteLink.svelte';
	import StatusBadge from '#lib/components/StatusBadge.svelte';
	import { inKiosk, scrollRegion } from '#lib/state/kiosk-context.ts';
	import { msText, spreadWords, views, WIDE } from './marks.ts';

	interface Props {
		rows: DelayRow[];
		who: string[];
	}

	const { rows, who }: Props = $props();
	const kiosk = inKiosk();
	let open = $state(false);
	const lines = $derived(rows.flatMap((row) => views(row, who).map((p) => ({ row, p }))));
	const percent = (v: number | null) => (v === null ? '—' : `${Math.round(v)}%`);
	const range = (low: number | null, high: number | null) =>
		low === null || high === null ? '—' : `${msText(low)} to ${msText(high)}`;
</script>

{#if !kiosk}
	<details bind:open data-testid="plot-table">
		<summary>As a table</summary>
		{#if open}
			<div class="table-wrap" {...scrollRegion(true, 'The devices of this plot')}>
				<table class="density-compact">
					<caption class="sr-only">The devices of this plot</caption>
					<thead>
						<tr>
							<th scope="col">Device</th>
							<th scope="col">Site</th>
							<th scope="col">From</th>
							<th scope="col">State</th>
							<th scope="col" class="num">Delay now</th>
							<th scope="col" class="num">Usual</th>
							<th scope="col" class="num">24 h</th>
							<th scope="col">Wide spread, 5 h</th>
							<th scope="col" class="num">Jitter</th>
							<th scope="col" class="num">Loss</th>
						</tr>
					</thead>
					<tbody>
						{#each lines as { row, p } (row.device_id + p.collector_id)}
							<tr>
								<th scope="row"><DeviceName id={row.device_id} name={row.name} /></th>
								<td><SiteLink name={row.site} region={row.region} id={row.site_id} /></td>
								<td>{p.position}</td>
								<td>
									<StatusBadge
										narrow
										color={p.status.color}
										icon={p.status.icon}
										label={p.status.label}
									/>
									{#if p.reason}<span class="muted">{p.reason}</span>{/if}
								</td>
								<td class="num">{msText(p.delay_ms)}{p.far ? ' ▲' : ''}</td>
								<td class="num" title={p.usual_reason}>{msText(p.usual_delay_ms)}</td>
								<td class="num">{range(p.low_ms, p.high_ms)}</td>
								<td title={p.spread ? spreadWords(p.spread) : null}>
									{p.spread
										? `${range(p.spread.low_ms, p.spread.high_ms)} ${WIDE}`
										: p.judged_delay_ms === null
											? '—'
											: 'no'}
								</td>
								<td class="num">{msText(p.jitter_ms)}</td>
								<td class="num">{percent(p.loss_percent)}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}
	</details>
{/if}

<style>
	details {
		margin-top: 0.3rem;
		font-size: 0.87rem;
	}
	summary {
		width: max-content;
		cursor: pointer;
	}
</style>
