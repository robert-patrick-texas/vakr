<!--
@component
Edit, move, retire, or restore a region (META-008, META-009, META-014, DB-003, E.41; admins
only).

Retiring, the soft delete, asks for confirmation first, and is offered
only while no site and no region in use is directly in the region.
`EditPlace` says how the form opens.
-->
<script lang="ts">
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import EditPlace from '#lib/inventory/EditPlace.svelte';
	import RegionForm from '#lib/inventory/RegionForm.svelte';
	import RetireRegion from '#lib/inventory/RetireRegion.svelte';
	import { regionRecordQuery } from '#lib/query/reads-inventory.ts';

	const record = createQuery(() => regionRecordQuery(page.params['id'] ?? ''));
</script>

<EditPlace noun="region" {record} where={(r) => r.parent && `Inside ${r.parent.path}.`}>
	{#snippet form(r, onSaved, onReload)}<RegionForm record={r} {onSaved} {onReload} />{/snippet}
	{#snippet retire(r, onSaved, onReload)}<RetireRegion record={r} {onSaved} {onReload} />{/snippet}
</EditPlace>
