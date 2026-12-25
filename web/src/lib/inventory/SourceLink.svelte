<!--
@component
A link to a record's page in the inventory source, such as hirdir (E.43 #23).

It shows nothing without a source, its address, or a key there. The other
host learns nothing of the page that the person came from.

Example: `<SourceLink kind="site" hid={site.hid}>Open it in hirdir</SourceLink>`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import { sourceHref } from './source.ts';

	interface Props {
		/** `region`, `site`, `circuit`, or the form of a device. */
		kind: string | null | undefined;
		hid: string | null | undefined;
		children: Snippet;
	}

	const { kind, hid, children }: Props = $props();
	/** On a wall display no link leads away (UI-013). */
	const kiosk = inKiosk();
	const href = $derived(kiosk ? null : sourceHref(kind, hid));
</script>

{#if href}<a {href} rel="noreferrer">{@render children()}</a>{/if}
