<!--
@component
The sections about the page's device that its own page shows as well: head, key figures, facts,
hardware, and discovery (Appendix E.61 #4, E.63 #1; UI-003, ADR-038, DISC-003).

Each one is the component of the device page. It reads the same answers, so two sections of one page
ask once.

Example: `<DeviceSection kind="key_figures" deviceId={device.device_id} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { canSetState } from '#lib/api/session.svelte.ts';
	import { FULL_POINTS } from '#lib/query/reads-history.ts';
	import DeviceFacts from '#lib/components/DeviceFacts.svelte';
	import DeviceFigures from '#lib/components/DeviceFigures.svelte';
	import DeviceHardware from '#lib/components/DeviceHardware.svelte';
	import DeviceHead from '#lib/components/DeviceHead.svelte';
	import IdentityReviewsPart from '#lib/components/IdentityReviewsPart.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import RediscoverPanel from '#lib/components/RediscoverPanel.svelte';
	import { lastAnswer } from '#lib/format/since.ts';
	import { Rediscovery } from '#lib/operations/rediscovery.svelte.ts';
	import { deviceQuery } from '#lib/query/reads.ts';
	import { pingsOfDevice } from '#lib/query/reads-sections.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import { frameOf } from './page-frame.ts';

	interface Props {
		kind: 'head' | 'key_figures' | 'facts' | 'hardware' | 'discovery';
		deviceId: string;
	}

	const { kind, deviceId }: Props = $props();
	const page = frameOf();
	const rediscovery = new Rediscovery(() => deviceId, canSetState);
	const query = createQuery(() => ({
		...deviceQuery(deviceId),
		enabled: kind !== 'hardware' && kind !== 'discovery'
	}));
	const pings = createQuery(() => ({
		...pingsOfDevice(deviceId, page().window, FULL_POINTS),
		enabled: kind === 'head'
	}));
	const shown = $derived(pageState(query));
	/** Only a window that ends now tells when the device last answered. */
	const last = $derived(pings.data && page().preset ? lastAnswer(pings.data) : undefined);
</script>

{#if kind === 'hardware'}
	<DeviceHardware {deviceId} zone={page().zone} />
{:else if kind === 'discovery'}
	{#if canSetState()}<RediscoverPanel {rediscovery} />{/if}
	<IdentityReviewsPart {deviceId} />
{:else}
	<PageStatus state={shown} label="Device">
		{#snippet children(d)}
			{#if kind === 'head'}
				<DeviceHead detail={d} {deviceId} {rediscovery} {last} zone={page().zone} heading="h3" />
				{#each d.warnings as w (w)}
					<p class="notice t-message t-attention" role="note">{w}</p>
				{/each}
			{:else if kind === 'key_figures'}
				<DeviceFigures detail={d} />
			{:else}
				<DeviceFacts detail={d} />
			{/if}
		{/snippet}
	</PageStatus>
{/if}
