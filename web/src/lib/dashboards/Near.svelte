<!--
@component
Holds a graph only while it is near the window (Appendix E.63 #2, DASH-001).

Before it comes near, and after it has gone far, its room stays as high as it was, so nothing on the
page jumps. What is inside asks for its data when it is made, so a graph out of sight asks nothing.

Example: `<Near height={170}>{#snippet children()}<PingGraph … />{/snippet}</Near>`
-->
<script lang="ts">
	import { onMount, type Snippet } from 'svelte';
	import { whenNear } from './near.ts';

	interface Props {
		/** The room before it is first drawn, in CSS pixels. */
		height: number;
		children: Snippet;
	}

	const { height, children }: Props = $props();
	let box: HTMLDivElement;
	let near = $state(false);
	/** The room it had when it was last drawn. */
	let was = $state<number | null>(null);

	onMount(() =>
		whenNear(box, (now) => {
			if (!now && near) was = box.offsetHeight;
			near = now;
		})
	);
</script>

<div bind:this={box} data-near={near} style:min-height={near ? null : `${was ?? height}px`}>
	{#if near}{@render children()}{/if}
</div>
