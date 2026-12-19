<!--
@component
The self-checks on the Health page, for admins (OPS-001, E.44, E.45 #44): every check of
`vakr check health` with its status and sentence, run as the API's account.
The `api` check is left out: this page loading shows the API answers.

Example: `<ChecksTable />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { checksQuery } from '#lib/query/reads-catalog.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import PageStatus from './PageStatus.svelte';
	import StatusBadge from './StatusBadge.svelte';

	const checks = createQuery(() => checksQuery());
	const shown = $derived(pageState(checks, { isEmpty: (d) => d.checks.length === 0 }));

	/**
	 * Colour and icon for a check status.
	 *
	 * @param status - `OK`, `WARNING`, `CRITICAL`, or `UNKNOWN`.
	 * @returns Badge properties.
	 */
	function badge(status: string): { color: 'green' | 'amber' | 'red'; icon: string } {
		if (status === 'OK') return { color: 'green', icon: '✔' };
		if (status === 'CRITICAL') return { color: 'red', icon: '✖' };
		return { color: 'amber', icon: status === 'UNKNOWN' ? '?' : '▲' };
	}
</script>

<section aria-labelledby="checks-h">
	<h2 id="checks-h">Health checks</h2>
	<PageStatus state={shown} label="Health checks" emptyText="No checks ran.">
		{#snippet children(d)}
			<div class="table-wrap">
				<table class="density-compact" data-testid="checks">
					<caption class="sr-only">Health checks of vakr check health</caption>
					<thead>
						<tr>
							<th scope="col">Check</th>
							<th scope="col">Status</th>
							<th scope="col">Detail</th>
						</tr>
					</thead>
					<tbody>
						{#each d.checks as c (c.name)}
							{const b = $derived(badge(c.status))}
							<tr data-check={c.name}>
								<th scope="row">{c.name}</th>
								<td><StatusBadge small color={b.color} icon={b.icon} label={c.status} /></td>
								<td>{c.detail ?? ''}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/snippet}
	</PageStatus>
</section>
