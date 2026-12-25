<!--
@component
The dashboards: the built-in ones, and the custom pages that operators make (12.1 "Dashboards", UI-004,
UI-008, SEC-006; ADR-041).

The built-in dashboards are the overview, rankings, high-priority interfaces, and WAN circuits. A custom
page holds any sections of the standard pages, for a set of devices or for any device. Everybody sees every
page; operators and admins make and change them, from nothing or from a copy of a standard page. Public
dashboards (UI-007) come in a later release; the page says so.
-->
<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { canEditPages } from '#lib/api/session.svelte.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import CopyToPage from '#lib/dashboards/CopyToPage.svelte';
	import { filterOptions } from '#lib/query/options.svelte.ts';
	import { dashboardsQuery } from '#lib/query/reads-dashboards.ts';
	import { pageState } from '#lib/state/page-state.ts';

	const custom = createQuery(() => dashboardsQuery());
	const shown = $derived(pageState(custom, { isEmpty: (d) => d.rows.length === 0 }));
	const catalog = filterOptions();
	const sites = $derived(catalog.value.sites.filter((s) => !s.retired));
	let site = $state('');
</script>

<svelte:head><title>Dashboards · vakr</title></svelte:head>

<h1>Dashboards</h1>
<div class="grid">
	<a class="card t-panel tile" href="/">
		<h2>Overview</h2>
		<p>Device state, health, high priority, WAN, top utilization and errors, events.</p>
	</a>
	<a class="card t-panel tile" href="/rankings">
		<h2>Rankings</h2>
		<p>Top utilization (p95) and top errors for 15 minutes to 24 hours, with filters.</p>
	</a>
	<a class="card t-panel tile" href="/high-priority">
		<h2>High-priority interfaces</h2>
		<p>Every High priority interface with current values.</p>
	</a>
	<a class="card t-panel tile" href="/wan">
		<h2>WAN circuits</h2>
		<p>Circuits with carrier, carrier circuit ID, capacity, and current use.</p>
	</a>
</div>

<section aria-labelledby="custom-h">
	<div class="heading">
		<h2 id="custom-h">Custom pages</h2>
		{#if canEditPages()}<a class="t-button" href="/dashboards/new">New page</a>{/if}
		<span class="muted">Everybody sees every page, and every operator can change it.</span>
	</div>
	<PageStatus
		state={shown}
		label="Custom pages"
		emptyText={canEditPages()
			? 'No custom pages yet. Make one, or copy a standard page.'
			: 'No custom pages yet. An operator can make them.'}
	>
		{#snippet children(d)}
			<ul class="custom">
				{#each d.rows as b (b.id)}
					<li>
						{#if b.problem}
							<strong>{b.name}</strong>
							<span class="muted">Can't be opened: {b.problem}</span>
						{:else}
							<a href="/dashboards/{b.id}">{b.name}</a>
							<span class="muted">
								{b.about === 'device' ? 'for any device' : 'for a set of devices'} ·
								{b.widgets} section{b.widgets === 1 ? '' : 's'} · refreshes every {b.refresh_s} s
							</span>
						{/if}
						{#if b.description}<div class="muted">{b.description}</div>{/if}
					</li>
				{/each}
			</ul>
		{/snippet}
	</PageStatus>
</section>
{#if canEditPages()}
	<section aria-labelledby="copy-h">
		<h2 id="copy-h">Start from a standard page</h2>
		<p class="muted">The copy has every section of the page. The standard page stays as it is.</p>
		<ul class="copies">
			<li>Overview <CopyToPage of="overview" /></li>
			<li>The page of a device <CopyToPage of="device" /></li>
			<li>
				<label>
					The page of the site
					<select bind:value={site}>
						<option value="" disabled>Choose a site</option>
						{#each sites as s (s.id)}<option value={s.id}>{s.name}</option>{/each}
					</select>
				</label>
				{#if site}<CopyToPage of="site" {site} />{/if}
			</li>
		</ul>
	</section>
{/if}
<p class="muted">Public dashboards for anonymous viewers are not in this release.</p>

<style>
	.tile {
		text-decoration: none;
	}
	.tile h2 {
		margin-top: 0;
		color: var(--ink-link);
	}
	.heading {
		display: flex;
		flex-wrap: wrap;
		align-items: baseline;
		gap: 0.2rem var(--gap);
	}
	.custom,
	.copies {
		list-style: none;
		padding: 0;
	}
	.custom li {
		margin-bottom: 0.6rem;
	}
	.custom a {
		font-size: 1.1rem;
		margin-right: 0.6rem;
	}
	.copies {
		display: grid;
		gap: 0.5rem;
		margin: 0;
	}
	.copies li {
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem 0.8rem;
		align-items: center;
	}
</style>
