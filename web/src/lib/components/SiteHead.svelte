<!--
@component
What tells one site from another, and what a person can do with it: the first lines of its page (UI-009,
12.1, META-006, META-015; Appendix E.62 #8).

The worst state of its devices stands beside the name, with how many are in trouble, and apart from them how
many nobody can judge. The line under it
has the code, the region, the organizations that hirdir gives the devices, and the time at the site. The
links go to its devices and interfaces as lists, to its form for an admin, and to its record in hirdir.

Example: `<SiteHead {site} rows={devices.rows} />`
-->
<script lang="ts">
	import { onMount } from 'svelte';
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import type { DeviceRow, SiteOut } from '#lib/api/types.ts';
	import { formatZoned, knownZone } from '#lib/format/time.ts';
	import CopyToPage from '#lib/dashboards/CopyToPage.svelte';
	import SourceLink from '#lib/inventory/SourceLink.svelte';
	import { devicesHref, interfacesHref } from '#lib/links.ts';
	import { attentionText, devicesText } from '#lib/sites/board.ts';
	import { notPolled } from '#lib/sites/groups.ts';
	import { isMaintenance } from '#lib/sites/trouble.ts';
	import StatusBadge from './StatusBadge.svelte';

	interface Props {
		site: SiteOut;
		/** Its devices, the worst first; undefined until they are read. */
		rows: DeviceRow[] | undefined;
	}

	const { site, rows }: Props = $props();
	const attention = $derived(
		attentionText((rows ?? []).map(({ status }) => ({ ...status, count: 1 })))
	);
	const worst = $derived(rows?.[0]?.status ?? null);
	const operators = $derived([...new Set((rows ?? []).flatMap((r) => r.operator ?? []))].sort());
	const polled = $derived((rows ?? []).some((r) => !notPolled(r) || isMaintenance(r.status.label)));
	const zone = $derived(site.time_zone && knownZone(site.time_zone) ? site.time_zone : null);
	let now = $state(new Date());
	onMount(() => {
		const tick = setInterval(() => (now = new Date()), 10_000);
		return () => clearInterval(tick);
	});
</script>

<header>
	<div class="first">
		<h1>{site.name}</h1>
		{#if worst}<StatusBadge color={worst.color} icon={worst.icon} label={worst.label} />{/if}
		{#if site.retired}<span class="t-badge tag">Retired</span>{/if}
		{#if rows}
			<span data-testid="site-count">
				{#if rows.length === 0}
					no device
				{:else}
					{attention ?? `${devicesText(rows.length)}, none in trouble`}
				{/if}
			</span>
		{/if}
		<div class="actions">
			<a href={devicesHref({ site: site.id })}>Devices as a list</a>
			<a href={interfacesHref({ site: site.id })}>Interfaces as a list</a>
			{#if isAdmin()}<a href="/sites/{site.id}/edit">Edit</a>{/if}
			<SourceLink kind="site" hid={site.hid}>Open in hirdir</SourceLink>
			<CopyToPage of="site" site={site.id} />
		</div>
	</div>
	<p class="second" data-testid="site-line">
		{#each operators as o (o)}<b>{o}</b>{/each}
		<span>{site.code ? `code ${site.code}` : 'no code'}</span>
		<!-- The clock is no news: a screen reader hears it only where it reads. -->
		{#if zone}<span>local time {formatZoned(now, zone).slice(11, 16)} ({zone})</span>{/if}
		{#if site.description}<span>{site.description}</span>{/if}
	</p>
</header>
{#if rows && !polled}
	<p class="notice t-message t-neutral" data-testid="nothing-polled">
		{rows.length === 0
			? 'vakr has no device at this site, so nothing is measured here.'
			: 'vakr polls no device at this site now, so nothing is measured here.'}
	</p>
{/if}

<style>
	.first,
	.second {
		display: flex;
		flex-wrap: wrap;
		gap: 0.1rem 0.9rem;
		align-items: center;
	}
	h1 {
		margin: 0;
		overflow-wrap: anywhere;
	}
	.tag {
		padding: 0 0.4rem;
	}
	.actions {
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		gap: 0.2rem 0.9rem;
		margin-left: auto;
		font-size: 0.93rem;
	}
	.second {
		margin: 0.15rem 0 0.4rem;
		font-size: 0.93rem;
	}
</style>
