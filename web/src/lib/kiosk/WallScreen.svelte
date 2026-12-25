<!--
@component
A display of the wall that is one screen, and never a scroll (UI-013; Appendix E.62 #26 and #30).

The layout gives it the height of the window. A list in it takes what the heading leaves (`WallList`).

Example: `<WallScreen><KioskHeader … /><WallList …>…</WallList></WallScreen>`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';

	interface Props {
		children: Snippet;
	}

	const { children }: Props = $props();
</script>

<div class="wall">{@render children()}</div>

<style>
	.wall {
		display: flex;
		flex: 1;
		flex-direction: column;
		min-height: 0;
		overflow: hidden;
	}
	.wall > :global(*) {
		flex: none;
	}
	.wall > :global(:is(.wall-list, .wall-pair)) {
		flex: 1;
	}
</style>
