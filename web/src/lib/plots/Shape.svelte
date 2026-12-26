<!--
@component
The shape of a mark: the state first, then the collector (Appendix E.63 #19; WEB-T09, MPOS-008).

A device that answers has its collector's own shape: a circle, an open diamond, an open square. One
that is degraded is a triangle, one that gives no answer a cross, and one in maintenance or without a
reading a dashed ring. So the drawing reads without a colour.

Example: `<Shape state="well" collector={0} x={10} y={10} />`
-->
<svelte:options namespace="svg" />

<script lang="ts">
	import type { MarkState } from './marks.ts';

	interface Props {
		state: MarkState;
		/** The collector's place among all collectors, from 0. */
		collector: number;
		x: number;
		y: number;
	}

	const { state, collector, x, y }: Props = $props();
	const own = $derived(`own c${collector % 3}`);
</script>

{#if state === 'none'}
	<path class="none" d="M{x - 4.5} {y - 4.5}l9 9m0 -9l-9 9" />
{:else if state === 'trouble'}
	<path class="trouble c{collector % 3}" d="M{x} {y - 6}l6 11h-12z" />
{:else if state === 'apart'}
	<circle class="apart" cx={x} cy={y} r="4.5" />
{:else if collector % 3 === 0}
	<circle class={own} cx={x} cy={y} r="4.5" />
{:else if collector % 3 === 1}
	<path class="{own} open" d="M{x} {y - 5.5}l5.5 5.5l-5.5 5.5l-5.5 -5.5z" />
{:else}
	<rect class="{own} open" x={x - 4} y={y - 4} width="8" height="8" />
{/if}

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
		fill: var(--mark);
		stroke: var(--surface);
		stroke-width: 1.5;
	}
	.open {
		fill: var(--surface);
		stroke: var(--mark);
		stroke-width: 2;
	}
	.trouble {
		fill: var(--status-warning);
		stroke: var(--mark);
		stroke-width: 1.6;
	}
	.none {
		fill: none;
		stroke: var(--status-critical);
		stroke-width: 2.6;
	}
	.apart {
		fill: var(--surface);
		stroke: var(--ink-muted);
		stroke-width: 1.5;
		stroke-dasharray: 2 2;
	}
</style>
