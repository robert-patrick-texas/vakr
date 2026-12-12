<!--
@component
What the last save of a site or a region did: the changes or "nothing to change", and any
warning, such as records that `inventory.toml` names by the old name (META-006, META-014, E.37).

It lives in the page, outside the form, so it stays when the page opens the
form again on the saved version.

Example: `<PlaceSaved record={saved} added="Devices can name it now." />`
-->
<script lang="ts">
	import type { PlaceRecord } from './place-forms.ts';

	interface Props {
		record: PlaceRecord;
		/** What a new record is good for, right after it was added; absent after a change. */
		added?: string;
	}

	const { record, added }: Props = $props();
	const said = $derived(
		added
			? `Added ${record.name}. ${added}`
			: record.changes.length
				? `Saved ${record.name} (version ${record.version}): ${record.changes.join('; ')}.`
				: 'Nothing to change.'
	);
</script>

<div class="notice notice-gray" role="status" data-testid="place-saved">
	<p>{said}</p>
	{#each record.warnings as w (w.field)}<p><strong>Warning:</strong> {w.message}</p>{/each}
	<p><a href="/sites">Back to sites</a></p>
</div>
