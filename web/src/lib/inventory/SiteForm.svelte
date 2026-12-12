<!--
@component
The add/edit site form (META-006, META-015, E.37, E.41; admins only).

The fields are those of a `[[sites]]` table in `inventory.toml`. A new site
is API-managed. The region is chosen by its path and sent by its UUID.

Example: `<SiteForm record={null} onSaved={show} />` (add) or `<SiteForm {record} onReload={refetch} onSaved={show} />`
-->
<script module lang="ts">
	const FIELDS = [
		['name', 'Name', 'Unique in its region, retired sites included.'],
		['code', 'Code', 'Optional, such as DAL1. Unique; capitals don’t count.'],
		['region', 'Region', 'The region it is in. Admins add regions on the Sites page.'],
		[
			'time_zone',
			'Time zone',
			'IANA name, such as America/Chicago. Information only: times show in the master time zone.'
		],
		['description', 'Description', 'Up to 4,096 characters.']
	] as const;
</script>

<script lang="ts">
	import { createQuery } from '@tanstack/svelte-query';
	import { api, unwrap } from '#lib/api/client.ts';
	import type { SiteCreate, SitePatch, SiteRecordOut } from '#lib/api/types.ts';
	import PageStatus from '#lib/components/PageStatus.svelte';
	import { regionsQuery } from '#lib/query/reads-catalog.ts';
	import { pageState } from '#lib/state/page-state.ts';
	import { regionChoices } from '#lib/state/places.ts';
	import { SITE_FIELDS, blank, siteDraft } from './place-forms.ts';
	import { createBody, patchBody } from './bodies.ts';
	import PlaceForm from './PlaceForm.svelte';

	interface Props {
		/** The stored site, or null to add one. */
		record: SiteRecordOut | null;
		onReload?: () => void;
		onSaved: (answer: SiteRecordOut) => void;
	}

	const { record, onReload, onSaved }: Props = $props();
	const regions = createQuery(() => regionsQuery());
	const before = $derived(record ? siteDraft(record) : blank(SITE_FIELDS));

	/**
	 * Add the site, or change it.
	 *
	 * @param draft - The form's inputs.
	 * @returns The stored record.
	 */
	function save(draft: typeof before): Promise<SiteRecordOut> {
		if (record === null) {
			return unwrap(
				api.POST('/api/v1/sites', { body: createBody<SiteCreate>(SITE_FIELDS, draft) })
			);
		}
		const path = { params: { path: { site_uuid: record.id } } };
		const body = patchBody<SitePatch>(SITE_FIELDS, draft, before, record.version);
		return unwrap(api.PATCH('/api/v1/sites/{site_uuid}', { ...path, body }));
	}
</script>

<!-- The form opens once the regions are read, so the stored one is chosen from the start. -->
<PageStatus state={pageState(regions)} label="Regions">
	<PlaceForm
		noun="site"
		{record}
		fields={FIELDS}
		{before}
		choice={{
			field: 'region',
			regions: regionChoices(regions.data?.items ?? [], before.region)
		}}
		{save}
		{onReload}
		{onSaved}
	/>
</PageStatus>
