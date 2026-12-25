<!--
@component
The sites under their regions, with their code and time zone (12.1 "Sites", UI-009, META-006,
META-014, META-015).

Each region follows the one it is inside, one step further in, and its
sites stand under it; sites with no region come last, apart. The steps are
only for the eye: a screen reader hears each place with its whole path. A
site with no code says so, because tools that share sites need one. Each
place opens the device or interface list filtered to it, and a site's name opens its page (E.62 #8). Admins add sites
and regions and open each one to change, retire, or restore it (E.37,
E.41); with hirdir as the inventory source, it adds them (META-020). Retired ones are listed only on request, marked "Retired" in words.

Example: `<SiteList />`
-->
<script lang="ts">
	import { some } from '#lib/format/counts.ts';
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import { tick } from 'svelte';
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import type { RegionOut, SiteOut } from '#lib/api/types.ts';
	import { devicesHref, interfacesHref, siteHref } from '#lib/links.ts';
	import { regionsQuery, sitesQuery } from '#lib/query/reads-catalog.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import { placeGroups, siteLabel, type PlaceGroup } from '#lib/state/places.ts';
	import AddedThere from '#lib/inventory/AddedThere.svelte';
	import { inventorySource } from '#lib/inventory/source.ts';
	import PageStatus from './PageStatus.svelte';

	const regions = createQuery(() => regionsQuery());
	const sites = createQuery(() => sitesQuery());
	const columns = $derived(isAdmin() ? 5 : 4);
	let showRetired = $state(false);
	let scrolled = false;
	$effect(() => {
		// A place's link names a region here (E.62 #19), and the rows come after the page.
		if (scrolled || !page.url.hash || !regions.data || !sites.data) return;
		scrolled = true;
		void tick().then(() => document.getElementById(page.url.hash.slice(1))?.scrollIntoView());
	});

	/**
	 * Count the sites in use that have no code.
	 *
	 * @param all - Every site.
	 * @returns How many.
	 */
	const uncoded = (all: SiteOut[]) => all.filter((s) => !s.retired && s.code === null).length;
</script>

{#snippet links(filter: Record<string, string>, label: string, edit: string)}
	<td class="links">
		<a href={devicesHref(filter)} aria-label="Devices: {label}">Devices</a> ·
		<a href={interfacesHref(filter)} aria-label="Interfaces: {label}">Interfaces</a>
	</td>
	{#if isAdmin()}<td><a href={edit} aria-label="Edit {label}">Edit</a></td>{/if}
{/snippet}

{#snippet regionRow(r: RegionOut, g: PlaceGroup)}
	<tr class={['region', { 't-selected': page.url.hash === `#region-${r.id}` }]} id="region-{r.id}">
		<th scope="rowgroup" style:--depth={g.depth}>
			<span class="sr-only">Region {r.parent ? `${r.parent.path} > ` : ''}</span>{r.name}
			{#if r.retired}<span class="tag t-badge">Retired</span>{/if}
			{#if g.empty}<span class="muted">(empty)</span>{/if}
			{#if g.loop}<span class="tag t-badge">In a loop: choose another parent</span>{/if}
		</th>
		<td>{r.code ?? '—'}</td>
		<td></td>
		{@render links({ region: r.id }, `region ${r.path}`, `/sites/regions/${r.id}/edit`)}
	</tr>
{/snippet}

{#snippet siteRow(s: SiteOut, depth: number)}
	<tr>
		<th scope="row" style:--depth={depth}>
			<a href={siteHref(s.id)}>{s.name}</a>{#if s.region}<span class="sr-only">
					{` (${s.region.path})`}
				</span>{/if}
			{#if s.retired}<span class="tag t-badge">Retired</span>{/if}
		</th>
		<td>
			{#if s.code}{s.code}{:else}<span class="tag t-badge">No code</span>{/if}
		</td>
		<td>{s.time_zone ?? '—'}</td>
		{@render links({ site: s.id }, siteLabel(s), `/sites/${s.id}/edit`)}
	</tr>
{/snippet}

<section aria-labelledby="sites-h">
	<h2 id="sites-h">Regions and sites</h2>
	{#if isAdmin() && inventorySource()}<AddedThere places={true} />{/if}
	<p class="row">
		{#if isAdmin() && !inventorySource()}
			<a href="/sites/new">Add a site</a> <a href="/sites/regions/new">Add a region</a>
		{/if}
		<label>
			<input type="checkbox" bind:checked={showRetired} /> Show retired sites and regions
		</label>
	</p>
	<PageStatus state={pageState(regions)} label="Regions">
		{#snippet children(tree)}
			{const none = $derived({
				isEmpty: (d: { items: SiteOut[] }) => !d.items.length && !tree.items.length
			})}
			<PageStatus state={pageState(sites, none)} label="Sites" emptyText="No sites are defined.">
				{#snippet children(d)}
					{const groups = $derived(placeGroups(tree.items, d.items, showRetired))}
					{#if uncoded(d.items) > 0}
						<p class="muted" data-testid="sites-without-code">
							{some(uncoded(d.items), 'site')}
							{uncoded(d.items) === 1 ? 'has' : 'have'} no code.
						</p>
					{/if}
					<div class="table-wrap">
						<table class="density-compact">
							<caption class="sr-only">Sites by region</caption>
							<thead>
								<tr>
									<th scope="col">{tree.items.length > 0 ? 'Region and site' : 'Site'}</th>
									<th scope="col">Code</th>
									<th scope="col">Time zone</th>
									<th scope="col">Browse</th>
									{#if isAdmin()}<th scope="col">Change</th>{/if}
								</tr>
							</thead>
							{#each groups as g (g.region?.id ?? '')}
								<tbody>
									{#if g.region}
										{@render regionRow(g.region, g)}
									{:else if groups.length > 1}
										<tr class="region"><th scope="rowgroup" colspan={columns}>No region</th></tr>
									{/if}
									{#each g.sites as s (s.id)}
										{@render siteRow(s, groups.length > 1 || g.region ? g.depth + 1 : 0)}
									{/each}
								</tbody>
							{:else}
								<tbody>
									<tr><td colspan={columns}>Every site and region is retired.</td></tr>
								</tbody>
							{/each}
						</table>
					</div>
				{/snippet}
			</PageStatus>
		{/snippet}
	</PageStatus>
</section>

<style>
	/* One long name breaks instead of pushing every row's links off the screen. */
	th[scope^='row'] {
		min-width: calc(9rem + var(--depth, 0) * 1rem);
		white-space: normal;
		overflow-wrap: anywhere;
		padding-left: calc(0.4rem + var(--depth, 0) * 1rem);
	}
	/* A region is a band across the table; its sites stand under it on the plain background.
	   The band has the shade of a row under the pointer: `--surface-alt` can't be told from the
	   surface in a dark theme. */
	.region > * {
		background: color-mix(in srgb, var(--ink) 6%, var(--surface));
		border-top: 2px solid var(--border);
	}
	.region th {
		font-weight: 600;
	}
	.links,
	.tag {
		white-space: nowrap;
	}
	.tag {
		display: inline-block;
		padding: 0 0.3rem;
		margin-left: 0.4rem;
		font-size: 0.8em;
		font-weight: normal;
	}
	td .tag {
		margin-left: 0;
	}
</style>
