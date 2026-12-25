<!--
@component
Top utilization or top errors for a window (DASH-003, DASH-004, DASH-005; UI-008).

Utilization ranks by the higher directional p95 of the window against the
capacity in that direction (named with its source); errors rank by valid error
deltas, with errors per million packets when known. Dropped packets stand beside
the errors and never change the rank (E.57). Each row says how many
samples it rests on, and a row with fewer than expected is marked partial
in words, so incomplete coverage never looks exact (UI-015). Interfaces
left out of the ranking are counted with the reason. A rate stands under its percentage and
a source may go under its capacity, so that two rankings fit a wall display (E.59 #1).

Example: `<RankingTables kind="utilization" view={ranking} />`
-->
<script lang="ts">
	import { some } from '#lib/format/counts.ts';
	import type { ErrorRanking, UtilizationRanking } from '#lib/api/types.ts';
	import { interfaceHref } from '#lib/links.ts';
	import { dropsText } from '#lib/format/drops.ts';
	import { bitRate, count, perMillion, percent } from '#lib/format/units.ts';
	import { inKiosk, scrollRegion } from '#lib/state/kiosk-context.ts';
	import Link from './Link.svelte';
	import OverCapacity from './OverCapacity.svelte';

	type Props =
		| { kind: 'utilization'; view: UtilizationRanking; limit?: number }
		| { kind: 'errors'; view: ErrorRanking; limit?: number };

	const props: Props = $props();
	const limit = $derived(props.limit ?? 10);
	const kiosk = inKiosk();
	const region = $derived(props.kind === 'utilization' ? 'Top utilization' : 'Top errors');
</script>

{#snippet coverage(c: { valid: number; expected: number })}
	<span class="value">{c.valid} of {c.expected}</span>
	{#if c.valid < c.expected}<strong class="partial"> (partial) </strong>{/if}
{/snippet}

{#snippet capacity(way: string, bps: number, source: string)}
	<div><span class="value">{way} {bitRate(bps)}</span> <span class="muted">({source})</span></div>
{/snippet}

{#snippet subject(ref: { interface_id: string; device: string; name: string })}
	<Link href={interfaceHref(ref.interface_id)}>{ref.device} {ref.name}</Link>
{/snippet}

<div class="table-wrap" {...scrollRegion(kiosk, region)}>
	<table class="density-compact">
		{#if props.kind === 'utilization'}
			<caption>Top utilization, p95 over {props.view.window_name} ({props.view.position})</caption>
			<thead>
				<tr>
					<th scope="col" class="num">#</th>
					<th scope="col">Interface</th>
					<th scope="col" class="num">p95 in</th>
					<th scope="col" class="num">p95 out</th>
					<th scope="col">Capacity</th>
					<th scope="col">Samples</th>
				</tr>
			</thead>
			<tbody>
				{#each props.view.rows.slice(0, limit) as r (r.interface.interface_id)}
					<tr>
						<td class="num">{r.rank}</td>
						<td>{@render subject(r.interface)}</td>
						<td class="num">
							{percent(r.in_p95_pct)}
							<div class="muted">{bitRate(r.in_p95_bps)}</div>
						</td>
						<td class="num">
							{percent(r.out_p95_pct)}
							<div class="muted">{bitRate(r.out_p95_bps)}</div>
						</td>
						<td>
							{#if r.in_capacity_bps === r.out_capacity_bps}
								{@render capacity('', r.in_capacity_bps, r.in_capacity_source)}
							{:else}
								{@render capacity('in', r.in_capacity_bps, r.in_capacity_source)}
								{@render capacity('out', r.out_capacity_bps, r.out_capacity_source)}
							{/if}
							<!-- Here and not under the p95 columns: they are narrower than the mark. -->
							<OverCapacity use={[r.in_p95_pct, r.out_p95_pct]} />
						</td>
						<td>{@render coverage(r.coverage)}</td>
					</tr>
				{/each}
			</tbody>
		{:else}
			<caption>Top errors over {props.view.window_name} ({props.view.position})</caption>
			<thead>
				<tr>
					<th scope="col" class="num">#</th>
					<th scope="col">Interface</th>
					<th scope="col" class="num">Errors (in / out)</th>
					<th scope="col" class="num">Per million packets</th>
					<th scope="col">Samples</th>
				</tr>
			</thead>
			<tbody>
				{#each props.view.rows.slice(0, limit) as r (r.interface.interface_id)}
					<tr>
						<td class="num">{r.rank}</td>
						<td>{@render subject(r.interface)}</td>
						<td class="num">
							{count(r.errors)} ({count(r.in_errors)} / {count(r.out_errors)})
							<!-- A line and not a column: the table fills its frame on a laptop. -->
							<div class="muted">{dropsText(r)}</div>
						</td>
						<td class="num">{perMillion(r.per_million)}</td>
						<td>{@render coverage(r.coverage)}</td>
					</tr>
				{/each}
			</tbody>
		{/if}
	</table>
</div>
{#if props.view.rows.length === 0 && props.view.available}
	<p class="muted">No interface qualifies in this window.</p>
{/if}
{#if props.view.excluded_total > 0}
	<details>
		<summary>{some(props.view.excluded_total, 'interface')} left out</summary>
		<ul class="small">
			{#each props.view.excluded as e (e.interface.interface_id)}
				<li>{e.interface.device} {e.interface.name}: {e.reason}</li>
			{/each}
		</ul>
	</details>
{/if}
{#each props.view.notes as note (note)}<p class="muted small">{note}</p>{/each}

<style>
	/* A long head goes on two lines: its column is as wide as its numbers. */
	thead th {
		white-space: normal;
	}
	.partial {
		font-weight: 600;
	}
	.value,
	td:first-child,
	.num .muted {
		white-space: nowrap;
	}
	.small {
		font-size: 0.85rem;
	}
</style>
