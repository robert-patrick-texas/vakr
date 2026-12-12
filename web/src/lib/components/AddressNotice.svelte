<!--
@component
Names the address parameters that a list page does not know (12.3, E.31).

An old bookmark, such as `/wan?provider=Acme`, would otherwise show every
row and look like an answer. The list is still shown. The names are
anyone's text: they are bounded (`unknownParams`) and shown as plain text.

Example: `<AddressNotice known={Object.keys(filters)} />`
-->
<script lang="ts">
	import { page } from '$app/state';
	import { unknownParams } from '#lib/state/filters.ts';

	interface Props {
		/** The parameters that the page reads. */
		known: string[];
	}

	const { known }: Props = $props();
	const unknown = $derived(unknownParams(page.url.searchParams, known));
</script>

{#if unknown.names.length > 0}
	<p class="notice notice-amber" data-testid="unknown-parameters">
		Ignored in the address: {unknown.names.join(', ')}{unknown.more > 0
			? ` and ${unknown.more} more`
			: ''}. This page has no such filter.
	</p>
{/if}

<style>
	p {
		overflow-wrap: anywhere;
	}
</style>
