<!--
@component
The slider of one chart, which moves its cursor point by point (12.6, 12.8, WEB-T08).

A native range control: its value text says the time and every value at that point, so
keyboard and screen-reader users get what the pointer shows. A card's slider has the whole
width, with its words under it. On a page with one cursor for all graphs, `TimeBar` has the
one slider instead (E.58 #13).

Example: `<PointSlider bind:index {count} words="12:00: In 5 Mbit/s" oninput={move} />`
-->
<script lang="ts">
	interface Props {
		index: number;
		/** How many points there are. */
		count: number;
		/** What the slider says. */
		words: string;
		/** The cursor's moment in words, shown in place of the hint. */
		moment?: string | null;
		compact?: boolean;
		oninput: () => void;
		onblur: () => void;
	}

	let {
		index = $bindable(),
		count,
		words,
		moment = null,
		compact = false,
		oninput,
		onblur
	}: Props = $props();
	const HINT = 'Read values point by point';
</script>

<label class={['cursor muted', { compact }]}>
	<span data-testid="moment">{moment ?? HINT}</span>
	<input
		type="range"
		aria-label={HINT}
		min="0"
		max={count - 1}
		step="1"
		bind:value={index}
		{oninput}
		{onblur}
		aria-valuetext={words}
	/>
</label>

<style>
	.cursor {
		display: flex;
		gap: 0.5rem;
		align-items: center;
		font-size: 0.85rem;
	}
	.cursor input {
		flex: 1;
		max-width: 30rem;
	}
	/* The slider over its words: the words change with the cursor, and the slider never moves. */
	.compact {
		flex-direction: column-reverse;
		align-items: stretch;
		gap: 0;
		font-size: 0.75rem;
	}
	.compact input {
		max-width: none;
		margin-inline: 0;
	}
</style>
