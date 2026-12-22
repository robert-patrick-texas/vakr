<!--
@component
Says which fields of a form the inventory source decides, in place of their controls, and links
to the record there (META-020, E.43 #20, #33).

Once `[inventory.source]` is taken out of the configuration, nobody changes
them until `vakr inventory adopt` runs, so it says that.

Example: `<DecidedThere labels={['Name', 'Site']} kind={record.form} hid={record.hid} />`
-->
<script lang="ts">
	import { inventorySource, listed } from './source.ts';
	import SourceLink from './SourceLink.svelte';

	interface Props {
		/** The labels of the fields that are left out; with none, nothing shows. */
		labels: string[];
		/** `region`, `site`, `circuit`, or the form of a device. */
		kind: string | null | undefined;
		hid: string | null | undefined;
	}

	const { labels, kind, hid }: Props = $props();
</script>

{#if labels.length > 0}
	<p class="notice t-message t-neutral" data-testid="decided-by-source">
		hirdir decides the {listed(labels)}.
		{#if inventorySource()}
			Change that there.
			<SourceLink {kind} {hid}>Open it in hirdir</SourceLink>
		{:else}
			vakr doesn’t follow hirdir any more: run <code>vakr inventory adopt</code> to change that here.
		{/if}
	</p>
{/if}
