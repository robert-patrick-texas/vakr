<!--
@component
A custom page (UI-004, UI-010, UI-013, UI-014, MPOS-008, DASH-T06; ADR-041; Appendix E.63).

One `/view` request for each refresh, at the page's own interval, resolves every section with current values.
Graphs and plots load as they come near the window, and one slider moves the mark on all of them. The
page says how fresh the answer is, keeps it on screen marked stale when a refresh fails, and names
the position that the values come from. A page for any device takes its device from the address.
Everybody sees every page; operators and admins get Edit and Copy. While another device is read, only the name of the
page and the way to the devices stay: no value of the device before stands under the new one's address (E.63 #8).
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import { canEditPages } from '#lib/api/session.svelte.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import type { DashboardView } from '#lib/api/types.ts';
	import DeviceBar from '#lib/dashboards/DeviceBar.svelte';
	import OtherPages from '#lib/dashboards/OtherPages.svelte';
	import PageBody from '#lib/dashboards/PageBody.svelte';
	import { placedSections } from '#lib/dashboards/placed.ts';
	import { setPageMemory } from '#lib/dashboards/page-memory.ts';
	import SectionGrid from '#lib/dashboards/SectionGrid.svelte';
	import { query as qs } from '#lib/links.ts';
	import { dashboardViewQuery } from '#lib/query/reads-dashboards.ts';
	import { fetchedAt, pageState } from '#lib/state/page-state.ts';
	import { rangeParams, readRange, type GraphRange } from '#lib/state/range.ts';

	const id = $derived(page.params['id'] ?? '');
	const device = $derived(page.url.searchParams.get('device'));
	const range = $derived(readRange(page.url.searchParams));
	const query = createQuery(() => dashboardViewQuery(id, null, device));
	setPageMemory();
	/** The last answer of any device: the head of the page stays while another device's is read. */
	let last = $state.raw<DashboardView | null>(null);
	$effect.pre(() => {
		if (query.data) last = query.data;
	});
	const head = $derived(query.data ?? (last?.dashboard_id === id ? last : null));
	const shown = $derived(
		pageState(query, {
			partial: (d) => [
				...(d.telemetry.value === 'ok'
					? []
					: [`Current values unavailable: ${d.telemetry.reason ?? d.telemetry.text}.`]),
				...(d.truncated ? ['The inventory is larger than one read covers (E.29).'] : [])
			]
		})
	);

	/**
	 * This page's address for a device and a range.
	 *
	 * @param one - The device, or null.
	 * @param next - The range.
	 * @returns The path with its query.
	 */
	function address(one: string | null, next: GraphRange = range): string {
		const params = next.preset === '24h' ? {} : rangeParams(next);
		return `/dashboards/${id}${qs({ ...params, device: one })}`;
	}
</script>

<svelte:head><title>{query.data?.name ?? 'Page'} · vakr</title></svelte:head>

{#snippet heading(h: DashboardView)}
	<header class="heading">
		<h1>{h.name}</h1>
		<span class="muted">
			{h.about === 'device' ? 'a page for any device' : 'a page for a set of devices'}
		</span>
		<div class="actions">
			<OtherPages current={h.dashboard_id} />
			{#if canEditPages()}
				<a class="t-button" href="/dashboards/new?from={h.dashboard_id}">Copy page</a>
				<a class="t-button" href="/dashboards/{h.dashboard_id}/edit{qs({ device })}">Edit page</a>
			{/if}
		</div>
	</header>
	{#if h.description}<p class="about">{h.description}</p>{/if}
	{#if h.about === 'device'}<DeviceBar
			view={h}
			instead={query.data ? null : query.error ? 'Choose another device.' : 'Loading the device…'}
			to={(one) => address(one)}
		/>{/if}
{/snippet}

{#if head}{@render heading(head)}{/if}
<PageStatus state={shown} label="Page">
	{#snippet children(d)}
		{#if d.widgets.length === 0}
			<p>
				This page has no sections yet{canEditPages() ? '. Select Edit page to add some' : ''}.
			</p>
		{/if}
		<PageBody
			view={d}
			stored
			{range}
			onRange={(next, picked) =>
				void goto(address(device, next), { replace: !picked, reset: false })}
		>
			<SectionGrid sections={placedSections(d)} />
		</PageBody>
		<p class="muted foot" data-testid="dashboard-freshness">
			Data as of {fetchedAt(query.dataUpdatedAt)} from {d.position || 'no collector'} · refreshes every
			{d.refresh_s} s · on a wall display:
			<code>/kiosk/dashboard/{d.dashboard_id}{qs({ device: d.device?.device_id })}</code>
		</p>
	{/snippet}
</PageStatus>

<style>
	.heading {
		display: flex;
		flex-wrap: wrap;
		gap: 0.2rem 0.8rem;
		align-items: baseline;
	}
	/* The time bar brings its own room. */
	.heading:has(+ :global(:not(.time, .bar))) {
		margin-bottom: 0.3rem;
	}
	h1 {
		margin: 0;
		overflow-wrap: anywhere;
	}
	.actions {
		display: flex;
		flex-wrap: wrap;
		gap: 0.4rem;
		align-items: center;
		margin-left: auto;
	}
	.actions :is(a) {
		padding: 0.2rem 0.6rem;
	}
	.about {
		margin: 0.1rem 0 0.2rem;
	}
	.foot {
		margin: 0.6rem 0 0;
		font-size: 0.85rem;
	}
</style>
