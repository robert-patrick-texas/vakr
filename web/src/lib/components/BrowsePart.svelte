<!--
@component
The quick filters of the overview, in a part that opens (12.2 item 8, UI-009; Appendix E.62 #7).

Each entry opens the device or the interface list for one carrier, region, tag or group; a site opens its
own page.

Example: `<BrowsePart filters={overview.filters} />`
-->
<script lang="ts">
	import { devicesHref, interfacesHref, siteHref } from '#lib/links.ts';
	import type { OverviewAnswer } from '#lib/query/reads.ts';
	import OpenPart from './OpenPart.svelte';

	interface Props {
		filters: OverviewAnswer['filters'];
	}

	const { filters }: Props = $props();
	const lists = $derived([
		['Carriers', filters.carriers.map((c) => [interfacesHref({ carrier: c }), c])],
		['Regions', filters.regions.map((r) => [devicesHref({ region: String(r[0]) }), String(r[1])])],
		['Sites', filters.sites.map((s) => [siteHref(String(s[0])), String(s[1])])],
		['Tags', filters.tags.map((t) => [devicesHref({ tag: String(t[0]) }), String(t[1])])],
		['Groups', filters.groups.map((g) => [devicesHref({ group: String(g[0]) }), String(g[1])])]
	] as [string, [string, string][]][]);
</script>

<OpenPart title="Browse" note="by carrier, region, site, tag or group">
	<p>
		<a href="/wan">WAN circuits ({filters.wan_circuits})</a> ·
		<a href="/high-priority">High-priority interfaces</a>
	</p>
	{#each lists as [title, list] (title)}
		{#if list.length > 0}
			<h3>{title}</h3>
			<p class="row">
				{#each list as [href, name] (href)}<a {href}>{name}</a>{/each}
			</p>
		{/if}
	{/each}
</OpenPart>

<style>
	h3 {
		margin: 0.5rem 0 0.1rem;
	}
	p {
		margin: 0.1rem 0;
	}
</style>
