<!--
@component
Names the address parameters that a list page does not use (12.3, E.31): the ones it does not
know, and a filter whose value it cannot read.

An old bookmark, such as `/wan?provider=Acme`, would otherwise show every
row and look like an answer. The list is still shown. The names are
anyone's text: they are bounded (`ignoredParams`) and shown as plain text.

Example: `<AddressNotice read={filters} />`
-->
<script lang="ts">
	import { page } from '$app/state';
	import { ignoredParams } from '#lib/state/filters.ts';

	interface Props {
		/** What the page read from the address, by parameter. */
		read: object;
	}

	const { read }: Props = $props();
	const ignored = $derived(ignoredParams(page.url.searchParams, read));
</script>

{#if ignored.names.length > 0}
	<p class="notice t-message t-attention" data-testid="ignored-parameters">
		Ignored in the address: {ignored.names.join(', ')}{ignored.more > 0
			? ` and ${ignored.more} more`
			: ''}. This page has no such filter, or cannot read its value.
	</p>
{/if}

<style>
	p {
		overflow-wrap: anywhere;
	}
</style>
