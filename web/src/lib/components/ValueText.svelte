<!--
@component
One value of a table cell as the API words it (invariant 1, TIME-006, UI-015, E.59 #1).

The number and its unit never part. What the API adds in brackets, such as
"(stale)" or "(circuit rate)", is in small print and may go to the next line, so
a column is as narrow as its numbers. A missing value is "—", never 0, with its
reason in the title and for a screen reader. `side` is heard before the value, where
a cell holds in above out.

Example: `<ValueText reading={row.current.in_rate} side="in" />`
-->
<script lang="ts">
	import type { Reading } from '#lib/api/types.ts';
	import { parted } from '#lib/format/readings.ts';

	interface Props {
		reading: Reading;
		/** Heard before the value, such as `in`. */
		side?: string;
	}

	const { reading, side }: Props = $props();
	const parts = $derived(parted(reading.text));
	const why = $derived(reading.value === null ? (reading.reason ?? null) : null);
	const muted = $derived(reading.value === null || reading.stale);
</script>

{#if side}<span class="sr-only">{`${side} `}</span>{/if}<span class={{ muted }} title={why}>
	<span class="value">{parts[0]}</span>{parts[1] ? ' ' : ''}{#if parts[1]}<span class="note">
			{parts[1]}
		</span>{/if}{#if why}<span class="sr-only">{` (${why})`}</span>{/if}
</span>

<style>
	.value {
		white-space: nowrap;
	}
	.note {
		font-size: 0.85em;
		color: var(--ink-muted);
	}
</style>
