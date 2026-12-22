<!--
@component
Add a device by hand, or several at once (27.4, E.45; admins only).

A switch chooses one device or several. Several: a box of names and poll
addresses, one per line, and fields that each device gets (`BulkAddForm`).
The devices are managed in vakr; collectors discover them within a minute.
Operators are told who can add devices; the API refuses them anyway.
-->
<script lang="ts">
	import { focusOn } from '#lib/a11y/focus.ts';
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import type { DeviceBatchOut, DeviceRecordOut } from '#lib/api/types.ts';
	import AddedThere from '#lib/inventory/AddedThere.svelte';
	import BulkAddForm from '#lib/inventory/BulkAddForm.svelte';
	import BulkAdded from '#lib/inventory/BulkAdded.svelte';
	import { inventorySource } from '#lib/inventory/source.ts';
	import DeviceForm from '#lib/inventory/DeviceForm.svelte';
	import SavedNotice from '#lib/inventory/SavedNotice.svelte';

	let added = $state<DeviceRecordOut | null>(null);
	let many = $state<DeviceBatchOut | null>(null);
	let how = $state<'one' | 'several'>('one');

	/**
	 * Open a blank form, with the keyboard on its first field.
	 */
	function another(): void {
		added = null;
		many = null;
		void focusOn(how === 'one' ? 'dev-name' : 'bulk-devices');
	}
</script>

<svelte:head><title>Add a device · vakr</title></svelte:head>

<p><a href="/devices">← Devices</a></p>
<h1>{how === 'one' ? 'Add a device' : 'Add devices'}</h1>
{#if added}
	<SavedNotice record={added} created={true} />
	<p><button type="button" onclick={another}>Add another device</button></p>
{:else if many}
	<BulkAdded answer={many} />
	<p><button type="button" onclick={another}>Add more devices</button></p>
{:else if isAdmin() && inventorySource()}
	<AddedThere places={false} />
{:else if isAdmin()}
	<p class="muted">
		Devices you add here are managed in vakr, not in <code>inventory.toml</code>. Collectors
		discover a new device within a minute and then poll it.
	</p>
	<fieldset class="row how">
		<legend class="sr-only">How many devices</legend>
		<label><input type="radio" name="how" value="one" bind:group={how} /> One device</label>
		<label>
			<input type="radio" name="how" value="several" bind:group={how} /> Several devices
		</label>
	</fieldset>
	{#if how === 'one'}
		<DeviceForm record={null} onSaved={(answer) => (added = answer)} />
	{:else}
		<BulkAddForm onAdded={(answer) => (many = answer)} />
	{/if}
{:else}
	<p class="notice t-message t-attention">Only an admin can add devices.</p>
{/if}

<style>
	.how {
		border: none;
		padding: 0;
		margin: 0 0 var(--gap);
	}
</style>
