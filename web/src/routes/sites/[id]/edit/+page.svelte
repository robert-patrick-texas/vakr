<!--
@component
Edit, retire, or restore a site (META-006, META-008, META-009, DB-003, E.37; admins only).

Retiring, the soft delete, asks for confirmation first, and is offered
only while no device names the site. `EditPlace` says how the form opens.
-->
<script lang="ts">
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import EditPlace from '#lib/inventory/EditPlace.svelte';
	import RetireSite from '#lib/inventory/RetireSite.svelte';
	import SiteForm from '#lib/inventory/SiteForm.svelte';
	import { siteRecordQuery } from '#lib/query/reads-inventory.ts';

	const record = createQuery(() => siteRecordQuery(page.params['id'] ?? ''));
</script>

<EditPlace noun="site" {record} where={(r) => r.region && `In ${r.region.path}.`}>
	{#snippet form(r, onSaved, onReload)}<SiteForm record={r} {onSaved} {onReload} />{/snippet}
	{#snippet retire(r, onSaved, onReload)}<RetireSite record={r} {onSaved} {onReload} />{/snippet}
</EditPlace>
