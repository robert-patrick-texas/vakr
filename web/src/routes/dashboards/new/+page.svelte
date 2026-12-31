<!--
@component
A new custom page: empty, or a copy (UI-004, SEC-006; operators and admins; Appendix E.61 #18, E.63 #13).

The address says what it starts from: `?about=set` or `?about=device` for an empty one,
`?copy=overview`, `?copy=device` or `?copy=site&site=<uuid>` for a standard page, `?from=<uuid>`
for another custom page, and `?with=combined&id=<uuid>&id=…` for what was graphed together (E.81). Nothing is stored before the first Save. A viewer is told who can make
pages; the API refuses them anyway.
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import { canEditPages } from '#lib/api/session.svelte.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import PageEditor from '#lib/dashboards/PageEditor.svelte';
	import { draftWith, newDraft, type Draft } from '#lib/dashboards/editor.ts';
	import { startsWith } from '#lib/dashboards/together.ts';
	import { startOf, startQuery } from '#lib/query/reads-dashboards.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import { readRange } from '#lib/state/range.ts';

	const start = $derived(startOf(page.url.searchParams));
	const together = $derived(startsWith(page.url.searchParams));
	const about = $derived(page.url.searchParams.get('about'));
	const device = $derived(page.url.searchParams.get('device'));
	const range = $derived(readRange(page.url.searchParams));
	const from = createQuery(() => ({ ...startQuery(start), enabled: start !== null }));
	const shown = $derived(pageState(from));

	/**
	 * This address with other choices.
	 *
	 * @param change - What changes.
	 * @returns The path with its query.
	 */
	function address(change: Record<string, string | null | undefined>): string {
		const next = new URLSearchParams(page.url.search);
		for (const [name, value] of Object.entries(change)) {
			if (value) next.set(name, value);
			else next.delete(name);
		}
		return `/dashboards/new?${next}`;
	}
</script>

<svelte:head><title>New page · vakr</title></svelte:head>

{#snippet editor(initial: Draft)}
	<PageEditor
		{initial}
		id={null}
		version={null}
		{device}
		to={(one) => address({ device: one })}
		{range}
		onRange={(next, picked) =>
			void goto(
				address(
					next.preset === null
						? { range: null, start: next.start, end: next.end }
						: { range: next.preset, start: null, end: null }
				),
				{ replace: !picked, reset: false }
			)}
	/>
{/snippet}

<h1>New page</h1>
{#if !canEditPages()}
	<p class="notice t-message t-attention">Only an operator or an admin can make pages.</p>
{:else if start !== null}
	<PageStatus state={shown} label="Page to copy">
		{#snippet children(draft)}
			<p class="muted">A copy with every section. The page that it comes from stays as it is.</p>
			{@render editor(draft)}
		{/snippet}
	</PageStatus>
{:else if together}
	<p class="muted">Give the page a name and save it. You can add more sections first.</p>
	{@render editor(draftWith(together.kind, together.ids))}
{:else if about === 'set' || about === 'device'}
	{@render editor(newDraft(about))}
{:else}
	<p>What is the page about?</p>
	<p class="row">
		<a class="t-button" href="/dashboards/new?about=set">A set of devices</a>
		<span class="muted">Plots, site graphs, tables and circuits that you choose.</span>
	</p>
	<p class="row">
		<a class="t-button" href="/dashboards/new?about=device">Any device</a>
		<span class="muted">Made once, and opened for each device.</span>
	</p>
{/if}
