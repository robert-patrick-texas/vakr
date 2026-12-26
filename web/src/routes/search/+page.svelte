<!--
@component
Global search results (12.1, UI-017).

Plain, case-insensitive substring search over devices (name, address),
interfaces (name, alias, description), regions, sites, carriers, circuits,
tags, and groups; a device's or an interface's UUID is found when it is
whole. Each hit says which field matched, in the pages' words (E.54 #6), and
links to its page, so any interface's history is two interactions from the
search box (UI-017). A search with one hit opens it (E.62 #22). A retired
record is found too, for its history, and is marked (E.73 #5).
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import type { SearchHit } from '#lib/api/types.ts';
	import { foundText, noneText } from '#lib/format/found.ts';
	import { deviceHref, devicesHref, interfaceHref, interfacesHref, siteHref } from '#lib/links.ts';
	import { searchQuery } from '#lib/query/reads-catalog.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';

	const q = $derived((page.url.searchParams.get('q') ?? '').slice(0, 256));
	// svelte-ignore state_referenced_locally
	let text = $state(q);
	const query = createQuery(() => searchQuery(q));
	const shown = $derived(pageState(query, { isEmpty: (d) => d.hits.length === 0 }));
	$effect(() => {
		// One hit is what was looked for: it opens in the place of the results, so that Back leads to
		// where the search began (E.62 #22).
		const answer = query.isPlaceholderData ? undefined : query.data;
		const [only, another] = answer?.hits ?? [];
		if (!q || !only || another || answer?.truncated) return;
		announce(`One hit: ${only.label}${only.retired ? ', retired' : ''}.`);
		void goto(hrefOf(only), { replace: true });
	});
	const KINDS: Record<string, string> = {
		device: 'Device',
		interface: 'Interface',
		region: 'Region',
		site: 'Site',
		carrier: 'Carrier',
		circuit: 'Circuit',
		tag: 'Tag',
		group: 'Group'
	};
	/** The pages' words for the API's field names. A name that is not here, such as `code`, is a word. */
	const FIELDS: Record<string, string> = {
		id: 'UUID',
		poll_address: 'poll address',
		if_name: 'name',
		if_alias: 'alias',
		if_descr: 'description',
		carrier_circuit_id: 'carrier circuit ID',
		enterprise_circuit_id: 'enterprise circuit ID'
	};

	/**
	 * Tell whether another hit may have the same name, so that the link must say where this one is.
	 *
	 * @param hit - One search hit.
	 * @returns True for a site or a region that is inside a region.
	 */
	const isPlace = (hit: SearchHit) => ['site', 'region'].includes(hit.kind) && hit.detail !== '';

	/**
	 * Where a hit leads.
	 *
	 * @param hit - One search hit.
	 * @returns The page for it.
	 */
	function hrefOf(hit: SearchHit): string {
		if (hit.interface_id) return interfaceHref(hit.interface_id);
		if (hit.kind === 'device' && hit.device_id) return deviceHref(hit.device_id);
		if (hit.kind === 'region' && hit.id) return devicesHref({ region: hit.id });
		if (hit.kind === 'site' && hit.id) return siteHref(hit.id);
		if (hit.kind === 'tag' && hit.id) return devicesHref({ tag: hit.id });
		if (hit.kind === 'group' && hit.id) return devicesHref({ group: hit.id });
		if (hit.kind === 'carrier')
			return interfacesHref({ carrier: hit.label, include_retired: hit.retired });
		return devicesHref({ search: hit.label });
	}
</script>

<svelte:head><title>Search · vakr</title></svelte:head>

<h1>Search</h1>
<form
	role="search"
	class="row"
	onsubmit={(e) => {
		e.preventDefault();
		void goto(`/search?q=${encodeURIComponent(text.trim())}`, { replace: true, reset: false });
	}}
>
	<label>Find <input type="search" maxlength="256" bind:value={text} /></label>
	<button type="submit">Search</button>
</form>
{#if q}
	<PageStatus state={shown} label="Results" emptyText={noneText(q, query.data?.partial)}>
		{#snippet children(d)}
			<p class="muted">
				{foundText(d)}
			</p>
			<ul class="hits">
				{#each d.hits as hit, i (i)}
					<li>
						<span class="kind">{KINDS[hit.kind] ?? hit.kind}</span>
						<a href={hrefOf(hit)}>
							{hit.label}{#if isPlace(hit)}<span class="sr-only">{` (${hit.detail})`}</span>{/if}
						</a>
						{#if hit.retired}<span class="t-badge tag">Retired</span>{/if}
						<span class="muted">
							{hit.detail ? `${hit.detail} · ` : ''}matched {FIELDS[hit.matched] ?? hit.matched}
						</span>
					</li>
				{/each}
			</ul>
		{/snippet}
	</PageStatus>
{:else}
	<p class="muted">
		Type part of a device name or address, an interface name or description, a region, site,
		carrier, circuit, tag, or group.
	</p>
{/if}

<style>
	.hits {
		list-style: none;
		padding: 0;
		display: grid;
		grid-template-columns: minmax(0, 1fr);
		gap: 0.3rem;
	}
	.tag {
		padding: 0 0.4rem;
	}
	.kind {
		display: inline-block;
		min-width: 5.5rem;
		font-weight: 600;
	}
</style>
