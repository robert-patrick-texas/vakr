<!--
@component
"Retire region" and "Restore region" (META-009, META-014, E.41 #8; admins only).

A region is retired only while no site and no region in use is directly in
it; the page says how many are. Retired ones don't hold it.

Example: `<RetireRegion {record} {onSaved} {onReload} />`
-->
<script lang="ts">
	import { some } from '#lib/format/counts.ts';
	import { api, unwrap } from '#lib/api/client.ts';
	import type { RegionRecordOut } from '#lib/api/types.ts';
	import RetirePlace from './RetirePlace.svelte';

	interface Props {
		record: RegionRecordOut;
		onSaved: (answer: RegionRecordOut) => void;
		onReload: () => void;
	}

	const { record, onSaved, onReload }: Props = $props();
	const path = $derived({ region_uuid: record.id });
	const { version } = $derived(record);
	const retire = () =>
		unwrap(api.DELETE('/api/v1/regions/{region_uuid}', { params: { path, query: { version } } }));
	const restore = () =>
		unwrap(
			api.PATCH('/api/v1/regions/{region_uuid}', {
				params: { path },
				body: { version, retired: false }
			})
		);
</script>

{#snippet places()}
	{some(record.sites, 'site')} and {some(record.regions, 'region')} in use are directly in this region.
	Move or retire them first, then retire it. <a href="/sites">Show the sites and regions</a>
{/snippet}

<RetirePlace
	noun="region"
	{record}
	held={record.sites + record.regions > 0 ? places : null}
	retired="This region is retired. Nothing can be put in it until you restore it."
	keeps="Retiring keeps the region's name, and nothing can be put in it."
	{retire}
	{restore}
	{onSaved}
	{onReload}
/>
