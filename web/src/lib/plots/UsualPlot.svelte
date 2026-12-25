<!--
@component
Delay now against the usual delay: only what is far from its usual, or gives no answer (Appendix
E.63 #16; E.60 #3, #4; WEB-T09).

The pale band is what counts as usual, by the rule of the server and the admin's setting. A device above it is
slower than usual, one below it faster. A device that gives no answer stands on top, over its usual
delay, and one without a usual delay at the left edge.

Example: `<UsualPlot rows={drawn} {who} {order} moves="large" />`
-->
<script lang="ts">
	import { some } from '#lib/format/counts.ts';
	import type { DelayRow, Moves } from '#lib/api/types.ts';
	import { nameMarks } from './labels.ts';
	import { deviceHref } from '#lib/links.ts';
	import Mark from './Mark.svelte';
	import { hasPlace, markState, placed, views } from './marks.ts';
	import Name from './Name.svelte';
	import { noteNames, plotName } from './plot-names.svelte.ts';
	import PlotFrame from './PlotFrame.svelte';
	import { delayScale, pointsText, type Spot } from './scale.ts';

	interface Props {
		rows: DelayRow[];
		who: string[];
		order: string[];
		/** The smaller moves that count, by the admin's setting. */
		moves: Moves;
	}

	const { rows, who, order, moves }: Props = $props();
	noteNames(() => rows.map((r) => r.name));
	const [W, H, LEFT, RIGHT, TOP, FOOT] = [620, 400, 66, 30, 26, 34];
	const scale = $derived(
		delayScale(
			rows.flatMap((r) => views(r, who).flatMap((p) => [placed(p) ?? 0, p.usual_delay_ms ?? 0]))
		)
	);
	const x = $derived((ms: number) => LEFT + scale.share(ms) * (W - LEFT - RIGHT));
	const y = $derived((ms: number) => TOP + (1 - scale.share(ms)) * (H - TOP - FOOT));

	/**
	 * The band that counts as usual.
	 *
	 * @returns The corners: the upper edge to the right, and the lower one back.
	 */
	function band(): Spot[] {
		const least = moves === 'large' ? Infinity : moves === '10ms' ? 10 : 5;
		const usual = Array.from({ length: 41 }, (_, i) => Math.exp((i / 40) * Math.log(scale.end)));
		const upper = (u: number) => Math.min(u < 3 ? 5 : u * 2, u + least);
		const lower = (u: number) => Math.max(u < 10 ? 1 : u / 2, u - least);
		return [
			...usual.map((u): Spot => [x(u), y(upper(u))]),
			...usual.reverse().map((u): Spot => [x(u), y(lower(u))])
		];
	}

	const marks = $derived(
		rows.flatMap((row) =>
			views(row, who)
				.filter((p) => hasPlace(p, true))
				.map((p) => {
					const delay = placed(p);
					return {
						row,
						p,
						state: markState(p),
						collector: order.indexOf(p.collector_id),
						named: p.stands_out || rows.length === 1,
						x: p.usual_delay_ms === null ? LEFT : x(p.usual_delay_ms),
						y: delay === null ? TOP - 9 : y(delay)
					};
				})
		)
	);
	const labels = $derived(nameMarks(marks, W, 11, (name) => plotName(name)));
</script>

<PlotFrame
	width={W}
	height={H}
	label="Delay now against usual: {some(
		rows.length,
		'device'
	)}. Arrow keys go from device to device."
>
	<polygon class="band" points={pointsText(band())} />
	{#each scale.lines.filter((l) => l !== 2) as ms (ms)}
		<line class="gridline" x1={x(ms)} x2={x(ms)} y1={TOP} y2={H - FOOT} />
		<line class="gridline" x1={LEFT} x2={W - RIGHT} y1={y(ms)} y2={y(ms)} />
		<text x={x(ms)} y={H - FOOT + 15} text-anchor="middle">{ms} ms</text>
		<text x={LEFT - 10} y={y(ms) + 4} text-anchor="end">{ms} ms</text>
	{/each}
	<text x={x(40)} y={y(40) + 4} text-anchor="middle">usual</text>
	<text x={W - RIGHT} y={H - 4} text-anchor="end">usual delay (median of 14 days)</text>
	<text x="4" y="12">delay now</text>
	{#each marks as m (m.row.device_id + m.p.collector_id)}
		<Mark row={m.row} {who} collector={m.collector} state={m.state} x={m.x} y={m.y} />
	{/each}
	{#each labels as l (l.key)}
		<Name href={deviceHref(l.key)} title={l.whole}>
			<text class="name" x={l.x} y={l.y} text-anchor={l.anchor}>{l.text}</text>
		</Name>
	{/each}
</PlotFrame>

<style>
	.band {
		fill: var(--edge-good);
		opacity: 0.14;
	}
</style>
