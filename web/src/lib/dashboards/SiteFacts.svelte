<!--
@component
The facts of one site: its code, its region, its time zone and its description (Appendix E.61 #4;
META-006, META-014, META-015).

Example: `<SiteFacts id="…" name="Mesa (West)" />`
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import Link from '#lib/components/Link.svelte';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import SiteLink from '#lib/components/SiteLink.svelte';
	import { devicesHref, interfacesHref } from '#lib/links.ts';
	import { sitesQuery } from '#lib/query/reads-catalog.ts';
	import { pageState } from '#lib/state/page-state.ts';

	interface Props {
		id: string;
		/** Its name of today; null when vakr no longer has it. */
		name: string | null;
	}

	const { id, name }: Props = $props();
	const sites = createQuery(() => sitesQuery());
	const shown = $derived(pageState(sites));
</script>

{#if name === null}
	<p>This site is no longer in vakr.</p>
{:else}
	<PageStatus state={shown} label="Site">
		{#snippet children({ items })}
			{const site = $derived(items.find((s) => s.id === id))}
			<dl class="facts">
				<dt>Site</dt>
				<dd><SiteLink {name} {id} /></dd>
				{#if site}
					<dt>Code</dt>
					<dd>{site.code ?? '— (none yet)'}</dd>
					<dt>Region</dt>
					<dd>{site.region?.path ?? '— (none)'}</dd>
					<dt>Time zone</dt>
					<dd>{site.time_zone ?? '— (not set)'}</dd>
					<dt>Description</dt>
					<dd>{site.description || '— (none)'}</dd>
				{/if}
				<dt>Lists</dt>
				<dd>
					<Link href={devicesHref({ site: id })}>Its devices</Link>,
					<Link href={interfacesHref({ site: id })}>its interfaces</Link>
				</dd>
			</dl>
		{/snippet}
	</PageStatus>
{/if}
