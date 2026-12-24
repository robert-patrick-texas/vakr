<!--
@component
One value of a table cell as the API words it (invariant 1, TIME-006, UI-015, E.59 #1).

The number and its unit never part. What the API adds in brackets, such as
"(stale)" or "(circuit rate)", is in small print and may go to the next line, so
a column is as narrow as its numbers. A missing value is "—", never 0, with its
reason in the title and for a screen reader. `side` is heard before the value, where
a cell holds in above out. `agedRow` is for a row whose cell of the age says "(stale)" for all its
values, because one sample gave them all: here the word is then only heard, and the value is faint
(E.59 #16).

Example: `<ValueText reading={row.current.in_rate} side="in" />`
-->
<script lang="ts">
	import type { Reading } from '#lib/api/types.ts';
	import { parted } from '#lib/format/readings.ts';

	interface Props {
		reading: Reading;
		/** Heard before the value, such as `in`. */
		side?: string;
		/** The row says its age once, in a cell of its own. */
		agedRow?: boolean;
	}

	const { reading, side, agedRow = false }: Props = $props();
	const OLD = '(stale)';
	const parts = $derived(parted(reading.text));
	const heard = $derived(agedRow && (parts[1]?.endsWith(OLD) ?? false));
	const note = $derived(heard ? parts[1]?.slice(0, -OLD.length).trim() : parts[1]);
	const why = $derived(reading.value === null ? (reading.reason ?? null) : null);
	const muted = $derived(reading.value === null || reading.stale);
</script>

{#if side}<span class="sr-only">{`${side} `}</span>{/if}<span class={{ muted }} title={why}>
	<span class="value">{parts[0]}</span>{note ? ' ' : ''}{#if note}<span class="note">
			{note}
		</span>{/if}{#if heard}<span class="sr-only">{` ${OLD}`}</span>{/if}{#if why}<span
			class="sr-only"
		>
			{` (${why})`}
		</span>{/if}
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
