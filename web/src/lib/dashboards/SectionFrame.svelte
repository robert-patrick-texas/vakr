<!--
@component
One section of a custom page in its frame: the controls of the editor, its title with its switches
beside it, and what it shows (UI-004; Appendix E.63 #5). What it shows waits until the section is near the
window (#2).

Example: `<SectionFrame section={placed} place={0} cards={[]} />`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { InterfaceListRow } from '#lib/api/types.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import Near from './Near.svelte';
	import { setSectionKey } from './page-memory.ts';
	import type { Placed } from './placed.ts';
	import { roomOf, staysDrawn } from './rooms.ts';
	import SectionBody from './SectionBody.svelte';
	import { setSectionTools } from './section-tools.svelte.ts';

	interface Props {
		section: Placed;
		/** Its place among those that are drawn, from 0. */
		place: number;
		cards: InterfaceListRow[];
		/** How a drag marks it. */
		mark?: string | false | undefined;
		controls?: Snippet<[number]> | undefined;
		waiting?: Snippet<[number]> | undefined;
	}

	const { section: s, place, cards, mark = false, controls, waiting }: Props = $props();
	const id = $props.id();
	const tools = setSectionTools();
	setSectionKey(() => s.key);
	const wall = inKiosk();
</script>

<section
	class={['section t-panel', { half: s.half, tight: s.half || wall }, mark]}
	aria-labelledby={id}
	data-widget={s.kind}
	data-section={place}
>
	{@render controls?.(place)}
	<div class="title">
		<h2 {id}>{s.title}</h2>
		{#if tools.content}<div class="tools">{@render tools.content()}</div>{/if}
	</div>
	{#if s.view}
		{const view = $derived(s.view)}
		<Near height={roomOf(view)} stays={staysDrawn(s.kind)} paper={staysDrawn(s.kind)}>
			{#key view.width}
				<SectionBody {view} number={s.number} {cards} />
			{/key}
		</Near>
	{:else}{@render waiting?.(place)}{/if}
</section>

<style>
	.section {
		grid-column: 1 / -1;
		min-width: 0;
		padding: 0.5rem 0.8rem 0.7rem;
	}
	/* Nobody scrolls a wall sideways, and half the width is little: a long word breaks instead. */
	.tight {
		overflow-wrap: anywhere;
	}
	/* But a state is read at a glance: it breaks between its words alone. */
	.tight :global(:is(.t-badge, .why)) {
		overflow-wrap: normal;
	}
	.half :global(.density-compact :is(th, td)) {
		padding-inline: 0.22rem;
	}
	.title {
		display: flex;
		flex-wrap: wrap;
		gap: 0 1rem;
		align-items: baseline;
		margin-bottom: 0.2rem;
	}
	.tools {
		margin-left: auto;
	}
	h2 {
		min-width: 0;
		margin: 0;
		font-size: 1.05rem;
		overflow-wrap: anywhere;
	}
	@media (min-width: 60rem) {
		.half {
			grid-column: auto;
		}
	}
	.lifted {
		opacity: 0.55;
		outline: 2px solid var(--focus-ring);
	}
	/* Where the dragged section would go. */
	.before {
		box-shadow: 0 -4px 0 var(--action);
	}
	.after {
		box-shadow: 0 4px 0 var(--action);
	}
</style>
