<!--
@component
What the last site save did: the changes or "nothing to change", and any warning, such as
devices `inventory.toml` names by the old name after a rename (META-006, E.37).

It lives in the page, outside the form, so it stays when the page opens the
form again on the saved version.

Example: `<SiteSaved record={saved} created={false} />`
-->
<script lang="ts">
	import type { SiteRecordOut } from '#lib/api/types.ts';

	interface Props {
		record: SiteRecordOut;
		/** True right after the site was added. */
		created: boolean;
	}

	const { record, created }: Props = $props();
	const said = $derived(
		created
			? `Added ${record.name}. Devices can name it now.`
			: record.changes.length
				? `Saved ${record.name} (version ${record.version}): ${record.changes.join('; ')}.`
				: 'Nothing to change.'
	);
</script>

<div class="notice notice-gray" role="status" data-testid="site-saved">
	<p>{said}</p>
	{#each record.warnings as w (w.field)}<p><strong>Warning:</strong> {w.message}</p>{/each}
	<p><a href="/sites">Back to sites</a></p>
</div>
