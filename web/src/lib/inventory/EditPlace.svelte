<!--
@component
The edit page of a site or a region: the form and the retire card on the stored version, and
what the last save did (META-006, META-008, META-009, META-014, DB-003, UI-011; admins only).

The form opens on the stored record and its version, and opens again on the
new version after a save or a restore. After a conflict, Reload reads the
newer version. A record that `inventory.toml` manages is read-only.

Example: `<EditPlace noun="site" {record} where={(r) => r.region && `In ${r.region.path}.`} {form} {retire} />`
-->
<script lang="ts" generics="R extends PlaceRecord">
	import type { Snippet } from 'svelte';
	import { isAdmin } from '#lib/api/session.svelte.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { pageState, type QueryLike } from '#lib/state/page-state.ts';
	import type { PlaceRecord } from './place-forms.ts';
	import PlaceSaved from './PlaceSaved.svelte';

	type Part = Snippet<[record: R, onSaved: (answer: R) => void, onReload: () => void]>;

	interface Props {
		noun: 'site' | 'region';
		record: QueryLike<R> & { refetch: () => Promise<{ data: R | undefined }> };
		/** Where the record is, in words, if anywhere. */
		where: (record: R) => string | null;
		form: Part;
		retire: Part;
	}

	const { noun, record, where, form, retire }: Props = $props();
	const shown = $derived(pageState(record));
	let last = $state<{ record: R; reloaded: boolean } | null>(null);
	const onSaved = (answer: R) => (last = { record: answer, reloaded: false });

	/**
	 * Read the newest version, and open the form on it.
	 */
	async function onReload(): Promise<void> {
		const { data } = await record.refetch();
		if (data) last = { record: data, reloaded: true };
	}
</script>

<svelte:head><title>Edit {record.data?.name ?? noun} · vakr</title></svelte:head>

<p><a href="/sites">← Sites</a></p>
{#if !isAdmin()}
	<p class="notice notice-amber">Only an admin can change {noun}s.</p>
{:else}
	<PageStatus state={shown} label={noun === 'site' ? 'Site' : 'Region'}>
		{#snippet children(d)}
			<h1>Edit {d.name}</h1>
			{#if where(d)}<p class="muted">{where(d)}</p>{/if}
			{#if last}<PlaceSaved {...last} />{/if}
			{#key d.version}
				{@render form(d, onSaved, () => void onReload())}
				{@render retire(d, onSaved, () => void onReload())}
			{/key}
		{/snippet}
	</PageStatus>
{/if}
