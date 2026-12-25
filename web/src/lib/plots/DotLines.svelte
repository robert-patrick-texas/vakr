<!--
@component
Dots on lines: a line for each device, with a mark at its delay from each collector (Appendix E.63
#14, #18; MPOS-008, WEB-T09).

The scale is logarithmic, as in the radar. Two marks of a device have a line between them. The
highest delay comes first; a device that gives no answer comes before all, with a cross at the edge.

Example: `<DotLines ranks={ranked(rows, who, false)} {who} {order} />`
-->
<script lang="ts">
	import { some } from '#lib/format/counts.ts';
	import Mark from './Mark.svelte';
	import { markState, placed } from './marks.ts';
	import Name from './Name.svelte';
	import { noteNames, plotName } from './plot-names.svelte.ts';
	import PlotFrame from './PlotFrame.svelte';
	import type { Rank } from './ranks.ts';
	import { delayScale } from './scale.ts';

	interface Props {
		ranks: Rank[];
		who: string[];
		order: string[];
	}

	const { ranks, who, order }: Props = $props();
	noteNames(() => ranks.filter((r) => !r.ofSite).map((r) => r.name));
	noteNames(() => ranks.filter((r) => r.ofSite).map((r) => r.name), 'site');
	const [W, LEFT, RIGHT, LINE] = [620, 190, 130, 20];
	const height = $derived(ranks.length * LINE + 24);
	const scale = $derived(delayScale(ranks.flatMap((r) => r.views.map((p) => placed(p) ?? 0))));
	const x = $derived((ms: number) => LEFT + scale.share(ms) * (W - LEFT - RIGHT));
	const at = $derived((delay: number | null) => (delay === null ? W - RIGHT + 14 : x(delay)));
</script>

<PlotFrame
	width={W}
	{height}
	label="Delay of {some(
		ranks.length,
		'device'
	)}, the highest first. Arrow keys go from mark to mark."
>
	{#each scale.lines.filter((l) => l !== 2) as ms (ms)}
		<line class="gridline" x1={x(ms)} x2={x(ms)} y1="0" y2={height - 22} />
		<text x={x(ms)} y={height - 6} text-anchor="middle">{ms} ms</text>
	{/each}
	{#each ranks as r, i (r.row.device_id)}
		{const y = $derived(i * LINE + 11)}
		{const spots = $derived(r.views.map((p) => at(placed(p))))}
		<Name href={r.href} site={r.ofSite ? r.name : undefined} title={r.name}>
			<text class={r.signs ? 'name' : 'quiet'} x={LEFT - 14} y={y + 4} text-anchor="end">
				{plotName(r.name, LEFT - 16, r.signs !== '', r.ofSite ? 'site' : 'device')}
			</text>
		</Name>
		{#if spots.length > 1}
			<line class="axis" x1={spots[0]} x2={spots.at(-1)} y1={y} y2={y} />
		{/if}
		{#each r.views as p, j (p.collector_id)}
			<Mark
				row={r.row}
				{who}
				collector={order.indexOf(p.collector_id)}
				state={markState(p)}
				x={spots[j] ?? 0}
				{y}
			/>
		{/each}
		<text class="number" x={W - 2} y={y + 4} text-anchor="end">{r.text}</text>
	{/each}
</PlotFrame>

<style>
	.number {
		font-size: 11px;
		font-variant-numeric: tabular-nums;
	}
</style>
