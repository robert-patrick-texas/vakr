<!--
@component
The button **Graph together** for the ticked rows of a list (UI-004, SEC-006; Appendix E.81).

It goes to the page that graphs the rows together. The address of that page holds the choice, so nothing is
saved. With too few or too many rows the button is off, and the words beside it say how many a graph takes.
Whoever has no panel to change the rows (`onClear`) gets the count and **Clear selection** here too.

Example: `<GraphTogether kind="combined" {selected} {labels} shown={ids} onClear={clear} />`
-->
<script lang="ts">
	import { focusOn } from '#lib/a11y/focus.ts';
	import { boundsOf, fits, togetherHref, type Together } from '#lib/dashboards/together.ts';
	import SelectedAway from '#lib/inventory/SelectedAway.svelte';

	interface Props {
		kind: Together;
		/** Selected UUIDs, from any page. */
		selected: string[];
		/** UUID to name, for the rows seen so far. */
		labels: Record<string, string>;
		/** The UUIDs of the rows that the list shows. */
		shown: string[];
		/** Clears the selection, for a reader without the panel that has this already. */
		onClear?: (() => void) | undefined;
	}

	const { kind, selected, labels, shown, onClear }: Props = $props();
	const id = $props.id();
</script>

<div class="row together" role="group" aria-label="Graph the selected rows">
	{#if fits(kind, selected.length)}
		<a class="t-button" href={togetherHref(kind, selected)} aria-describedby={id}>Graph together</a>
	{:else}
		<button type="button" disabled aria-describedby={id}>Graph together</button>
	{/if}
	<span {id} class="muted">{boundsOf(kind)} in one graph</span>
	{#if onClear}
		<!-- Clearing disables the button pressed, so the count takes the focus. -->
		<button
			type="button"
			disabled={selected.length === 0}
			onclick={() => {
				onClear();
				void focusOn('together-status');
			}}
		>
			Clear selection
		</button>
		<span id="together-status" role="status" tabindex="-1" data-testid="together-status">
			{selected.length} selected.
		</span>
	{/if}
</div>
{#if onClear}<SelectedAway {selected} {labels} {shown} />{/if}

<style>
	.together {
		margin: 0.3rem 0;
	}
</style>
