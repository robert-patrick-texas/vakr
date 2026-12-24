<!--
@component
What the marks of a list mean, in one line under it (E.59 #3).

Example: `<MarksKey />`
-->
<script lang="ts">
	import { FULL_USE_PCT, HIGH_USE_PCT } from '#lib/format/units.ts';
</script>

<p class="row key" data-testid="marks-key">
	<span class="t-attention t-family-ink">▲ {HIGH_USE_PCT}% of the capacity or more</span>
	<span class="t-error t-family-ink">■ {FULL_USE_PCT}% or more</span>
</p>

<style>
	.key {
		font-size: 0.85em;
		margin: 0.3rem 0;
	}
</style>
