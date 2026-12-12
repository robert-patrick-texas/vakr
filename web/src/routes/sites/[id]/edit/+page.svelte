<!--
@component
Edit, retire, or restore a site (META-006, META-008, META-009, DB-003, E.37; admins only).

The form opens on the stored record and its version. A site
`inventory.toml` manages is shown read-only, naming the file. After a
conflict, Reload reads the newer version and opens the form on it.
Retiring, the soft delete, asks for confirmation first, and is offered
only while no device names the site.
-->
<script lang="ts">
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import type { SiteRecordOut } from '#lib/api/types.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import RetireSite from '#lib/inventory/RetireSite.svelte';
	import SiteForm from '#lib/inventory/SiteForm.svelte';
	import PlaceSaved from '#lib/inventory/PlaceSaved.svelte';
	import { siteRecordQuery } from '#lib/query/reads-inventory.ts';
	import { pageState } from '#lib/state/page-state.ts';

	const id = $derived(page.params['id'] ?? '');
	const record = createQuery(() => siteRecordQuery(id));
	const shown = $derived(pageState(record));
	let saved = $state<SiteRecordOut | null>(null);
</script>

<svelte:head><title>Edit {record.data?.name ?? 'site'} · vakr</title></svelte:head>

<p><a href="/sites">← Sites</a></p>
{#if !isAdmin()}
	<p class="notice notice-amber">Only an admin can change sites.</p>
{:else}
	<PageStatus state={shown} label="Site">
		{#snippet children(d)}
			<h1>Edit {d.name}</h1>
			{#if d.region}<p class="muted">In {d.region.path}.</p>{/if}
			{#if saved}<PlaceSaved record={saved} />{/if}
			{#key d.version}
				<SiteForm
					record={d}
					onReload={() => void record.refetch()}
					onSaved={(answer) => (saved = answer)}
				/>
				<RetireSite record={d} />
			{/key}
		{/snippet}
	</PageStatus>
{/if}
