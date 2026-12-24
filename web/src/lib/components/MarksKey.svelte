<!--
@component
What the two marks of use mean, in one line under a list where one of them shows (E.59 #3).

Example: `<MarksKey {rows} />`
-->
<script lang="ts">
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { FULL_USE_PCT, HIGH_USE_PCT, useLevel } from '#lib/format/units.ts';

	interface Props {
		/** The rows of the list. */
		rows: readonly Pick<InterfaceListRow, 'current'>[];
	}

	const { rows }: Props = $props();
	const marked = $derived(
		rows.some(({ current: c }) => useLevel(c.in_util.value) || useLevel(c.out_util.value))
	);
</script>

{#if marked}
	<p class="row key" data-testid="marks-key">
		<span class="t-attention t-family-ink">▲ {HIGH_USE_PCT}% of the capacity or more</span>
		<span class="t-error t-family-ink">■ {FULL_USE_PCT}% or more</span>
	</p>
{/if}

<style>
	.key {
		font-size: 0.85em;
		margin: 0.3rem 0;
	}
</style>
