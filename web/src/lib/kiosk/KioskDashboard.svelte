<!--
@component
A custom dashboard on a kiosk display: `/kiosk/dashboard/<uuid>` or `dashboard:<uuid>` in a
rotation (UI-004, UI-013, DASH-T06).

One `/view` request per refresh, at the kiosk's `refresh` if given, else
the dashboard's own interval; graph cards load as they come into view.
The same freshness line, stale note, and signed-out handling as the
built-in kiosk dashboards apply. A dashboard that no longer exists takes
the whole screen with what to do, as an unknown dashboard name does. So does a device that vakr does not
have, in words of its own.

Example: `<KioskDashboard id={uuid} settings={{ refreshMs: null, window: '15m' }} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { ApiFailure } from '#lib/api/errors.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import PageBody from '#lib/dashboards/PageBody.svelte';
	import { placedSections } from '#lib/dashboards/placed.ts';
	import { setPageMemory } from '#lib/dashboards/page-memory.ts';
	import SectionGrid from '#lib/dashboards/SectionGrid.svelte';
	import { dashboardViewQuery, viewInterval } from '#lib/query/reads-dashboards.ts';
	import type { RotationPosition } from '#lib/state/kiosk.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import type { BoardSettings } from './boards.ts';
	import KioskHeader from './KioskHeader.svelte';
	import KioskNotice from './KioskNotice.svelte';

	interface Props {
		id: string;
		/** The device that a page for any device opens for. */
		device?: string | null;
		settings: BoardSettings;
		position?: RotationPosition | null;
		paused?: boolean;
		onPause?: () => void;
	}

	const { id, device = null, settings, position = null, paused = false, onPause }: Props = $props();
	setPageMemory();
	const query = createQuery(() => dashboardViewQuery(id, settings.refreshMs, device));
	const missing = $derived(
		query.error instanceof ApiFailure && query.error.kind === 'not_found'
			? query.error.message
			: null
	);
	/** The page is there, and the device of the address is not. */
	const noDevice = $derived(device !== null && missing?.startsWith('device ') === true);
	const gone = $derived(missing !== null && !noDevice);
	const shown = $derived(
		pageState(query, {
			partial: (d) =>
				d.telemetry.value === 'ok'
					? []
					: [`Current values unavailable: ${d.telemetry.reason ?? d.telemetry.text}.`]
		})
	);
</script>

{#if noDevice}
	<KioskNotice state="invalid" title="This device does not exist">
		<p>
			The address of this display names a device that vakr does not have: “{device}”. Open the page
			in vakr for a device, and use the kiosk address that it shows, or
			<a href="/kiosk">choose a dashboard</a>.
		</p>
	</KioskNotice>
{:else if gone}
	<KioskNotice state="invalid" title="This dashboard no longer exists">
		<p>
			The custom dashboard this display shows was deleted. Point the display at another one on
			<a href="/kiosk">the kiosk chooser</a>, or ask an admin to create it again.
		</p>
	</KioskNotice>
{:else}
	<KioskHeader
		title={[query.data?.name ?? 'Custom page', query.data?.device?.name].filter(Boolean).join(': ')}
		updatedAt={query.dataUpdatedAt}
		refreshMs={viewInterval(query.data, settings.refreshMs)}
		{position}
		{paused}
		{onPause}
	/>
	<PageStatus state={shown} label="Dashboard">
		{#snippet children(d)}
			{#if d.widgets.length === 0}<p>This page has no sections yet.</p>{/if}
			{#if d.about === 'device' && d.device === null}
				<p class="notice t-message t-attention" data-testid="needs-device">
					This page opens for one device. Add its ID to the address:
					<code>?device=&lt;uuid&gt;</code>, or in a rotation
					<code>dashboard:{d.dashboard_id}@&lt;uuid&gt;</code>. The page itself shows the whole
					address.
				</p>
			{/if}
			<PageBody view={d} stored range={{ preset: '24h' }}>
				<SectionGrid sections={placedSections(d)} />
			</PageBody>
		{/snippet}
	</PageStatus>
{/if}
