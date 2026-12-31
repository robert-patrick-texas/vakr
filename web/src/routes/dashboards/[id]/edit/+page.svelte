<!--
@component
Edit a custom page (UI-004, DB-003, SEC-006; operators and admins; Appendix E.63 #9 to #13).

The editor opens on the stored definition and its version. A page for any device is edited for one
device, which the address names. After a conflict the newer version can be opened instead.
-->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { page } from '$app/state';
	import { createQuery } from '@tanstack/svelte-query';
	import { canEditPages } from '#lib/api/session.svelte.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import PageEditor from '#lib/dashboards/PageEditor.svelte';
	import { fromDefinition } from '#lib/dashboards/editor.ts';
	import OpenedForm from '#lib/inventory/OpenedForm.svelte';
	import { query as qs } from '#lib/links.ts';
	import { dashboardQuery } from '#lib/query/reads-dashboards.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import { rangeParams, readRange, type GraphRange } from '#lib/state/range.ts';

	const id = $derived(page.params['id'] ?? '');
	const device = $derived(page.url.searchParams.get('device'));
	const range = $derived(readRange(page.url.searchParams));
	const definition = createQuery(() => dashboardQuery(id));
	const shown = $derived(pageState(definition));

	/**
	 * This editor's address for a device and a range.
	 *
	 * @param one - The device, or null.
	 * @param next - The range.
	 * @returns The path with its query.
	 */
	function address(one: string | null, next: GraphRange = range): string {
		return `/dashboards/${id}/edit${qs({ ...rangeParams(next), device: one })}`;
	}
</script>

<svelte:head><title>Edit {definition.data?.name ?? 'page'} · vakr</title></svelte:head>

<h1>Edit {definition.data?.name ?? 'page'}</h1>
{#if !canEditPages()}
	<p class="notice t-message t-attention">Only an operator or an admin can change pages.</p>
{:else}
	<PageStatus state={shown} label="Page">
		{#snippet children(d)}
			<OpenedForm record={d} read={() => definition.refetch()}>
				{#snippet children(opened, reload)}
					<PageEditor
						initial={fromDefinition(opened)}
						{id}
						version={opened.version}
						{device}
						to={(one) => address(one)}
						{range}
						onRange={(next, picked) =>
							void goto(address(device, next), { replace: !picked, reset: false })}
						onReload={reload}
					/>
				{/snippet}
			</OpenedForm>
		{/snippet}
	</PageStatus>
{/if}
