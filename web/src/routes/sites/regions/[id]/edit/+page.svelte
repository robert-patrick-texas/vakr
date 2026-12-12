<!--
@component
Edit, move, retire, or restore a region (META-008, META-009, META-014, DB-003, E.41; admins
only).

The form opens on the stored record and its version. A region
`inventory.toml` manages is shown read-only, naming the file. After a
conflict, Reload reads the newer version and opens the form on it.
Retiring, the soft delete, asks for confirmation first, and is offered
only while no site and no region in use is directly in the region.
-->
<script lang="ts">
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import type { RegionRecordOut } from '#lib/api/types.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import PlaceSaved from '#lib/inventory/PlaceSaved.svelte';
	import RegionForm from '#lib/inventory/RegionForm.svelte';
	import RetireRegion from '#lib/inventory/RetireRegion.svelte';
	import { regionRecordQuery } from '#lib/query/reads-inventory.ts';
	import { pageState } from '#lib/state/page-state.ts';

	const id = $derived(page.params['id'] ?? '');
	const record = createQuery(() => regionRecordQuery(id));
	const shown = $derived(pageState(record));
	let saved = $state<RegionRecordOut | null>(null);
</script>

<svelte:head><title>Edit {record.data?.name ?? 'region'} · vakr</title></svelte:head>

<p><a href="/sites">← Sites</a></p>
{#if !isAdmin()}
	<p class="notice notice-amber">Only an admin can change regions.</p>
{:else}
	<PageStatus state={shown} label="Region">
		{#snippet children(d)}
			<h1>Edit {d.name}</h1>
			{#if d.parent}<p class="muted">Inside {d.parent.path}.</p>{/if}
			{#if saved}<PlaceSaved record={saved} />{/if}
			{#key d.version}
				<RegionForm
					record={d}
					onReload={() => void record.refetch()}
					onSaved={(answer) => (saved = answer)}
				/>
				<RetireRegion record={d} />
			{/key}
		{/snippet}
	</PageStatus>
{/if}
