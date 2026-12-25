<!--
@component
The device that a page for any device is open for: choose one, or go to the one before it or after it
(ADR-041; Appendix E.61 #14, E.63; UI-004).

The order is that of the names. Without a device the page offers the first one. The keyboard stays on Previous
or Next, so a person can go through the devices with it.

Example: `<DeviceBar view={answer} to={(id) => \`?device=${id}\`} />`
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { createQuery } from '@tanstack/svelte-query';
	import type { DashboardView } from '#lib/api/types.ts';
	import Combobox from '#lib/components/Combobox.svelte';
	import DeviceName from '#lib/components/DeviceName.svelte';
	import SiteLink from '#lib/components/SiteLink.svelte';
	import { searchQuery } from '#lib/query/reads-catalog.ts';

	interface Props {
		/** The page's answer, or the last one while another device's is read. */
		view: DashboardView;
		/** Said in place of the device while `view` is of the one before: its name would be the wrong one. */
		instead?: string | null;
		/** The page's address for a device. */
		to: (device: string) => string;
	}

	const { view, instead = null, to }: Props = $props();
	let term = $state('');
	const found = createQuery(() => searchQuery(term));
	const options = $derived(
		(term === '' ? [] : (found.data?.hits ?? [])).flatMap((h) =>
			h.kind === 'device' && h.device_id
				? [{ key: h.device_id, label: h.label, note: h.detail }]
				: []
		)
	);
	const open = (id: string) => void goto(to(id), { reset: false });
</script>

<nav class="bar" aria-label="Device of this page">
	{#if instead}
		<span class="muted" data-testid="no-device-yet">{instead}</span>
	{:else if view.device}
		<span>
			Device <b><DeviceName id={view.device.device_id} name={view.device.name} /></b>
			{#if view.device.site}<SiteLink name={view.device.site} id={view.device.site_id} />{/if}
		</span>
	{:else}
		<b>This page opens for one device. Choose it here.</b>
	{/if}
	<Combobox
		label="Open for another device"
		placeholder="Find a device"
		{options}
		answered={term === '' || (found.data && !found.isPlaceholderData) ? term : null}
		none="No device fits."
		onType={(text) => (term = text)}
		onPick={open}
	/>
	{#if view.previous}
		<a class="t-button" href={to(view.previous.device_id)} data-sveltekit-reset="false">
			‹ Previous <span class="sr-only">device, {view.previous.name}</span>
		</a>
	{/if}
	{#if view.next}
		<a class="t-button" href={to(view.next.device_id)} data-sveltekit-reset="false">
			{view.device ? 'Next' : 'First'}
			<span class="sr-only">device, {view.next.name}</span> ›
		</a>
	{/if}
</nav>

<style>
	.bar {
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem 0.8rem;
		align-items: center;
		margin: 0.2rem 0 0.4rem;
		font-size: 0.93rem;
	}
	.t-button {
		padding: 0.15rem 0.6rem;
	}
</style>
