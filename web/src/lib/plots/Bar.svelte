<!--
@component
One bar of a ranking: the delay now, the usual delay as a thick mark, and the lowest to the highest of
24 hours as a thin line (Appendix E.63 #18). A wide spread in the last 5 hours is a bracket from its lowest
to its highest step (#28).

Example: `<Bar position={p} place={0} across at={10} thick={11} on={x} />`
-->
<svelte:options namespace="svg" />

<script lang="ts">
	import type { DelayPosition } from '#lib/api/types.ts';
	import { placed } from './marks.ts';

	interface Props {
		position: DelayPosition;
		/** The collector's place among all, which gives the colour. */
		place: number;
		/** Lies down; else it stands. */
		across?: boolean;
		/** Its edge on the other axis. */
		at: number;
		thick: number;
		/** Where a delay stands on the axis. */
		on: (ms: number) => number;
	}

	const { position: p, place, across = false, at, thick, on }: Props = $props();
	const now = $derived(on(placed(p) ?? 0));
	const zero = $derived(on(0));
	const middle = $derived(at + thick / 2);
	const wide = $derived(
		p.spread && p.spread.low_ms !== null && p.spread.high_ms !== null
			? [on(p.spread.low_ms), on(p.spread.high_ms)]
			: null
	);
	const box = $derived(
		across
			? { x: zero, y: at, width: Math.max(1, now - zero), height: thick }
			: { x: at, y: now, width: thick, height: Math.max(1, zero - now) }
	);
	const along = (a: number, b: number) =>
		across ? { x1: a, x2: b, y1: middle, y2: middle } : { x1: middle, x2: middle, y1: a, y2: b };
	const over = (v: number) =>
		across
			? { x1: v, x2: v, y1: at - 1, y2: at + thick + 1 }
			: { x1: at - 2, x2: at + thick + 2, y1: v, y2: v };
</script>

<rect class={p.far ? 'far' : `own c${place % 3}`} {...box} rx="3" />
{#if p.low_ms !== null && p.high_ms !== null}
	<line class="range" {...along(on(p.low_ms), on(p.high_ms))} />
{/if}
{#if wide}
	<g class="wide" data-wide>
		<line {...along(wide[0] ?? 0, wide[1] ?? 0)} />
		{#each wide as end, i (i)}<line {...over(end)} />{/each}
	</g>
{/if}
{#if p.usual_delay_ms !== null}<line class="usual" {...over(on(p.usual_delay_ms))} />{/if}

<style>
	.c0 {
		--mark: var(--series-latency-1);
	}
	.c1 {
		--mark: var(--series-latency-2);
	}
	.c2 {
		--mark: var(--series-4);
	}
	.own {
		fill: color-mix(in srgb, var(--mark) 50%, var(--surface));
	}
	.far {
		fill: var(--status-warning);
	}
	.range {
		stroke: var(--ink-secondary);
	}
	.wide line {
		stroke: var(--ink-warning);
		stroke-width: 2.5;
	}
	.usual {
		stroke: var(--ink);
		stroke-width: 2;
	}
</style>
