<!--
@component
Holds a graph, or a section, only while it is near the window (Appendix E.63 #2, DASH-001).

Before it comes near, and after it has gone far, its room stays as high as it was, so nothing on the
page jumps. What is inside asks for its data when it is made, so what is out of sight asks nothing.

With `stays` it is made when it first comes near, and then kept: a table reads nothing of its own. What has the
keyboard is never taken away. With `paper` it is made for a printer too, wherever it stands.

Example: `<Near height={170}>{#snippet children()}<PingGraph … />{/snippet}</Near>`
-->
<script lang="ts">
	import { flushSync, onMount, type Snippet } from 'svelte';
	import { whenNear } from './near.ts';

	interface Props {
		/** The room before it is first drawn, in CSS pixels. */
		height: number;
		/** Kept once it was near. */
		stays?: boolean;
		/** Drawn on paper, although it was never near. */
		paper?: boolean;
		children: Snippet;
	}

	const { height, stays = false, paper = false, children }: Props = $props();
	let box: HTMLDivElement;
	let near = $state(false);
	/** The room it had when it was last drawn. */
	let was = $state<number | null>(null);

	/**
	 * Follow the window.
	 *
	 * @param now - It is near now; false when it is far away.
	 */
	function follow(now: boolean): void {
		if (!now && near) {
			if (stays || box.contains(document.activeElement)) return;
			was = box.offsetHeight;
		}
		near = now;
	}

	onMount(() => {
		const stop = whenNear(box, follow);
		const print = () => flushSync(() => (near = true));
		if (paper) addEventListener('beforeprint', print);
		return () => {
			stop();
			removeEventListener('beforeprint', print);
		};
	});
</script>

<div bind:this={box} data-near={near} style:min-height={near ? null : `${was ?? height}px`}>
	{#if near}{@render children()}{/if}
</div>
