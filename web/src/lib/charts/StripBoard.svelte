<!--
@component
Ping strips under each other on the time axis of a graph, with their key: a strip for each collector of a
device, or for each device of a group (ICMP-009, MPOS-008, WEB-T09; Appendix E.58 #4, E.79).

A state has a shape as well as a colour: lost probes are half as high, "no answer" is crossed,
"maintenance" has a dashed edge, and "not measured" is hatched. The key names the states that occur.
What stands inside is the line of words above the strips.

Example: `<StripBoard {strips} {span} lossAxis>Every poll answered.</StripBoard>`
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { PING_WORDS, STEP_WORDS, type PingState, type Strip, type Stretch } from './ping.ts';
	import PingRect from './PingRect.svelte';
	import { placeOf } from './plot-area.ts';
	import StatePatterns from './StatePatterns.svelte';
	import TimeTrack from './TimeTrack.svelte';

	interface Props {
		/** Those with a reading in the window: the words speak for the others. */
		strips: Strip[];
		/** Start and end of the window, in Unix seconds. */
		span: [number, number];
		/** A graph beside it has the loss axis at its right. */
		lossAxis?: boolean;
		children: Snippet;
	}

	const { strips, span, lossAxis = false, children }: Props = $props();
	const id = $props.id();
	const words = $derived(strips.some((s) => s.steps) ? STEP_WORDS : PING_WORDS);
	const states = $derived(
		(Object.entries(words) as [PingState, string][]).filter(
			([state]) =>
				state === 'answered' || strips.some((s) => s.stretches.some((x) => x.state === state))
		)
	);

	/**
	 * The width of a stretch on the time axis.
	 *
	 * @param s - The stretch.
	 * @returns Such as `0.139%`.
	 */
	function width(s: Stretch): string {
		const share = ((s.end - s.start) / (span[1] - span[0])) * 100;
		// About one pixel at least: a single lost poll in a long window must be seen.
		return `${Math.max(share, 0.1).toFixed(3)}%`;
	}
</script>

<section class="ping" aria-label="Ping" data-testid="ping">
	<StatePatterns {id} />
	<div class="head">
		<h3>Ping</h3>
		<p data-testid="ping-words">{@render children()}</p>
		<ul class="key" aria-hidden="true">
			{#each states as [state, name] (state)}
				<li>
					<svg width="14" height="14">
						<PingRect {state} x="0" width="14" patterns={id} />
					</svg>{name}
				</li>
			{/each}
		</ul>
	</div>
	{#each strips as s (s.key)}
		<TimeTrack track="ping" name={s.name} whole={s.whole} {span} {lossAxis} words={s.says}>
			{#each s.stretches as part (part.start)}
				<PingRect
					state={part.state}
					x={placeOf(part.start, span) ?? '0'}
					width={width(part)}
					patterns={id}
				/>
			{/each}
		</TimeTrack>
	{/each}
</section>

<style>
	.head {
		display: flex;
		flex-wrap: wrap;
		gap: 0 0.8rem;
		align-items: baseline;
		margin-bottom: 2px;
		font-size: 0.87rem;
	}
	.head h3 {
		margin: 0;
	}
	.head p {
		flex: 1;
		margin: 0;
	}
	.head p > :global(span) {
		margin-right: 0.8rem;
	}
	.key {
		display: flex;
		flex-wrap: wrap;
		gap: 0 0.7rem;
		margin: 0;
		padding: 0;
		list-style: none;
		color: var(--ink-secondary);
		font-size: 0.8rem;
	}
	.key svg {
		margin-right: 0.25rem;
		vertical-align: -2px;
	}
</style>
