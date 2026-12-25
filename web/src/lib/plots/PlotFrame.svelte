<!--
@component
The frame of a drawn plot: its size, its one Tab stop, and the words beside a mark (UI-011, WEB-T08;
Appendix E.63 #20).

Tab goes to one mark. The arrow keys go to the next one, Home and End to the first and the last, and
Enter opens the device. The names of the sites come after the marks, and open the pages of the sites. The words of the mark stand beside it. The drawing keeps its proportions and
is never wider than `width`, so its letters keep their size.

Example: `<PlotFrame width={620} height={400} label="Delay against usual">…</PlotFrame>`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { setPlotTip } from './tip.svelte.ts';

	interface Props {
		width: number;
		height: number;
		/** Says what the plot shows. */
		label: string;
		children: Snippet;
	}

	const { width, height, label, children }: Props = $props();
	const tip = setPlotTip();
	/**
	 * What the arrow keys go to: every mark, and after them the names of the sites.
	 *
	 * @param svg - The drawing.
	 * @returns The stops, in their order.
	 */
	const stops = (svg: SVGSVGElement) =>
		['[data-mark]', '[data-name]'].flatMap((one) => [...svg.querySelectorAll<SVGElement>(one)]);
	const STEPS: Record<string, number> = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };

	/**
	 * Go from mark to mark with the keyboard.
	 *
	 * @param event - The key, on a mark.
	 */
	function step(event: KeyboardEvent & { currentTarget: SVGSVGElement }): void {
		const marks = stops(event.currentTarget);
		const now = marks.findIndex((m) => m === document.activeElement);
		const by = STEPS[event.key];
		const to =
			event.key === 'Home' ? 0 : event.key === 'End' ? marks.length - 1 : by ? now + by : -1;
		const next = marks[to];
		if (event.key === 'Escape') tip.hide();
		if (now < 0 || !next || (by === undefined && !['Home', 'End'].includes(event.key))) return;
		event.preventDefault();
		next.focus();
	}

	/**
	 * Keep one Tab stop: the mark that the keyboard is on.
	 *
	 * @param event - The focus.
	 */
	function rove(event: FocusEvent & { currentTarget: SVGSVGElement }): void {
		for (const mark of stops(event.currentTarget))
			mark.setAttribute('tabindex', mark === event.target ? '0' : '-1');
	}

	/**
	 * Give a plot whose marks changed one Tab stop again.
	 *
	 * @param svg - The drawing.
	 * @returns What stops the watching.
	 */
	function oneStop(svg: SVGSVGElement) {
		const check = () => {
			const marks = stops(svg);
			if (marks.some((m) => m.getAttribute('tabindex') === '0')) return;
			marks[0]?.setAttribute('tabindex', '0');
		};
		check();
		const watch = new MutationObserver(check);
		watch.observe(svg, { childList: true, subtree: true });
		return () => watch.disconnect();
	}
</script>

<div class="plot" style:max-width="{width}px">
	<!-- The marks inside are the controls; the drawing only moves the focus between them. -->
	<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
	<svg
		viewBox="0 0 {width} {height}"
		role="group"
		aria-label={label}
		onkeydown={step}
		onfocusin={rove}
		{@attach oneStop}
	>
		{@render children()}
	</svg>
	{#if tip.lines.length > 0}
		<div class="tip t-popup" style:left="{tip.left}px" style:top="{tip.top}px" aria-hidden="true">
			{#each tip.lines as line, i (i)}<div class={{ first: i === 0 }}>{line}</div>{/each}
		</div>
	{/if}
</div>

<style>
	.plot {
		width: 100%;
		margin: 0 auto;
	}
	svg {
		display: block;
		width: 100%;
		height: auto;
		font-size: 12px;
	}
	svg :global(text) {
		fill: var(--ink-muted);
	}
	svg :global(.gridline) {
		stroke: var(--chart-grid);
		stroke-width: 1;
		fill: none;
	}
	svg :global(.axis) {
		stroke: var(--edge-control);
		stroke-width: 1;
		fill: none;
	}
	/* A name covers the lines under it, and never a colour of the drawing. */
	svg :global(.name),
	svg :global(.quiet) {
		paint-order: stroke;
		stroke: var(--surface);
		stroke-width: 3px;
	}
	svg :global(.name) {
		fill: var(--ink);
		font-weight: 600;
	}
	svg :global(.quiet),
	svg :global(.strong) {
		fill: var(--ink-secondary);
	}
	svg :global(.strong) {
		font-weight: 600;
	}
	.tip {
		position: fixed;
		z-index: 30;
		max-width: 22rem;
		padding: 0.3rem 0.6rem;
		font-size: 0.85rem;
		pointer-events: none;
	}
	.tip .first {
		font-weight: 600;
	}
</style>
