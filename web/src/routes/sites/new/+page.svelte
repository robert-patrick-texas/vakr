<!--
@component
Add a site by hand (META-006, E.37; admins only).

The site is API-managed. Operators are told who can add sites; the API
refuses them anyway.
-->
<script lang="ts">
	import { focusOn } from '#lib/a11y/focus.ts';
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import type { SiteRecordOut } from '#lib/api/types.ts';
	import AddedThere from '#lib/inventory/AddedThere.svelte';
	import { inventorySource } from '#lib/inventory/source.ts';
	import SiteForm from '#lib/inventory/SiteForm.svelte';
	import PlaceSaved from '#lib/inventory/PlaceSaved.svelte';

	let added = $state<SiteRecordOut | null>(null);

	/**
	 * Open a blank form, with the keyboard on its first field.
	 */
	function another(): void {
		added = null;
		void focusOn('site-name');
	}
</script>

<svelte:head><title>Add a site · vakr</title></svelte:head>

<p><a href="/sites">← Sites</a></p>
<h1>Add a site</h1>
{#if added}
	<PlaceSaved record={added} added="Devices can name it now." />
	<p><button type="button" onclick={another}>Add another site</button></p>
{:else if isAdmin() && inventorySource()}
	<AddedThere places={true} />
{:else if isAdmin()}
	<p class="muted">
		Sites you add here are managed in vakr, not in <code>inventory.toml</code>. A device then names
		the site on its edit page, or you move devices to it from the device list.
	</p>
	<SiteForm record={null} onSaved={(answer) => (added = answer)} />
{:else}
	<p class="notice t-message t-attention">Only an admin can add sites.</p>
{/if}
