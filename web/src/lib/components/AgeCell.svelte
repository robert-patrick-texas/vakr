<!--
@component
How old a row's values are, with "(stale)" under it for all of them, and the lifecycle of the port
where the table has it (TIME-006, 12.5, E.59 #1, #16).

One sample gave all the measured values of a row, so the word stands once. With a lifecycle
the cell keeps two lines, as the rest of its row does.

Example: `<AgeCell reading={row.current.age} lifecycle={row.current.lifecycle} />`
-->
<script lang="ts">
	import type { Reading } from '#lib/api/types.ts';
	import { parted } from '#lib/format/readings.ts';
	import ValueText from './ValueText.svelte';

	interface Props {
		reading: Reading;
		lifecycle?: string;
	}

	const { reading, lifecycle }: Props = $props();
	const parts = $derived(parted(reading.text));
	/** A number and its unit never part: "23 h 59 min" breaks between the two pairs alone. */
	const pairs = $derived((parts[0] ?? '').split(/ (?=[0-9])/));
</script>

{#if reading.value === null}
	<ValueText {reading} />
{:else}
	<div class={{ muted: reading.stale, line: lifecycle }}>
		{#each pairs as pair, i (i)}{i > 0 ? ' ' : ''}<span class="line">{pair}</span>{/each}
	</div>
{/if}
{#if parts[1] || lifecycle}
	<div class="small line">
		{#if parts[1]}<span class="muted">{parts[1]}</span>{/if}
		{lifecycle ?? ''}
	</div>
{/if}

<style>
	.line {
		white-space: nowrap;
	}
	.small {
		font-size: 0.85em;
	}
</style>
