<!--
@component
Keeps the height of what a section drew while another range loads (UI-013; Appendix E.79 #12, E.80 #1).

A section takes its graphs away when the range changes: what they say is of the old one. Without their room the
page would get shorter, and a reader far down would lose their place.

Example: `<KeepRoom {loading} guess={230}><PageStatus … /></KeepRoom>`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';

	interface Props {
		/** The answers are on their way, and what is drawn is not what will be. */
		loading: boolean;
		/** CSS pixels until something was drawn; 0 where nothing need come. */
		guess?: number;
		children: Snippet;
	}

	const { loading, guess = 0, children }: Props = $props();
	/** The last size, to a part of a pixel. While it loads it cannot shrink: the box is at least this high. */
	let last = $state<DOMRectReadOnly>();
</script>

<div style:min-height={loading ? `${last?.height || guess}px` : null} bind:contentRect={last}>
	{@render children()}
</div>

<style>
	/* The margins of the content count in its height. */
	div {
		display: flow-root;
	}
</style>
