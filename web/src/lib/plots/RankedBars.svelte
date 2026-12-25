<!--
@component
Delay as bars, the highest first (Appendix E.63 #18; MPOS-008, WEB-T09).

A bar is the delay now, one for each collector. The thick mark is the usual delay, and the thin line goes from
the lowest to the highest of 24 hours. A bar far from its usual is amber, and its number has the sign ▲.
A wide spread in the last 5 hours has a bracket on the bar and the sign ↕.
A device that gives no answer has the words, and no bar.

Example: `<RankedBars ranks={ranked(rows, who, true)} {who} {order} />`
-->
<script lang="ts">
	import Bar from './Bar.svelte';
	import Mark from './Mark.svelte';
	import { markState, placed } from './marks.ts';
	import Name from './Name.svelte';
	import { noteNames, plotName } from './plot-names.svelte.ts';
	import PlotFrame from './PlotFrame.svelte';
	import { lineText, QUARTERS, rankEnd, type Rank } from './ranks.ts';

	interface Props {
		ranks: Rank[];
		who: string[];
		order: string[];
	}

	const { ranks, who, order }: Props = $props();
	noteNames(() => ranks.filter((r) => !r.ofSite).map((r) => r.name));
	noteNames(() => ranks.filter((r) => r.ofSite).map((r) => r.name), 'site');
	const [W, LEFT, RIGHT] = [620, 168, 126];
	const one = $derived(who.length < 2);
	const line = $derived(one ? 19 : 8 + who.length * 10);
	const thick = $derived(one ? 11 : 9);
	const height = $derived(ranks.length * line + 22);
	const end = $derived(rankEnd(ranks));
	const x = $derived((ms: number) => LEFT + (Math.min(ms, end) / end) * (W - LEFT - RIGHT));
</script>

{#snippet name(r: Rank, top: number)}
	<text class={r.signs ? 'name' : 'quiet'} x={LEFT - 8} y={top + line / 2 + 4} text-anchor="end">
		{plotName(r.name, LEFT - 10, r.signs !== '', r.ofSite ? 'site' : 'device')}
	</text>
{/snippet}

<PlotFrame
	width={W}
	{height}
	label="Delay of {ranks.length}, the highest first. Arrow keys go from bar to bar."
>
	{#each QUARTERS as share (share)}
		<line class="gridline" x1={x(end * share)} x2={x(end * share)} y1="0" y2={height - 20} />
		<text x={x(end * share)} y={height - 5} text-anchor="middle">{lineText(end * share)}</text>
	{/each}
	{#each ranks as r, i (r.row.device_id)}
		{const top = $derived(i * line)}
		{const edge = $derived(
			(j: number) => top + (line - r.views.length * (thick + 1)) / 2 + j * (thick + 1)
		)}
		<Mark row={r.row} {who} state={r.far ? 'trouble' : 'well'}>
			<rect class="hit" x="1" y={top} width={W - 2} height={line} />
			{#each r.views as p, j (p.collector_id)}
				{#if placed(p) !== null}
					<Bar
						position={p}
						place={order.indexOf(p.collector_id)}
						across
						at={edge(j)}
						{thick}
						on={x}
					/>
				{/if}
			{/each}
		</Mark>
		<!-- The words are the link's name already, so they stand beside it and not in it. -->
		{#if r.ofSite}<Name href={r.href} site={r.name}>{@render name(r, top)}</Name>{/if}
		<g class="words" aria-hidden="true">
			{#if !r.ofSite}{@render name(r, top)}{/if}
			{#each r.views as p, j (p.collector_id)}
				{#if placed(p) === null}
					<text class="quiet" x={LEFT + 4} y={edge(j) + thick - 1}>
						{markState(p) === 'none' ? '✖ no answer' : '? no reading'}
					</text>
				{/if}
			{/each}
			<text class="number" x={W - 2} y={top + line / 2 + 4} text-anchor="end">{r.text}</text>
		</g>
	{/each}
</PlotFrame>

<style>
	.words {
		pointer-events: none;
	}
	.number {
		font-size: 11px;
		font-variant-numeric: tabular-nums;
	}
</style>
