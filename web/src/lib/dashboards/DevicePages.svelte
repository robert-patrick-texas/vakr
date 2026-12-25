<!--
@component
The custom pages that open for any device, as links for one device, and a copy of its own page
(ADR-041; Appendix E.61 #2, E.63 #13; UI-004).

The line stands on the device page. Operators and admins get **Copy to a custom page**.

Example: `<DevicePages deviceId={id} />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { canEditPages } from '#lib/api/session.svelte.ts';
	import { query as qs } from '#lib/links.ts';
	import { dashboardsQuery } from '#lib/query/reads-dashboards.ts';
	import CopyToPage from './CopyToPage.svelte';

	interface Props {
		deviceId: string;
	}

	const { deviceId }: Props = $props();
	const pages = createQuery(() => dashboardsQuery());
	const mine = $derived((pages.data?.rows ?? []).filter((r) => r.about === 'device' && !r.problem));
</script>

{#if mine.length > 0 || canEditPages()}
	<section class="pages" aria-label="Custom pages">
		<b>Custom pages</b>
		{#each mine as p (p.id)}
			<a href="/dashboards/{p.id}{qs({ device: deviceId })}">{p.name}</a>
		{:else}
			<span class="muted">no page for any device yet</span>
		{/each}
		<CopyToPage of="device" device={deviceId} />
	</section>
{/if}

<style>
	.pages {
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem 1rem;
		align-items: center;
		padding: 0.4rem 0.2rem;
		border-bottom: 1px solid var(--border);
	}
</style>
