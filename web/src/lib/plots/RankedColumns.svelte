<!--
@component
Delay as columns, the highest first (Appendix E.63 #18; MPOS-008, WEB-T09).

The same drawing as `RankedBars`, standing. A name that is far from its usual is bold and has the sign
▲, and one with a wide spread in the last 5 hours has the sign ↕.

Example: `<RankedColumns ranks={ranked(rows, who, true)} {who} {order} end={200} width={1240} />`
-->
<script lang="ts">
	import Bar from './Bar.svelte';
	import Mark from './Mark.svelte';
	import { markState, placed } from './marks.ts';
	import Name from './Name.svelte';
	import { noteNames, plotName } from './plot-names.svelte.ts';
	import PlotFrame from './PlotFrame.svelte';
	import { lineText, QUARTERS, type Rank } from './ranks.ts';

	interface Props {
		ranks: Rank[];
		who: string[];
		order: string[];
		/** The end of the scale, the same for each part of a long ranking. */
		end: number;
		width: number;
		/** Columns that the width has room for. */
		most: number;
	}

	const { ranks, who, order, end, width, most }: Props = $props();
	noteNames(() => ranks.filter((r) => !r.ofSite).map((r) => r.name));
	noteNames(() => ranks.filter((r) => r.ofSite).map((r) => r.name), 'site');
	/** The left edge has room for "1500 ms" in a wide font. */
	const [H, LEFT, FOOT, TOP] = [320, 68, 96, 10];
	const wide = $derived((width - LEFT - 8) / most);
	const thick = $derived(Math.min(22, (wide - 6) / Math.max(1, who.length)));
	const y = $derived((ms: number) => TOP + (1 - Math.min(ms, end) / end) * (H - TOP - FOOT));
	/** A name goes down and to the left: it ends over the foot, and the first one before the left edge. */
	const ROOM = 116;
	/** What the signs before the name take of it: none, one or two. */
	const SIGNS = [0, 16, 32] as const;
</script>

{#snippet name(r: Rank, left: number)}
	<text
		class={r.signs ? 'name' : 'quiet'}
		transform="translate({left + wide / 2 + 4} {H - FOOT + 14}) rotate(-40)"
		text-anchor="end"
	>
		{r.signs}
		{plotName(
			r.name,
			ROOM - SIGNS[r.signs === '' ? 0 : r.signs.length > 1 ? 2 : 1],
			r.signs !== '',
			r.ofSite ? 'site' : 'device'
		)}
	</text>
{/snippet}

<PlotFrame
	{width}
	height={H}
	label="Delay of {ranks.length}, the highest first. Arrow keys go from column to column."
>
	{#each QUARTERS as share (share)}
		<line class="gridline" x1={LEFT} x2={width - 8} y1={y(end * share)} y2={y(end * share)} />
		<text x={LEFT - 6} y={y(end * share) + 4} text-anchor="end">{lineText(end * share)}</text>
	{/each}
	{#each ranks as r, i (r.row.device_id)}
		{const left = $derived(LEFT + i * wide)}
		{const edge = $derived(
			(j: number) => left + (wide - r.views.length * (thick + 2)) / 2 + j * (thick + 2)
		)}
		<Mark row={r.row} {who} state={r.far ? 'trouble' : 'well'}>
			<rect class="hit" x={left} y={TOP} width={wide} height={H - TOP - 1} />
			{#each r.views as p, j (p.collector_id)}
				{#if placed(p) !== null}
					<Bar position={p} place={order.indexOf(p.collector_id)} at={edge(j)} {thick} on={y} />
				{/if}
			{/each}
		</Mark>
		<!-- The words are the link's name already, so they stand beside it and not in it. -->
		{#if r.ofSite}<Name href={r.href} site={r.name}>{@render name(r, left)}</Name>{/if}
		<g class="words" aria-hidden="true">
			{#each r.views as p, j (p.collector_id)}
				{#if placed(p) === null}
					<text class="quiet" x={edge(j) + thick / 2} y={y(0) - 5} text-anchor="middle">
						{markState(p) === 'none' ? '✖' : '?'}
					</text>
				{/if}
			{/each}
			{#if !r.ofSite}{@render name(r, left)}{/if}
		</g>
	{/each}
</PlotFrame>

<style>
	.words {
		pointer-events: none;
	}
</style>
