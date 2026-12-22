<!--
@component
Says that the inventory source adds the devices, sites and regions, where the page has no "Add"
(META-020, E.43 #16).

Example: `<AddedThere places={false} />`
-->
<script lang="ts">
	import { inventorySource } from './source.ts';

	interface Props {
		/** Sites and regions, and not devices. */
		places: boolean;
	}

	const { places }: Props = $props();
	const name = $derived(inventorySource()?.name);
</script>

<p class="notice t-message t-neutral" data-testid="added-by-source">
	{#if places}
		{name} adds the sites and regions. Each one comes with its first device: tick vakr’s box on a device
		there.
	{:else}
		{name} adds the devices: tick vakr’s box on a device there.
	{/if}
</p>
