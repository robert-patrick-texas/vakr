<!--
@component
The edit page of a site or a region: the form and the retire card on the stored version, and
what the last save did (META-006, META-008, META-009, META-014, DB-003, UI-011; admins only).

The form opens on the stored record and its version, and opens again on the
new version after a save (`OpenedForm`). A restore puts the form on the new
version but keeps what was typed in it, unless someone else saved in between.
After a conflict, Reload reads the newer version. The retire card follows the
stored record, so it counts what is still in it. A record that `inventory.toml`
manages is read-only.

Example: `<EditPlace noun="site" {record} where={(r) => r.region && `In ${r.region.path}.`} {form} {retire} />`
-->
<script lang="ts" generics="R extends PlaceRecord">
	import type { Snippet } from 'svelte';
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { pageState, type QueryLike } from '#lib/state/page-state.ts';
	import type { PlaceRecord } from './place-forms.ts';
	import OpenedForm from './OpenedForm.svelte';
	import PlaceSaved from './PlaceSaved.svelte';

	type Part = Snippet<[record: R, onSaved: (answer: R) => void, onReload: () => void]>;

	interface Props {
		noun: 'site' | 'region';
		record: QueryLike<R> & {
			refetch: () => Promise<{ data: R | undefined; isSuccess: boolean }>;
		};
		/** Where the record is, in words, if anywhere. */
		where: (record: R) => string | null;
		form: Part;
		retire: Part;
	}

	const { noun, record, where, form, retire }: Props = $props();
	const shown = $derived(pageState(record));
	let last = $state<{ record: R; reloaded: boolean } | null>(null);
	const reloaded = (newest: R) => (last = { record: newest, reloaded: true });
</script>

<svelte:head><title>Edit {record.data?.name ?? noun} · vakr</title></svelte:head>

<p><a href="/sites">← Sites</a></p>
{#if !isAdmin()}
	<p class="notice t-message t-attention">Only an admin can change {noun}s.</p>
{:else}
	<PageStatus state={shown} label={noun === 'site' ? 'Site' : 'Region'}>
		{#snippet children(d)}
			<h1>Edit {d.name}</h1>
			{#if where(d)}<p class="muted">{where(d)}</p>{/if}
			{#key last}{#if last}<PlaceSaved {...last} />{/if}{/key}
			<OpenedForm record={d} read={() => record.refetch()} onReloaded={reloaded}>
				{#snippet children(opened, reload, open)}
					{const shown = $derived((answer: R, keep: boolean) => {
						last = { record: answer, reloaded: false };
						open(answer, keep);
					})}
					{@render form(opened, (answer) => shown(answer, false), reload)}
					{@render retire(d, (answer) => shown(answer, true), reload)}
				{/snippet}
			</OpenedForm>
		{/snippet}
	</PageStatus>
{/if}
