<!--
@component
One stretch of pings in one state, as a mark in a strip or in its key (ICMP-009, WEB-T09; Appendix
E.58 #4).

Each state has a shape as well as a colour: lost probes are half as high, "no answer" is crossed,
"maintenance" has a dashed edge, and "not measured" is hatched. The two patterns are those of
`StatePatterns` with the same `patterns`.

Example: `<svg><PingRect state="some" x="10%" width="2%" patterns={id} /></svg>`
-->
<script lang="ts">
	import type { PingState } from './ping.ts';

	interface Props {
		state: PingState;
		x: string;
		width: string;
		/** The ID that `StatePatterns` has. */
		patterns: string;
		/** The height of the strip, with a pixel of room above and below. */
		height?: number;
	}

	const { state, x, width, patterns, height = 14 }: Props = $props();
	const inside = $derived(height - 2);
	const half = $derived(Math.round(inside / 2) + 1);
</script>

{#if state === 'some'}
	<rect class="base" {x} {width} y="1" height={inside} />
	<rect class="some" {x} {width} y={1 + inside - half} height={half} />
{:else}
	<rect
		class={state}
		fill={state === 'none' || state === 'unmeasured' ? `url(#${patterns}-${state})` : undefined}
		{x}
		{width}
		y="1"
		height={inside}
	/>
{/if}

<style>
	.answered,
	.base {
		fill: color-mix(in srgb, var(--edge-good) 30%, var(--surface));
	}
	.some {
		fill: var(--edge-attention);
	}
	.maintenance {
		fill: var(--surface);
		stroke: var(--edge-neutral);
		stroke-dasharray: 2 2;
	}
</style>
