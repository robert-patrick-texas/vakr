<!--
@component
A name that a plot writes, as a link to the page of what it names (12.1, UI-011, UI-013; Appendix E.63 #20,
#32).

The name of a site is a stop of the arrow keys, because its marks open the devices. The name of a device
is for the pointer alone: its mark is the same link, and has the words. On a wall display a name is no link.
`title` is the whole name, where the plot writes a part of it (E.62 #14).

Example: `<Name href={siteHref(id)} site="Houston"><text x="4" y="12">Houston</text></Name>`
-->
<svelte:options namespace="svg" />

<script lang="ts">
	import type { Snippet } from 'svelte';
	import { inKiosk } from '#lib/state/kiosk-context.ts';

	interface Props {
		href: string;
		/** The whole name of the site, where the link opens the page of a site. */
		site?: string | undefined;
		title?: string | undefined;
		children: Snippet;
	}

	const { href, site, title = site, children }: Props = $props();
	const kiosk = inKiosk();
</script>

{#if kiosk}
	<g aria-hidden="true">
		{#if title}<title>{title}</title>{/if}
		{@render children()}
	</g>
{:else}
	<!-- Svelte takes an `a` for a link of HTML: the namespace makes it one of the drawing. -->
	<svelte:element
		this={'a'}
		xmlns="http://www.w3.org/2000/svg"
		class="name-link"
		data-name={site}
		{href}
		tabindex="-1"
		aria-label={site && `Site ${site}`}
		aria-hidden={site ? undefined : 'true'}
	>
		{#if title}<title>{title}</title>{/if}
		{@render children()}
	</svelte:element>
{/if}

<style>
	.name-link:hover :global(text),
	.name-link:focus-visible :global(text) {
		text-decoration: underline;
	}
	.name-link:focus-visible {
		outline: 2px solid var(--focus-ring);
	}
</style>
