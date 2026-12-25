<!--
@component
Browse devices by site, tag, group, carrier, and admin state (12.1 "Sites", UI-009).

Each entry opens the device list (or, for carriers, the interface list)
filtered to it. `SiteList` shows the sites, with the admins' controls.
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { devicesHref, interfacesHref } from '#lib/links.ts';
	import { labelsQuery } from '#lib/query/reads-catalog.ts';
	import { overviewQuery } from '#lib/query/reads.ts';
	import { ADMIN_STATE_LABELS, ADMIN_STATES } from '#lib/state/filters.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import SiteList from '#lib/components/SiteList.svelte';

	const tags = createQuery(() => labelsQuery('tags'));
	const groups = createQuery(() => labelsQuery('groups'));
	const overview = createQuery(() => ({
		...overviewQuery('15m'),
		refetchInterval: false as const
	}));
	const isEmpty = (d: { items: unknown[] }) => d.items.length === 0;
</script>

<svelte:head><title>Sites · vakr</title></svelte:head>

<h1>Sites, tags, groups, and carriers</h1>

<SiteList />

<div class="grid more">
	{#each [['Tags', 'tag', tags], ['Groups', 'group', groups]] as const as [title, key, q] (key)}
		<section class="card t-panel" aria-label={title}>
			<h2>{title}</h2>
			<PageStatus state={pageState(q, { isEmpty })} label={title} emptyText="None defined.">
				{#snippet children(d)}
					<ul>
						{#each d.items as item (item.id)}
							<li>
								<a href={devicesHref({ [key]: item.id })}>{item.name}</a>
								{#if item.description}<span class="muted">— {item.description}</span>{/if}
							</li>
						{/each}
					</ul>
				{/snippet}
			</PageStatus>
		</section>
	{/each}
	<section class="card t-panel" aria-labelledby="carrier-h">
		<h2 id="carrier-h">Carriers</h2>
		<PageStatus state={pageState(overview)} label="Carriers">
			{#snippet children(o)}
				<ul>
					{#each o.filters.carriers as c (c)}
						<li><a href={interfacesHref({ carrier: c })}>{c}</a></li>
					{:else}
						<li class="muted">No carrier is named on any interface.</li>
					{/each}
				</ul>
			{/snippet}
		</PageStatus>
	</section>
	<section class="card t-panel" aria-labelledby="admin-h">
		<h2 id="admin-h">Admin state</h2>
		<ul>
			{#each ADMIN_STATES as s (s)}
				<li>
					<a href={devicesHref({ admin_state: s, include_retired: s === 'retired' })}>
						{ADMIN_STATE_LABELS[s]}
					</a>
				</li>
			{/each}
		</ul>
	</section>
</div>

<style>
	.more {
		margin-top: var(--gap);
	}
	/* Links stacked in a list need 24 px between centres (WCAG 2.2 target size, UI-011). */
	ul {
		line-height: 1.8;
	}
</style>
