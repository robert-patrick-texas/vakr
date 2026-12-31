<!--
@component
The next and the last part of a section that shows only some of its items (Appendix E.61 #13).

It says which ones are shown. On a wall display, and on a page that is not saved, it only says how
many there are.

Example: `<SectionPager {choice} shown={24} total={86} first={24} noun="sites" />`
-->
<script lang="ts">
	import { announce } from '#lib/a11y/announce.svelte.ts';
	import { describeFailure } from '#lib/api/errors.ts';
	import { inKiosk } from '#lib/state/kiosk-context.ts';
	import type { SectionChoice } from './section-choice.svelte.ts';

	interface Props {
		choice: SectionChoice;
		/** Items of the part that is shown. */
		shown: number;
		total: number;
		/** Items of a whole part. */
		first: number;
		/** What the items are, such as `sites`. */
		noun: string;
	}

	const { choice, shown, total, first, noun }: Props = $props();
	const kiosk = inKiosk();
	const from = $derived(choice.view.offset);
	const more = $derived(total - from - shown);

	/**
	 * Go to another part, and say so.
	 *
	 * @param offset - Items to pass over.
	 */
	function go(offset: number): void {
		choice.offset = Math.max(0, offset);
		announce(`From ${choice.offset + 1} of ${total} ${noun}`);
	}
</script>

{#if total > shown}
	<div class="pager" data-testid="section-pager">
		<span class="muted">
			{shown > 0 ? `${from + 1} to ${from + shown}` : 'None'} of {total}
			{noun}
		</span>
		{#if choice.pages && !kiosk}
			<button type="button" disabled={choice.offset === 0} onclick={() => go(from - first)}>
				Previous
			</button>
			<button type="button" disabled={more <= 0} onclick={() => go(from + shown)}>Next</button>
		{/if}
		{#if choice.error}
			<span role="status">Not read: {describeFailure(choice.error).detail}</span>
		{/if}
	</div>
{/if}

<style>
	.pager {
		display: flex;
		flex-wrap: wrap;
		gap: 0.3rem 0.6rem;
		align-items: center;
		margin-top: 0.4rem;
		font-size: 0.87rem;
	}
	button {
		padding: 0.15rem 0.6rem;
	}
</style>
