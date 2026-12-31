<!--
@component
Graphs of stacked bands under each other on one scale, so that their heights compare: the section "Stacked
bands", and the drawing "Stacked" of combined interfaces (UI-010; Appendix E.63 #23, E.80 #1).

Example: `<Stacks stacks={[{ flow: 'in', stack: stackOf(circuits, 'in') }]} subject="Internet" … />`
-->
<script lang="ts">
	import { FLOW_WORDS, type Flow, type Stack } from '#lib/charts/bands.ts';
	import { timeSpan } from '#lib/charts/plot-area.ts';
	import StackedBands from '#lib/charts/StackedBands.svelte';
	import { unitFor } from '#lib/charts/sums.ts';
	import { frameOf } from './page-frame.ts';

	interface Props {
		stacks: { flow: Flow; stack: Stack }[];
		/** Names the section on the page's slider. */
		subject: string;
		/** When the answers were made (UTC ISO 8601). */
		now: string;
		height: number;
	}

	const { stacks, subject, now, height }: Props = $props();
	const page = frameOf();
	const span = $derived(timeSpan(page().window));
	const top = $derived(Math.max(0, ...stacks.map((s) => s.stack.highest)));
	const unit = $derived(unitFor('bit/s', top));
</script>

{#each stacks as { flow, stack } (flow)}
	<StackedBands
		{stack}
		name={FLOW_WORDS[flow]}
		{subject}
		{top}
		{unit}
		{now}
		{span}
		zone={page().zone}
		{height}
	/>
{/each}
