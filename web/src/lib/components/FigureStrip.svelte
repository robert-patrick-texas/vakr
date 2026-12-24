<!--
@component
The figures that a person reads first, in one strip (Appendix E.58 #2, #10).

Each figure has its name, its value, and a line under it: where it comes from, or why there is
none. A missing value is "—" with its reason, never 0 (invariant 1). A mark, such as "Over
capacity", stands under the figure it is about.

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

	interface Props {
		/** Names the strip for a screen reader. */
		label: string;
		figures: Figure[];
		testid?: string;
		/** Draws a mark under a figure, by its name. */
		mark?: Snippet<[string]>;
	}

	const { label, figures, testid = 'figures', mark }: Props = $props();
	const missing = (f: Figure) => f.reading.value === null;
</script>

<dl class="strip t-panel" aria-label={label} data-testid={testid}>
	{#each figures as f (f.name)}
		<div data-figure={f.name}>
			<dt>{f.name}</dt>
			<dd class={['value', { faint: missing(f) || f.reading.stale }]}>{f.reading.text}</dd>
			{const words = $derived(missing(f) && f.reading.reason ? f.reading.reason : (f.note ?? ''))}
			<dd class="note">
				<span class="words" title={words || null}>{words}</span>
				{@render mark?.(f.name)}
			</dd>
		</div>
	{/each}
</dl>

<style>
	.strip {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(9.5rem, 1fr));
		margin: 0.35rem 0 0.25rem;
		padding: 0.15rem 0;
	}
	.strip > div {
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
	.faint {
		color: var(--ink-muted);
	}
	.words {
		display: block;
		min-height: 1.3em;
	}
	/* One line where the figures stand beside each other: a long reason would push the graphs down.
	   The part with all facts has the whole of it. */
	@media (min-width: 60rem) {
		.words {
			overflow: hidden;
			text-overflow: ellipsis;
			white-space: nowrap;
		}
	}
</style>
