<!--
@component
An interface's marks and tier in words, and the keyword that gave the tier (META-011, 12.5, E.48).

Example: `<InterfaceMarks of={row.ref} />`
-->
<script lang="ts">
	import type { InterfaceRef } from '#lib/api/types.ts';
	import { markerWord } from '#lib/format/tiers.ts';

	interface Props {
		of: Pick<InterfaceRef, 'markers' | 'keyword'>;
	}

	const { of }: Props = $props();
</script>

{#each of.markers as m, i (m)}{i > 0 ? ' ' : ''}<span class="tag t-badge">
		{markerWord(m)}
	</span>{/each}
{#if of.keyword}<span class="muted small">by keyword {of.keyword}</span>{/if}

<style>
	.tag {
		display: inline-block;
		padding: 0 0.3rem;
		font-size: 0.8em;
		white-space: nowrap;
	}
	.small {
		font-size: 0.85em;
	}
</style>
