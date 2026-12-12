<!--
@component
What an interface's traffic is measured against, with its source (RATE-008).

A circuit may be slower one way than the other. When both directions have
the same capacity it is shown once; when they differ, each is named.

Example: `<CapacityText current={row.current} compact />`
-->
<script lang="ts">
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import ReadingText from './ReadingText.svelte';

	interface Props {
		current: Pick<InterfaceListRow['current'], 'in_capacity' | 'out_capacity'>;
		compact?: boolean;
	}

	const { current, compact = false }: Props = $props();
</script>

{#if current.in_capacity.text === current.out_capacity.text}
	<ReadingText reading={current.in_capacity} {compact} />
{:else}
	in <ReadingText reading={current.in_capacity} {compact} />, out
	<ReadingText reading={current.out_capacity} {compact} />
{/if}
