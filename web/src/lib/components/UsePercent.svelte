<!--
@component
The use of one direction in percent, with a sign and a colour near the capacity (RATE-008,
UI-011, WEB-T09, E.59 #3).

From 80% it is amber with ▲, from 95% red with ■; a use above 100% stays as it is.
A screen reader hears the mark in words. A use that is not known has no mark and says why.
`bar` adds a small bar, for the WAN circuits; the number stands beside it, so
it is hidden from a screen reader.

Example: `<UsePercent reading={row.current.in_util} side="in" />`
-->
<script lang="ts">
	import type { Reading } from '#lib/api/types.ts';
	import { FULL_USE_PCT, HIGH_USE_PCT, useLevel } from '#lib/format/units.ts';
	import ValueText from './ValueText.svelte';

	interface Props {
		reading: Reading;
		side?: string;
		bar?: boolean;
		/** The row says its age once, in a cell of its own. */
		agedRow?: boolean;
	}

	const { reading, side, bar = false, agedRow = false }: Props = $props();
	const level = $derived(useLevel(reading.value));
	const share = $derived(typeof reading.value === 'number' ? Math.min(100, reading.value) : null);
	const family = $derived(level === 'high' ? 't-attention' : level ? 't-error' : null);
	const WORDS = {
		high: `${HIGH_USE_PCT}% or more`,
		full: `${FULL_USE_PCT}% or more`,
		over: 'over capacity'
	};
</script>

<span
	class={['use', family, family && 't-family-ink']}
	data-use={level}
	title={level ? WORDS[level] : undefined}
>
	{#if bar && share !== null}
		<svg class="bar" viewBox="0 0 40 6" width="40" height="6" aria-hidden="true">
			<rect class="track" width="40" height="6" rx="1" />
			<rect class="fill" width={share * 0.4} height="6" rx="1" />
		</svg>
	{/if}
	<span class={{ beside: bar }}>
		<!-- No space here: the sign never parts from its number. -->{#if level}<span
				aria-hidden="true"
			>
				{level === 'high' ? '▲' : '■'}&nbsp;
			</span>{/if}<ValueText {reading} {side} {agedRow} />{#if level}<span class="sr-only">
				{`, ${WORDS[level]}`}
			</span>{/if}
	</span>
</span>

<style>
	.t-family-ink {
		font-weight: 600;
	}
	.bar {
		vertical-align: middle;
	}
	/* The room of "■ 263.2%": the bars of a column stand under each other whatever the number is. */
	.beside {
		display: inline-block;
		min-width: 5.3em;
		text-align: right;
	}
	.track {
		fill: color-mix(in srgb, currentColor 16%, transparent);
	}
	.fill {
		fill: color-mix(in srgb, currentColor 65%, transparent);
	}
</style>
