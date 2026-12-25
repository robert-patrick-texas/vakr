<!--
@component
Delay and loss: what loses probes, and in the bottom quarter what loses nothing but is slow or shaky
(Appendix E.63 #16; the owner, 2026-12-24; WEB-T09).

Above the line the height is the loss. Below it the height is how many times the usual the delay or
the jitter is, whichever is more. A square around a mark says that it is the jitter. So a device that loses nothing
and is far from its usual stands apart from those that are well, which are not drawn. A device without a
reading, or without a usual figure to compare it with, has no place here: the words under the plot count it.

Example: `<LossPlot rows={drawn} {who} {order} />`
-->
<script lang="ts">
	import { some } from '#lib/format/counts.ts';
	import type { DelayPosition, DelayRow } from '#lib/api/types.ts';
	import { nameMarks } from './labels.ts';
	import { deviceHref } from '#lib/links.ts';
	import Mark from './Mark.svelte';
	import { hasPlace, markState, placed, views } from './marks.ts';
	import Name from './Name.svelte';
	import { noteNames, plotName } from './plot-names.svelte.ts';
	import PlotFrame from './PlotFrame.svelte';
	import { delayScale } from './scale.ts';

	interface Props {
		rows: DelayRow[];
		who: string[];
		order: string[];
	}

	const { rows, who, order }: Props = $props();
	noteNames(() => rows.map((r) => r.name));
	const [W, H, LEFT, RIGHT, TOP, FOOT] = [620, 430, 60, 30, 20, 34];
	/** Where the bottom quarter starts, and the most times that it shows. */
	const QUARTER = TOP + (H - TOP - FOOT) * 0.74;
	const TIMES = 8;
	const scale = $derived(
		delayScale(rows.flatMap((r) => views(r, who).map((p) => placed(p) ?? p.usual_delay_ms ?? 0)))
	);
	const x = $derived((ms: number) => LEFT + scale.share(ms) * (W - LEFT - RIGHT));
	const lost = (percent: number) => TOP + (1 - percent / 100) * (QUARTER - 14 - TOP);
	const times = (n: number) =>
		H -
		FOOT -
		8 -
		Math.min(1, Math.log(Math.max(1, n)) / Math.log(TIMES)) * (H - FOOT - QUARTER - 32);

	/**
	 * How many times its usual the delay and the jitter of a device are.
	 *
	 * @param p - What one collector sees.
	 * @returns Both, at least 1; a faster line counts as a slower one does.
	 */
	function against(p: DelayPosition): { delay: number; jitter: number } {
		const by = p.far?.times ?? 1;
		const usual = p.usual_jitter_ms;
		const jitter = p.judged_jitter_ms;
		return {
			delay: p.far && by > 0 ? Math.max(by, 1 / by) : 1,
			jitter: p.shaky && usual && jitter !== null ? jitter / usual : 1
		};
	}

	const marks = $derived(
		rows.flatMap((row) =>
			views(row, who)
				.filter((p) => hasPlace(p, false))
				.map((p) => {
					const { delay, jitter } = against(p);
					const state = markState(p);
					const loss = state === 'none' ? 100 : (p.loss_percent ?? 0);
					return {
						row,
						p,
						state,
						collector: order.indexOf(p.collector_id),
						named: p.stands_out,
						shaky: loss === 0 && jitter > delay,
						x: x(placed(p) ?? p.usual_delay_ms ?? 1),
						y: loss > 0 ? lost(loss) : times(Math.max(delay, jitter))
					};
				})
		)
	);
	const labels = $derived(nameMarks(marks, W, 13, (name) => plotName(name)));
</script>

<PlotFrame
	width={W}
	height={H}
	label="Delay and loss: {some(
		rows.length,
		'device'
	)}. The bottom quarter has those that lose nothing but are slow or shaky. Arrow keys go from device to device."
>
	<rect class="quarter" x={LEFT} y={QUARTER} width={W - LEFT - RIGHT} height={H - FOOT - QUARTER} />
	<line class="axis" x1={LEFT} x2={W - RIGHT} y1={QUARTER} y2={QUARTER} />
	<text class="strong" x={LEFT + 6} y={QUARTER + 14}>
		No loss, but slower or shakier than usual
	</text>
	{#each [20, 40, 60, 80, 100] as percent (percent)}
		<line class="gridline" x1={LEFT} x2={W - RIGHT} y1={lost(percent)} y2={lost(percent)} />
		<text x={LEFT - 10} y={lost(percent) + 4} text-anchor="end">{percent}%</text>
	{/each}
	{#each [2, 4, 8] as n (n)}
		<line class="gridline" x1={LEFT} x2={W - RIGHT} y1={times(n)} y2={times(n)} />
		<text x={LEFT - 10} y={times(n) + 4} text-anchor="end">{n} times</text>
	{/each}
	{#each scale.lines.filter((l) => l !== 2) as ms (ms)}
		<text x={x(ms)} y={H - FOOT + 15} text-anchor="middle">{ms} ms</text>
	{/each}
	<text x={W - RIGHT} y={H - 4} text-anchor="end">delay now</text>
	<text x="4" y="12">loss now</text>
	{#each marks as m (m.row.device_id + m.p.collector_id)}
		{#if m.shaky}<rect class="shaky" x={m.x - 8} y={m.y - 8} width="16" height="16" rx="3" />{/if}
		<Mark row={m.row} {who} collector={m.collector} state={m.state} x={m.x} y={m.y} />
	{/each}
	{#each labels as l (l.key)}
		<Name href={deviceHref(l.key)} title={l.whole}>
			<text class="name" x={l.x} y={l.y} text-anchor={l.anchor}>{l.text}</text>
		</Name>
	{/each}
</PlotFrame>

<style>
	.quarter {
		fill: var(--surface-alt);
	}
	.shaky {
		fill: none;
		stroke: var(--ink-warning);
		stroke-width: 1.6;
	}
</style>
