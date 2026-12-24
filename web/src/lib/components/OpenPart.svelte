<!--
@component
A part of a page that opens: a heading, a few words on what is inside, and the content
(Appendix E.58 #3).

The words let a person see that there is nothing to open for. The heading stays a heading, so a
screen-reader user finds the part in the list of headings, closed or open. Paper cannot be opened,
so every part opens for print, and closes again after it.

Example: `<OpenPart title="Hardware" note="1 difference">…</OpenPart>`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { partsOpen } from '#lib/state/open-parts.ts';

	interface Props {
		title: string;
		/** What is inside, such as `26 facts`. */
		note?: string | null;
		/** Finds the part in a test. */
		testid?: string | undefined;
		children: Snippet;
	}

	const { title, note = null, testid, children }: Props = $props();
	const open = partsOpen();
	let part: HTMLDetailsElement;
	let forPrint = false;

	/**
	 * Open a closed part for print, or close it again.
	 *
	 * @param printing - Whether the browser is about to print.
	 */
	function print(printing: boolean): void {
		if (printing) forPrint = !part.open;
		if (forPrint) part.open = printing;
		if (!printing) forPrint = false;
	}
</script>

<svelte:window onbeforeprint={() => print(true)} onafterprint={() => print(false)} />

<details class="part" data-part={title} data-testid={testid} {open} bind:this={part}>
	<summary>
		<h2>{title}</h2>
		{#if note}<span class="muted">{note}</span>{/if}
	</summary>
	<div class="inside">{@render children()}</div>
</details>

<style>
	.part {
		border-bottom: 1px solid var(--border);
	}
	summary {
		padding: 0.4rem 0.2rem;
		cursor: pointer;
	}
	summary h2 {
		display: inline;
		margin: 0;
		font-size: 1rem;
	}
	summary span {
		margin-left: 0.8rem;
		font-size: 0.87rem;
	}
	.inside {
		padding: 0.2rem 0.2rem 0.9rem 1.2rem;
		min-width: 0;
	}
</style>
