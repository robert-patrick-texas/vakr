<!--
@component
The mark of use over the capacity: colour, icon and words together (RATE-008, UI-011, E.54 #4).

One mark for a row, under its use or its capacity, and only when the use of
a direction is over 100%. The row's numbers say which one. Use that is not
known is never marked.

Example: `<OverCapacity use={[row.in_p95_pct, row.out_p95_pct]} />`
-->
<script lang="ts">
	import { overCapacity } from '#lib/format/units.ts';
	import StatusBadge from './StatusBadge.svelte';

	interface Props {
		/** The use in each direction, in percent of its capacity; null when it is not known. */
		use: readonly unknown[];
	}

	const { use }: Props = $props();
</script>

{#if overCapacity(use)}
	<div data-testid="over-capacity">
		<StatusBadge small color="amber" icon="▲" label="Over capacity" />
	</div>
{/if}
