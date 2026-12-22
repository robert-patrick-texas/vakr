<!--
@component
What the last save or reload of a site or a region did: the changes or "nothing to change",
and any warning, such as records that `inventory.toml` names by the old name (META-006,
META-014, E.37).

It lives in the page, outside the form, so it stays when the page opens the
form again on the saved version. The button that was pressed goes away with
the old form, so the notice takes the keyboard's place (UI-011).

Example: `<PlaceSaved record={saved} added="Devices can name it now." />`
-->
<script lang="ts">
	import { onMount } from 'svelte';
	import type { PlaceRecord } from './place-forms.ts';

	interface Props {
		record: PlaceRecord;
		/** What a new record is good for, right after it was added; absent after a change. */
		added?: string;
		/** The admin asked for the newest version; nothing was saved. */
		reloaded?: boolean;
	}

	const { record, added, reloaded = false }: Props = $props();
	let box: HTMLElement;
	const said = $derived.by(() => {
		if (added) return `Added ${record.name}. ${added}`;
		if (reloaded)
			return `This is the newest version of ${record.name} (version ${record.version}).`;
		return record.changes.length
			? `Saved ${record.name} (version ${record.version}): ${record.changes.join('; ')}.`
			: 'Nothing to change.';
	});

	onMount(() => box.focus());
</script>

<div
	class="notice t-message t-neutral"
	role="status"
	tabindex="-1"
	data-testid="place-saved"
	bind:this={box}
>
	<p>{said}</p>
	{#each record.warnings as w (w.field)}<p><strong>Warning:</strong> {w.message}</p>{/each}
	<p><a href="/sites">Back to sites</a></p>
</div>
