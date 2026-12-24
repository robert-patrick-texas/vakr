<!--
@component
The line under a list of interfaces: what the two marks of use mean, where one of them shows
(E.59 #3), and what the counts of errors and drops count, for which the column has no room
(E.57 #12, E.59 #16).

Example: `<MarksKey {rows} />`
-->
<script lang="ts">
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { FULL_USE_PCT, HIGH_USE_PCT, useLevel } from '#lib/format/units.ts';

	interface Props {
		/** The rows of the list. */
		rows: readonly Pick<InterfaceListRow, 'current'>[];
		/** The list shows errors and drops too. */
		counts?: boolean;
	}

	const { rows, counts = true }: Props = $props();
	const marked = $derived(
		rows.some(({ current: c }) => useLevel(c.in_util.value) || useLevel(c.out_util.value))
	);
</script>

<p class="row key">
	{#if marked}
		<span class="row" data-testid="marks-key">
			<span class="t-attention t-family-ink">▲ {HIGH_USE_PCT}% of the capacity or more</span>
			<span class="t-error t-family-ink">■ {FULL_USE_PCT}% or more</span>
		</span>
	{/if}
	{#if counts && rows.length > 0}
		<span class="muted" data-testid="counts-key">
			Errors and drops: packets in/out since the last sample
		</span>
	{/if}
</p>

<style>
	.key {
		font-size: 0.85em;
		margin: 0.3rem 0;
	}
</style>
