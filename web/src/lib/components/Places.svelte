<!--
@component
Where a page is: region, site, device, interface, each a link, with Previous and Next through the list
that the person came from (12.1, UI-009, UI-017; Appendix E.62 #19 to #21).

The time range of the address goes along with each link. A region leads to the page Sites, at that
region. A page that was not opened from a list, but by a search or its address, has no Previous and no Next.

The site is found by its name and its region's path. Until the sites are read, both are plain text, and on a
wall display they stay so (UI-013).

Example: `<Places site="Depot" region="Americas" name={row.name} kind="device" {id} />`
-->
<script lang="ts">
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import { deviceHref, interfaceHref, siteHref } from '#lib/links.ts';
	import { sitesQuery } from '#lib/query/reads-catalog.ts';
	import { keptRange } from '#lib/state/range.ts';
	import { noteStep, stepsAt, type TrailKind, type TrailRow } from '#lib/state/trail.ts';

	import Link from './Link.svelte';

	interface Props {
		/** The name of the site; null where there is none. */
		site: string | null;
		/** The path of its region, which tells two sites of one name apart (META-015). */
		region: string | null;
		/** The device around an interface. */
		device?: { id: string; name: string } | null;
		/** The page itself; the last place, and no link. */
		name: string;
		/** What the page shows, and its UUID, to find it in the noted list. */
		kind?: TrailKind;
		id?: string;
		/** Inside a section of a custom page: in the flow of the section, and with no list to go through (E.63 #1). */
		inside?: boolean;
	}

	const { site, region, device = null, name, kind, id, inside = false }: Props = $props();
	const sites = createQuery(() => sitesQuery());
	const place = $derived(
		sites.data?.items.find((s) => s.name === site && (s.region?.path ?? null) === region) ?? null
	);
	const range = $derived(keptRange(page.url.searchParams));
	const steps = $derived(kind && id && !inside ? stepsAt(kind, id) : null);
	const hrefOf = (to: string) =>
		kind === 'interface' ? interfaceHref(to, range) : deviceHref(to, range);
</script>

{#snippet step([to, title]: TrailRow, rel: 'prev' | 'next', words: string)}
	<a class="step" {rel} href={hrefOf(to)} {title} onclick={() => kind && noteStep(kind, to)}>
		{words}
	</a>
{/snippet}

<div class={['places', { inside }]} data-testid="places">
	<nav aria-label="Place">
		<ol>
			{#if region}
				<li>
					{#if place?.region}<Link href="/sites#region-{place.region.id}">
							{region}
						</Link>{:else}{region}{/if}
				</li>
			{/if}
			<!-- On a site's own page the name is the last place. -->
			{#if site && kind}
				<li>
					{#if place}<Link href={siteHref(place.id, range)}>{site}</Link>{:else}{site}{/if}
				</li>
			{/if}
			{#if device}<li><Link href={deviceHref(device.id, range)}>{device.name}</Link></li>{/if}
			<li aria-current="page">{name}</li>
		</ol>
	</nav>
	{#if steps}
		<nav class="steps" aria-label="The list you came from">
			<span class="muted">
				<a href={steps.href}>{steps.label}</a>, {steps.place} of {steps.count}
			</span>
			{#if steps.before}{@render step(steps.before, 'prev', '‹ Previous')}{/if}
			{#if steps.after}{@render step(steps.after, 'next', 'Next ›')}{/if}
		</nav>
	{/if}
</div>

<style>
	.places {
		display: flex;
		flex-wrap: wrap;
		gap: 0 1rem;
		justify-content: space-between;
		/* Up into the room above the page: what a person came for stays where it was (E.58 #2). */
		margin: -0.9rem 0 -2px;
		font-size: 0.87rem;
		line-height: 1.1rem;
	}
	.places.inside {
		margin: 0 0 0.1rem;
	}
	/* A notice above it goes into that room itself: the places stand right under it, and never behind it. */
	:global(.notes:has(+ .places)) {
		margin-top: -0.45rem;
	}
	:global(.notes) + .places {
		margin-top: -0.2rem;
	}
	ol {
		display: flex;
		flex-wrap: wrap;
		margin: 0;
		padding: 0;
		list-style: none;
	}
	li {
		min-width: 0;
		overflow-wrap: anywhere;
	}
	li + li::before {
		content: '›';
		margin: 0 0.4rem;
		color: var(--ink-muted);
	}
	.steps {
		display: flex;
		flex-wrap: wrap;
		gap: 0 0.8rem;
	}
	.step {
		min-width: 24px;
	}
</style>
