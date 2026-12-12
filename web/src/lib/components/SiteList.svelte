<!--
@component
The sites, with their code, region, and time zone (12.1 "Sites", UI-009, META-006).

Each site opens the device or interface list filtered to it. Admins add
sites and open each one to change, retire, or restore it (E.37); retired
sites are listed only on request, marked "Retired" in words.

Example: `<SiteList />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import { devicesHref, interfacesHref } from '#lib/links.ts';
	import { sitesQuery } from '#lib/query/reads-catalog.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import PageStatus from './PageStatus.svelte';

	const sites = createQuery(() => sitesQuery());
	const isEmpty = (d: { items: unknown[] }) => d.items.length === 0;
	let showRetired = $state(false);
</script>

<section aria-labelledby="sites-h">
	<h2 id="sites-h">Sites</h2>
	<p class="row">
		{#if isAdmin()}<a href="/sites/new">Add a site</a>{/if}
		<label><input type="checkbox" bind:checked={showRetired} /> Show retired sites</label>
	</p>
	<PageStatus state={pageState(sites, { isEmpty })} label="Sites" emptyText="No sites are defined.">
		{#snippet children(d)}
			<div class="table-wrap">
				<table class="density-compact">
					<caption class="sr-only">Sites</caption>
					<thead>
						<tr>
							<th scope="col">Site</th>
							<th scope="col">Code</th>
							<th scope="col">Region</th>
							<th scope="col">Time zone</th>
							<th scope="col">Browse</th>
							{#if isAdmin()}<th scope="col">Change</th>{/if}
						</tr>
					</thead>
					<tbody>
						{#each d.items.filter((s) => showRetired || !s.retired) as s (s.id)}
							<tr>
								<th scope="row">
									{s.name}{#if s.retired}<span class="tag">Retired</span>{/if}
								</th>
								<td>{s.code ?? '—'}</td>
								<td>{s.region?.path ?? '—'}</td>
								<td>{s.time_zone ?? '—'}</td>
								<td>
									<a href={devicesHref({ site: s.id })}>Devices</a> ·
									<a href={interfacesHref({ site: s.id })}>Interfaces</a>
								</td>
								{#if isAdmin()}<td>
										<a href="/sites/{s.id}/edit" aria-label="Edit {s.name}">Edit</a>
									</td>{/if}
							</tr>
						{:else}
							<tr><td colspan={isAdmin() ? 6 : 5}>Every site is retired.</td></tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/snippet}
	</PageStatus>
</section>

<style>
	.tag {
		display: inline-block;
		border: 1px solid var(--border);
		border-radius: 4px;
		padding: 0 0.3rem;
		margin-left: 0.4rem;
		font-size: 0.8em;
		font-weight: normal;
	}
</style>
