<!--
@component
Trouble on the Health page, for every role (OBS-002, E.44, E.45 #44, #45): each local collector's state with
its reasons, and the recent problems, newest first. The API leaves out a
report older than 180 s, as `vakr check health` does: a collector killed
without a clean stop leaves its last state behind.

A problem is collector-side (a step that failed, a fault the collector met
while polling a device) or device-side (a value the device sent that can't
be stored). Neither means the device is down (invariant 2). The list holds
at most 50 rows from the last 24 hours (E.44 #15).

Example: `<TroubleTable />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { masterZone } from '#lib/api/session.svelte.ts';
	import { formatZoned } from '#lib/format/time.ts';
	import { troubleQuery } from '#lib/query/reads-catalog.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import PageStatus from './PageStatus.svelte';

	const trouble = createQuery(() => troubleQuery());
	const shown = $derived(
		pageState(trouble, {
			isEmpty: (d) => d.collectors.length === 0 && d.problems.length === 0
		})
	);
</script>

<section aria-labelledby="trouble-h">
	<h2 id="trouble-h">Trouble</h2>
	<PageStatus state={shown} label="Trouble" emptyText="No current report or recent problem.">
		{#snippet children(d)}
			<ul data-testid="collector-reasons">
				{#each d.collectors as c (c.collector_id)}
					<li data-state={c.state}>
						<span class="mono">{c.collector_id.slice(0, 8)}</span>
						<strong>{c.state}</strong>{c.reasons.length ? `: ${c.reasons.join('; ')}` : ''}
						<span class="muted">({formatZoned(c.reported_at, masterZone())})</span>
					</li>
				{/each}
			</ul>
			{#if d.collectors.length === 0}
				<p class="muted">No current collector report.</p>
			{/if}
			{#if d.problems.length === 0}
				<p class="muted">No recent problems.</p>
			{:else}
				<div class="table-wrap">
					<table class="density-compact" data-testid="problems">
						<caption>Recent problems, newest first</caption>
						<thead>
							<tr>
								<th scope="col">Last seen</th>
								<th scope="col">Device</th>
								<th scope="col">What failed</th>
								<th scope="col">Times</th>
							</tr>
						</thead>
						<tbody>
							{#each d.problems as p (`${p.device} ${p.what} ${p.at}`)}
								<tr>
									<td class="mono">{formatZoned(p.at, masterZone())}</td>
									<td>{p.device}</td>
									<td>{p.what}</td>
									<td>{p.count}</td>
								</tr>
							{/each}
						</tbody>
					</table>
				</div>
			{/if}
		{/snippet}
	</PageStatus>
</section>
