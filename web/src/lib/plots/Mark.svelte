<!--
@component
One device of a plot, as one collector sees it: a link to its page, with its words beside it
(Appendix E.63 #19, #20; UI-011, UI-013, MPOS-008).

The place to point at is larger than the shape. On a wall display the mark is no link. `children` draws
more than the shape, such as a bar.

Example: `<Mark {row} {who} collector={0} state="well" x={10} y={10} />`
-->
<svelte:options namespace="svg" />

<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { DelayRow } from '#lib/api/types.ts';
	import { deviceHref } from '#lib/links.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import { deviceLines, type MarkState } from './marks.ts';
	import Shape from './Shape.svelte';
	import { plotTip } from './tip.svelte.ts';

	interface Props {
		row: DelayRow;
		/** The collectors that the words tell of. */
		who: readonly string[];
		collector?: number;
		state?: MarkState;
		x?: number;
		y?: number;
		children?: Snippet;
	}

	const { row, who, collector = 0, state = 'well', x = 0, y = 0, children }: Props = $props();
	const tip = plotTip();
	const kiosk = inKiosk();
	const lines = $derived(deviceLines(row, who));
	const show = (event: Event & { currentTarget: Element }) => tip?.show(event.currentTarget, lines);
</script>

<!-- Svelte takes an `a` for a link of HTML: the namespace makes it one of the drawing. -->
<svelte:element
	this={'a'}
	xmlns="http://www.w3.org/2000/svg"
	class="mark"
	data-mark={row.name}
	data-state={state}
	href={kiosk ? undefined : deviceHref(row.device_id)}
	tabindex={kiosk ? undefined : -1}
	role={kiosk ? 'img' : undefined}
	aria-label={lines.join('. ')}
	onpointerenter={show}
	onpointerleave={tip?.hide}
	onfocus={show}
	onblur={tip?.hide}
>
	{#if children}
		{@render children()}
	{:else}
		<circle class="hit" cx={x} cy={y} r="11" />
		<Shape {state} {collector} {x} {y} />
	{/if}
</svelte:element>

<style>
	.mark {
		outline: none;
	}
	.mark :global(.hit) {
		fill: transparent;
	}
	.mark:focus-visible :global(.hit),
	.mark:hover :global(.hit) {
		stroke: var(--focus-ring);
		stroke-width: 2;
	}
</style>
