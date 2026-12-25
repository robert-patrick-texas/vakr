<!--
@component
Some devices by state and by the age of their evidence, as one strip of figures (12.2 item 1, UI-008;
Appendix E.62 #7, E.63 #1).

Every state that the API counts stands under its figure with its own count, so none is lost where two
share a figure. The figures open the device list with that filter. Without `links` they are plain text, for the
counts of a section that covers some devices alone. `children` adds more figures at the end.

Example: `<StateStrip devices={overview.devices} />`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { devicesHref } from '#lib/links.ts';
	import type { OverviewAnswer } from '#lib/query/reads.ts';
	import { stateFigures } from '#lib/sites/figures.ts';
	import Link from './Link.svelte';

	interface Props {
		devices: Pick<OverviewAnswer['devices'], 'by_status' | 'fresh' | 'stale' | 'never'>;
		links?: boolean;
		children?: Snippet;
	}

	const { devices: d, links = true, children }: Props = $props();
	const figures = $derived(stateFigures(d.by_status));
</script>

{#snippet count(filter: Parameters<typeof devicesHref>[0], words: string)}
	{#if links}<Link href={devicesHref(filter)}>{words}</Link>{:else}{words}{/if}
{/snippet}

<dl class="strip t-panel" aria-label="Device state" data-testid="state-figures">
	{#each figures as f (f.name)}
		<div data-figure={f.name}>
			<dt>{f.name}</dt>
			<dd class="value">{@render count({ state: [f.state] }, String(f.count))}</dd>
			<dd class="note" title={f.note}>{f.note}</dd>
		</div>
	{/each}
	<div data-figure="Evidence">
		<dt>Evidence</dt>
		<dd class="value">{@render count({ freshness: ['fresh'] }, `${d.fresh} fresh`)}</dd>
		<dd class="note">
			{@render count({ freshness: ['stale'] }, `${d.stale} stale`)},
			{@render count({ freshness: ['never'] }, `${d.never} never`)}
		</dd>
	</div>
	{@render children?.()}
</dl>

<style>
	.strip {
		display: grid;
		grid-template-columns: repeat(auto-fit, minmax(8.2em, 1fr));
		margin: 0.3rem 0 0.5rem;
		padding: 0.15rem 0;
	}
	.strip > :global(div) {
		padding: 0.1rem 0.7rem;
		min-width: 0;
		border-left: 1px solid var(--border);
	}
	.strip > :global(div:first-child) {
		border-left: 0;
	}
	.strip :global(:is(dt, .note)) {
		color: var(--ink-secondary);
		font-size: 0.8em;
		line-height: 1.35;
	}
	.strip :global(dd) {
		margin: 0;
	}
	.strip :global(.value) {
		font-size: 1.15em;
		font-weight: 600;
		line-height: 1.35;
		font-variant-numeric: tabular-nums;
	}
	.strip :global(.note) {
		overflow-wrap: anywhere;
	}
</style>
