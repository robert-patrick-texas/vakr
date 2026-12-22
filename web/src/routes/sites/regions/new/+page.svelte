<!--
@component
Add a region by hand (META-014, E.41; admins only).

The region is API-managed. Operators are told who can add regions; the API
refuses them anyway.
-->
<script lang="ts">
	import { focusOn } from '#lib/a11y/focus.ts';
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import type { RegionRecordOut } from '#lib/api/types.ts';
	import AddedThere from '#lib/inventory/AddedThere.svelte';
	import { inventorySource } from '#lib/inventory/source.ts';
	import PlaceSaved from '#lib/inventory/PlaceSaved.svelte';
	import RegionForm from '#lib/inventory/RegionForm.svelte';

	let added = $state<RegionRecordOut | null>(null);

	/**
	 * Open a blank form, with the keyboard on its first field.
	 */
	function another(): void {
		added = null;
		void focusOn('region-name');
	}
</script>

<svelte:head><title>Add a region · vakr</title></svelte:head>

<p><a href="/sites">← Sites</a></p>
<h1>Add a region</h1>
{#if added}
	<PlaceSaved record={added} added="Sites and regions can be put in it now." />
	<p><button type="button" onclick={another}>Add another region</button></p>
{:else if isAdmin() && inventorySource()}
	<AddedThere places={true} />
{:else if isAdmin()}
	<p class="muted">
		Regions you add here are managed in vakr, not in <code>inventory.toml</code>. A site is put in a
		region on its edit page.
	</p>
	<RegionForm record={null} onSaved={(answer) => (added = answer)} />
{:else}
	<p class="notice t-message t-attention">Only an admin can add regions.</p>
{/if}
