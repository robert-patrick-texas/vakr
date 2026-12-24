<!--
@component
The first rows of a list, and the others at one press, so that the blocks below stay near (UI-008;
Appendix E.62 #7).

Example: `<FirstRows rows={o.wan.rows} total={o.wan.total} noun="WAN circuits" href="/wan">…</FirstRows>`
-->
<script lang="ts" generics="T">
	import type { Snippet } from 'svelte';

	/** Rows at first (E.62). */
	const FIRST = 5;

	interface Props {
		/** What the answer has. */
		rows: T[];
		/** How many there are in all. */
		total: number;
		/** Such as `WAN circuits`. */
		noun: string;
		/** The page with every one of them. */
		href: string;
		children: Snippet<[T[]]>;
	}

	const { rows, total, noun, href, children }: Props = $props();
	let whole = $state(false);
</script>

{@render children(whole ? rows : rows.slice(0, FIRST))}
<p class="row">
	{#if rows.length > FIRST}
		<button type="button" aria-expanded={whole} onclick={() => (whole = !whole)}>
			{whole ? `Show the first ${FIRST}` : `Show ${rows.length - FIRST} more`}
			<span class="sr-only">{noun}</span>
		</button>
	{/if}
	{#if total > 0}<a {href}>All {noun} ({total})</a>{/if}
</p>

<style>
	p {
		margin: 0.2rem 0;
	}
	button {
		padding: 0.1rem 0.6rem;
	}
</style>
