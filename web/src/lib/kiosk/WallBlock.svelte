<!--
@component
One block of the overview on a wall: a heading, and as many of its rows as the screen has room for
(UI-013; Appendix E.62 #26).

The heading says how many rows did not fit, so a wall never looks as if it showed everything.

Example: `<WallBlock title="WAN circuits, fullest first"><tr data-fit>…</tr></WallBlock>`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { fitRows } from './fit.ts';

	interface Props {
		title: string;
		/** Rows that the answer itself does not have, beyond those that did not fit. */
		more?: number;
		/** What the count in the heading counts, where it is not the rows, such as `devices`. */
		of?: string;
		/** Rows of the block, each with `data-fit`, and `data-count` where one stands for many. */
		children: Snippet;
		/** Always shown, under the rows. */
		foot?: Snippet;
		testid?: string;
	}

	const { title, more = 0, of, children, foot, testid }: Props = $props();
	const id = $props.id();
	let hidden = $state(0);
	const rest = $derived(hidden + more);
</script>

<section class="block t-panel" aria-labelledby={id} data-testid={testid}>
	<h2 {id}>
		<span class="title">{title}</span>
		{#if rest > 0}<span class="muted rest">and {rest} more{of ? ` ${of}` : ''}</span>{/if}
	</h2>
	<div class="rows" {@attach fitRows((n) => (hidden = n))}>{@render children()}</div>
	{@render foot?.()}
</section>

<style>
	.block {
		display: flex;
		flex-direction: column;
		min-width: 0;
		min-height: 0;
		padding: 0.3em 0.6em;
		overflow: hidden;
	}
	/* The count is whole; the title gives way. */
	h2 {
		display: flex;
		gap: 0.3em;
		align-items: baseline;
		margin: 0 0 0.15em;
		font-size: 1.02em;
		white-space: nowrap;
	}
	.title {
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.rest {
		flex: none;
		font-size: 0.85em;
		font-weight: 400;
	}
	.rows {
		flex: 1;
		min-height: 0;
		overflow: hidden;
	}
	.rows :global([hidden]) {
		display: none;
	}
</style>
