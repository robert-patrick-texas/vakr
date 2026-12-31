<!--
@component
The page that graphs together what a reader ticked in a list: one section of a custom page that nobody
saved (UI-004, SEC-006; Appendix E.81).

The address holds the choice, so a link or a bookmark opens the same graph. The API works the section out as it
does for the editor's preview, and the section is drawn as on a custom page. Operators and admins can go on to
the editor with **Save as page**.

Example: `<TogetherPage kind="combined" />`
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import { canEditPages } from '#lib/api/session.svelte.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { query as qs } from '#lib/links.ts';
	import { togetherQuery } from '#lib/query/reads-dashboards.ts';
	import { fetchedAt, pageState, viewNotes } from '#lib/state/page-state.ts';
	import { keptRange, rangeParams, readRange } from '#lib/state/range.ts';
	import PageBody from './PageBody.svelte';
	import { setPageMemory } from './page-memory.ts';
	import { placedSections } from './placed.ts';
	import SectionGrid from './SectionGrid.svelte';
	import { TOGETHER, boundsOf, chosenIn, fits, type Together } from './together.ts';

	interface Props {
		kind: Together;
	}

	const { kind }: Props = $props();
	setPageMemory();
	const { path, list, noun } = $derived(TOGETHER[kind]);
	const title = $derived(`${noun.charAt(0).toUpperCase()}${noun.slice(1)} together`);
	const ids = $derived(chosenIn(page.url.searchParams));
	const range = $derived(readRange(page.url.searchParams));
	const ready = $derived(fits(kind, ids.length));
	const query = createQuery(() => ({ ...togetherQuery(kind, ids), enabled: ready }));
	const shown = $derived(pageState(query, { partial: viewNotes }));
</script>

<svelte:head><title>{title} · vakr</title></svelte:head>

<header class="row heading">
	<h1>{title}</h1>
	<span class="muted">Not saved. The address of this page holds your choice.</span>
	{#if ready && canEditPages()}
		<a
			class="t-button save"
			href="/dashboards/new{qs({ with: kind, id: ids, ...keptRange(page.url.searchParams) })}"
		>
			Save as page
		</a>
	{/if}
</header>
{#if !ready}
	<p class="notice t-message t-attention" data-testid="together-bounds">
		A graph takes {boundsOf(kind)}, and this address names {ids.length}.
		<a href={list}>Tick them in the list</a>, then press Graph together.
	</p>
{:else}
	<PageStatus state={shown} label="Graph">
		{#snippet children(d)}
			<PageBody
				view={d}
				{range}
				onRange={(next, picked) =>
					void goto(`${path}${qs({ id: ids, ...rangeParams(next) })}`, {
						replace: !picked,
						reset: false
					})}
			>
				<SectionGrid sections={placedSections(d)} />
			</PageBody>
			<p class="muted foot">
				Data as of {fetchedAt(query.dataUpdatedAt)} from {d.position || 'no collector'} · refreshes every
				{d.refresh_s} s
			</p>
		{/snippet}
	</PageStatus>
{/if}

<style>
	.heading {
		margin-bottom: 0.4rem;
	}
	h1 {
		margin: 0;
	}
	.save {
		margin-left: auto;
		padding: 0.2rem 0.6rem;
	}
	.foot {
		margin: 0.6rem 0 0;
		font-size: 0.85rem;
	}
</style>
