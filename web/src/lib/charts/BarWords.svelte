<!--
@component
What the bar of a page's graphs says beside the range buttons: a custom range in words, the moment that the
graphs mark, and the range that a person is picking on one of them (12.6, UI-010, UI-011; Appendix E.58
#13, E.77).

While the box is open, it says the two times and the length, and Escape or **Cancel** closes the box. A box
that is too short changes nothing: the reason stands here for some seconds. Both lie over the other words,
which keep their room. So the bar keeps its height, and no graph moves away from the pointer.

Example: `<BarWords {range} {zone} shown="Newest values" onPick={take} toSlider={focus} />`
-->
<script lang="ts">
	import { onDestroy, untrack } from 'svelte';
	import { page } from '$app/state';
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { formatInstant, rangeWords } from '#lib/format/time.ts';
	import { pageCursor } from '#lib/state/page-cursor.svelte.ts';
	import { sameRange, type GraphRange } from '#lib/state/range.ts';

	interface Props {
		range: GraphRange;
		/** A zone that the browser knows. */
		zone: string;
		/** The moment that the graphs mark, in words. */
		shown: string;
		/** Hears a range that was picked on a graph. */
		onPick: (range: GraphRange) => void;
		/** Puts the keyboard on the bar's slider, for a button that goes away (UI-011). */
		toSlider: () => void;
	}

	const { range, zone, shown, onPick, toSlider }: Props = $props();
	/** How long the reason stands, before the words under it come back (E.77 #5). */
	const REASON_MS = 6000;
	const cursor = pageCursor();
	const pick = cursor?.pick;
	const box = $derived(pick?.box ?? null);
	const problem = $derived(pick?.problem ?? null);
	const custom = $derived(spoken(range));
	const boxed = $derived.by(() => {
		if (!box) return '';
		const [start, end] = [box[0] * 1000, box[1] * 1000];
		if (start < end) return rangeWords(start, end, zone);
		return `${formatInstant(new Date(start), zone).slice(0, 16)} to the next click`;
	});
	let ends = $state<HTMLButtonElement>();

	/**
	 * Say a custom range in words.
	 *
	 * @param of - The range.
	 * @returns Such as `2026-12-31 19:30 to 22:30, 3 h`; null for a preset, which its button says.
	 */
	function spoken(of: GraphRange): string | null {
		if (of.preset !== null) return null;
		return rangeWords(Date.parse(of.start), Date.parse(of.end), zone);
	}

	/** Close the box. **Cancel** goes with it, so the keyboard goes from there to the slider. */
	function close(): void {
		const here = ends !== undefined && ends === document.activeElement;
		pick?.cancel();
		if (here) toSlider();
	}

	const unserve = pick?.serve((next) => {
		// The whole window again: Back would then lead to the same graphs.
		if (sameRange(next, range)) return;
		onPick(next);
		announce(`Range ${spoken(next)}`);
	});
	onDestroy(() => unserve?.());

	// Another range by another way, such as Back, another page or another device: the box was of the graphs
	// before it. A custom page keeps its bar for a device that it has read already.
	const about = $derived(
		JSON.stringify([page.url.pathname, page.url.searchParams.get('device'), range])
	);
	$effect(() => {
		void about;
		untrack(() => pick?.cancel());
	});

	$effect(() => {
		if (problem === null) return undefined;
		const timer = setTimeout(() => pick?.cancel(), REASON_MS);
		return () => clearTimeout(timer);
	});
</script>

<svelte:window onkeydown={(e) => e.key === 'Escape' && close()} />

<span class={['words', { under: box !== null || problem !== null }]}>
	{#if custom}<span class="mark" data-testid="custom-range">{custom}</span>{/if}
	<span class="mark muted" data-testid="moment">{shown}</span>
	{#if cursor && cursor.pinned !== null}
		<!-- The button goes with the moment, so the keyboard goes to the slider (UI-011). -->
		<button
			type="button"
			onclick={() => {
				cursor.pin(null);
				toSlider();
			}}
		>
			Now
		</button>
	{/if}
	{#if box}
		<span class="over">
			<span data-testid="picked">{boxed}</span>
			<button type="button" bind:this={ends} onclick={close}>Cancel</button>
		</span>
	{:else if problem !== null}
		<span class="over" role="alert">{problem}</span>
	{/if}
</span>

<style>
	.words {
		position: relative;
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem 0.8rem;
		align-items: center;
	}
	.mark,
	.over {
		font-size: 0.87rem;
		font-variant-numeric: tabular-nums;
	}
	.mark {
		min-width: 9rem;
	}
	button {
		padding: 0.2rem 0.6rem;
	}
	/* What is under the words of a box keeps its room. */
	.under > * {
		visibility: hidden;
	}
	.under > .over {
		position: absolute;
		inset: 0 auto 0 0;
		display: flex;
		gap: 0.8rem;
		align-items: center;
		visibility: visible;
		white-space: nowrap;
	}
</style>
