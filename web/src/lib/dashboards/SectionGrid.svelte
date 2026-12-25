<!--
@component
The sections of a custom page, in their order and their widths (UI-004, DASH-T06; Appendix E.61 #3,
E.63 #5).

The page, the editor and the wall display all render through this. A section has the full width, or half of
it; on a narrow screen a half is a whole. `controls` draws what the editor puts above a section.
At most 12 graph cards of pinned interfaces stand on one page (UI-016, E.31), the first ones.

Example: `<SectionGrid sections={placedSections(view)} />`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { openParts } from '#lib/state/open-parts.ts';
	import type { SectionDrag } from './drag.svelte.ts';
	import type { Placed } from './placed.ts';
	import SectionFrame from './SectionFrame.svelte';

	interface Props {
		sections: Placed[];
		/** What stands above a section, by its place in the list. */
		controls?: Snippet<[number]>;
		/** What stands in the place of a section without an answer. */
		waiting?: Snippet<[number]>;
		/** What stands in the place of a section that was taken off. */
		left?: Snippet<[number]>;
		/** The drag of the editor, which marks where a section would go. */
		drag?: SectionDrag | undefined;
	}

	const { sections, controls, waiting, left, drag }: Props = $props();
	/** Graph cards on one page (UI-016, Appendix E.31). */
	const CARDS_PER_PAGE = 12;
	openParts();
	const cards = $derived(allocate(sections));

	/**
	 * Share the page's graph cards among the pinned interfaces, first come first served.
	 *
	 * @param all - The sections in order.
	 * @returns For each section, the rows that get a card.
	 */
	function allocate(all: Placed[]): InterfaceListRow[][] {
		let left = CARDS_PER_PAGE;
		return all.map(({ view: w }) => {
			if (w?.kind !== 'pinned_interfaces' || !w.graphs) return [];
			const take = w.entries.flatMap((e) => (e.row ? [e.row] : [])).slice(0, left);
			left -= take.length;
			return take;
		});
	}
</script>

<div class="sections">
	{#each sections as s, n (s.key)}
		{#if s.gone}
			<div class="left">{@render left?.(n)}</div>
		{:else}
			<SectionFrame
				section={s}
				place={n}
				cards={cards[n] ?? []}
				mark={drag?.lifted === s.key ? 'lifted' : drag?.drop?.at === n && drag.drop.side}
				{controls}
				{waiting}
			/>
		{/if}
	{/each}
</div>

<style>
	.sections {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 0.7rem;
	}
	.left {
		grid-column: 1 / -1;
	}
</style>
