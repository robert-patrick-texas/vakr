<!--
@component
What the marks of the ping strips in a list mean, once for the list (WEB-T09; Appendix E.62 #3).

A step of a list's strip holds the polls of 15 minutes, so half a mark says "lost probes" and not
"some loss" (E.58 #4). A screen reader hears the words of each strip and not this key.

Example: `<PingKey patterns={id} />`
-->
<script lang="ts">
	import { STEP_WORDS, type PingState } from './ping.ts';
	import PingRect from './PingRect.svelte';

	interface Props {
		/** The ID of the list's `StatePatterns`. */
		patterns: string;
	}

	const { patterns }: Props = $props();
	const states = Object.entries(STEP_WORDS) as [PingState, string][];
</script>

<span class="key" aria-hidden="true">
	{#each states as [state, name] (state)}
		<span>
			<svg width="12" height="12">
				<PingRect {state} x="0" width="12" {patterns} height={12} />
			</svg>{name}
		</span>
	{/each}
</span>

<style>
	.key {
		display: inline-flex;
		flex-wrap: wrap;
		gap: 0 0.6rem;
		margin-left: 0.6rem;
		color: var(--ink-secondary);
		font-size: 0.85em;
		font-weight: 400;
	}
	svg {
		margin-right: 0.2rem;
		vertical-align: -2px;
	}
</style>
