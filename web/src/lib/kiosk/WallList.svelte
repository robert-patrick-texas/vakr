<!--
@component
As many rows of a table as the wall has room for, and how many more there are (UI-013; Appendix E.62 #30).

Nobody scrolls a wall. The rows that do not fit are hidden, and the line below says how many they are, so a
display never looks as if it showed everything.

Example: `<WallList noun="circuit" more={total - rows.length}><WanTable {rows} /></WallList>`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { some } from '#lib/format/counts.ts';
	import { fitRows } from './fit.ts';

	interface Props {
		/** What a row is, such as `circuit`. */
		noun: string;
		/** Rows that the answer itself does not have. */
		more?: number;
		/** The table, each row with `data-fit`. */
		children: Snippet;
	}

	const { noun, more = 0, children }: Props = $props();
	let hidden = $state(0);
	const rest = $derived(hidden + more);
</script>

<div class="wall-list">
	<div class="rows" {@attach fitRows((n) => (hidden = n))}>{@render children()}</div>
	<p class="rest" data-testid="wall-rest">
		{#if rest > 0}and {some(rest, `more ${noun}`)}{/if}
	</p>
</div>

<style>
	.wall-list {
		display: flex;
		flex-direction: column;
		min-height: 0;
	}
	.rows {
		flex: 1;
		min-height: 0;
		overflow: hidden;
	}
	.rows :global([hidden]) {
		display: none;
	}
	/* Its room is there also while it says nothing, so that no row comes and goes with it. */
	.rest {
		flex: none;
		min-height: 1lh;
		margin: 0.2rem 0 0;
		font-weight: 600;
	}
</style>
