<!--
@component
The sections of a custom page, in their order and their widths (UI-004, DASH-T06; Appendix E.61 #3,
E.63 #5).

The page, the editor and the wall display all render through this. A section has the full width, or half of
it; on a narrow screen a half is a whole. `controls` draws what the editor puts above a section.
At most 12 graph cards of pinned interfaces stand on one page (UI-016, E.31), the first ones.

Example: `<SectionGrid sections={[{ key: '0', number: 0, view }]} />`
-->
<script lang="ts" module>
	import type { WidgetView } from '#lib/api/types.ts';

	/** A section in its place. */
	export interface Placed {
		/** Its own key, which it keeps when it moves. */
		key: string;
		/** Its place in the page's answer, from 0. */
		number: number;
		title: string;
		kind: string;
		half: boolean;
		/** What it shows; null while there is no answer for it. */
		view: WidgetView | null;
	}
</script>

<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { openParts } from '#lib/state/open-parts.ts';
	import SectionBody from './SectionBody.svelte';

	interface Props {
		sections: Placed[];
		/** What stands above a section, by its place in the list. */
		controls?: Snippet<[number]>;
		/** What stands in the place of a section without an answer. */
		waiting?: Snippet<[number]>;
	}

	const { sections, controls, waiting }: Props = $props();
	/** Graph cards on one page (UI-016, Appendix E.31). */
	const CARDS_PER_PAGE = 12;
	const id = $props.id();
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
		<section
			class={['section t-panel', { half: s.half }]}
			aria-labelledby="{id}-{s.key}"
			data-widget={s.kind}
			data-section={n}
		>
			{@render controls?.(n)}
			<h2 id="{id}-{s.key}">{s.title}</h2>
			{#if s.view}
				<SectionBody view={s.view} number={s.number} cards={cards[n] ?? []} />
			{:else}{@render waiting?.(n)}{/if}
		</section>
	{/each}
</div>

<style>
	.sections {
		display: grid;
		grid-template-columns: repeat(2, minmax(0, 1fr));
		gap: 0.7rem;
	}
	.section {
		grid-column: 1 / -1;
		min-width: 0;
		padding: 0.5rem 0.8rem 0.7rem;
	}
	h2 {
		margin: 0 0 0.2rem;
		font-size: 1.05rem;
	}
	@media (min-width: 60rem) {
		.half {
			grid-column: auto;
		}
	}
</style>
