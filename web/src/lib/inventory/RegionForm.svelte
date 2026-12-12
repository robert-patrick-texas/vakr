<!--
@component
The add/edit region form (META-014, E.41; admins only).

The fields are those of a `[[regions]]` table in `inventory.toml`. A new
region is API-managed. Choosing another parent moves the region with
everything in it; the choices leave out the region itself and every region
inside it, so it can never be put inside itself.

Example: `<RegionForm record={null} onSaved={show} />` (add) or `<RegionForm {record} onReload={refetch} onSaved={show} />`
-->
<script module lang="ts">
	const FIELDS = [
		['name', 'Name', 'Unique in its parent, retired regions included; capitals don’t count.'],
		['code', 'Code', 'Optional, at most 40 characters.', 40],
		['parent', 'Parent', 'The region it is inside. None puts it at the top.'],
		['description', 'Description', 'Up to 4,096 characters.']
	] as const;
</script>

<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { api, unwrap } from '#lib/api/client.ts';
	import type { RegionCreate, RegionPatch, RegionRecordOut } from '#lib/api/types.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { regionsQuery } from '#lib/query/reads-catalog.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import { insideOf, regionChoices } from '#lib/state/places.ts';
	import { REGION_FIELDS, blank, regionDraft } from './place-forms.ts';
	import { createBody, patchBody } from './bodies.ts';
	import PlaceForm from './PlaceForm.svelte';

	interface Props {
		/** The stored region, or null to add one. */
		record: RegionRecordOut | null;
		onReload?: () => void;
		onSaved: (answer: RegionRecordOut) => void;
	}

	const { record, onReload, onSaved }: Props = $props();
	const query = createQuery(() => regionsQuery());
	const regions = $derived(query.data?.items ?? []);
	const before = $derived(record ? regionDraft(record) : blank(REGION_FIELDS));

	/**
	 * Add the region, or change it.
	 *
	 * @param draft - The form's inputs.
	 * @returns The stored record.
	 */
	function save(draft: typeof before): Promise<RegionRecordOut> {
		if (record === null) {
			return unwrap(
				api.POST('/api/v1/regions', { body: createBody<RegionCreate>(REGION_FIELDS, draft) })
			);
		}
		const path = { params: { path: { region_uuid: record.id } } };
		const body = patchBody<RegionPatch>(REGION_FIELDS, draft, before, record.version);
		return unwrap(api.PATCH('/api/v1/regions/{region_uuid}', { ...path, body }));
	}
</script>

<!-- The form opens once the regions are read, so the stored one is chosen from the start. -->
<PageStatus state={pageState(query)} label="Regions">
	<PlaceForm
		noun="region"
		{record}
		fields={FIELDS}
		{before}
		choice={{
			field: 'parent',
			regions: regionChoices(
				regions,
				before.parent,
				record ? insideOf(regions, record.id) : undefined
			)
		}}
		{save}
		{onReload}
		{onSaved}
	/>
</PageStatus>
