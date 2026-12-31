<!--
@component
The figures that a person reads first, in one strip (Appendix E.58 #2, #10).

Each figure has its name, its value, and a line under it: where it comes from, or why there is
none. A missing value is "—" with its reason, never 0 (invariant 1). The line is never cut off: a
long reason takes a second line, so that nobody needs a pointer to read it. A figure with more to
say gets more of the strip. In a section of half the width they take as many lines as they need. A mark, such as "Over capacity", stands under the figure it is about.

Example: `<FigureStrip label="Now" figures={[{ name: 'Loss', reading: row.loss, note: 'from east' }]} />`
-->
<script lang="ts" module>
	import type { Reading } from '#lib/api/types.ts';

	/** One figure of the strip. */
	export interface Figure {
		name: string;
		reading: Pick<Reading, 'text' | 'value' | 'reason' | 'stale'>;
		/** The line under a value that is there. */
		note?: string;
	}
</script>

<script lang="ts">
	import type { Snippet } from 'svelte';
	import { parted } from '#lib/format/readings.ts';
	import { inHalfWidth } from '#lib/state/half-width.ts';

	interface Props {
		/** Names the strip for a screen reader. */
		label: string;
		figures: Figure[];
		testid?: string;
		/** Draws a mark under a figure, by its name. */
		mark?: Snippet<[string]>;
	}

	const { label, figures, testid = 'figures', mark }: Props = $props();
	const half = inHalfWidth();
	const missing = (f: Figure) => f.reading.value === null;
</script>

<dl class={['strip t-panel', { half }]} aria-label={label} data-testid={testid}>
	{#each figures as f (f.name)}
		<div data-figure={f.name}>
			<dt>{f.name}</dt>
			{const parts = $derived(parted(f.reading.text))}
			<dd class={['value', { faint: missing(f) || f.reading.stale }]}>
				{parts[0]}{#if parts[1]}<small>{` ${parts[1]}`}</small>{/if}
			</dd>
			{const words = $derived(missing(f) && f.reading.reason ? f.reading.reason : (f.note ?? ''))}
			<dd class="note">
				<span class="words">{words}</span>
				{@render mark?.(f.name)}
			</dd>
		</div>
	{/each}
</dl>

<style>
	.strip {
		display: flex;
		flex-wrap: wrap;
		margin: 0.35rem 0 0.25rem;
		padding: 0.15rem 0;
	}
	.strip > div {
		flex: 1 1 9.5rem;
		padding: 0.1rem 0.8rem;
		min-width: 0;
		border-left: 1px solid var(--border);
	}
	.strip > div:first-child {
		border-left: 0;
	}
	dt,
	.note {
		color: var(--ink-secondary);
		font-size: 0.8rem;
		line-height: 1.3;
	}
	dd {
		margin: 0;
		overflow-wrap: anywhere;
	}
	.value {
		font-size: 1.1rem;
		font-weight: 600;
		line-height: 1.3;
		font-variant-numeric: tabular-nums;
	}
	.value small {
		font-size: 0.75em;
		font-weight: 400;
		white-space: nowrap;
	}
	.faint {
		color: var(--ink-muted);
	}
	/* A mark stands beside the words where they leave the room. */
	.note {
		display: flex;
		flex-wrap: wrap;
		gap: 0 0.5rem;
		align-items: center;
	}
	.words {
		min-height: 1.3em;
	}
	/* All beside each other where the screen has the room, each as wide as its words ask for. */
	@media (min-width: 60rem) {
		.strip:not(.half) {
			flex-wrap: nowrap;
		}
		.strip:not(.half) > div {
			flex-basis: auto;
			min-width: 6.5rem;
		}
	}
</style>
