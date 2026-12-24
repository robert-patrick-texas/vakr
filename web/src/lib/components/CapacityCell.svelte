<!--
@component
What an interface's traffic is measured against, in a list's narrow column (RATE-008, E.59 #1).

The capacity and its source, once when both directions have the same, else in above out.
The source may go under the number.

Example: `<CapacityCell current={row.current} />`
-->
<script lang="ts">
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import ValueText from './ValueText.svelte';

	interface Props {
		current: Pick<InterfaceListRow['current'], 'in_capacity' | 'out_capacity'>;
	}

	const { current }: Props = $props();
</script>

{#if current.in_capacity.text === current.out_capacity.text}
	<ValueText reading={current.in_capacity} />
{:else}
	<div>in <ValueText reading={current.in_capacity} /></div>
	<div>out <ValueText reading={current.out_capacity} /></div>
{/if}
