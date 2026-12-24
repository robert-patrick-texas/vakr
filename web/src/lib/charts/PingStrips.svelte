<!--
@component
The ping of a device over the window: one strip for each collector, on the time axis of the delay
graph under them (ICMP-009, MPOS-008, WEB-T09; Appendix E.58 #4).

A state has a shape as well as a colour: lost probes are half as high, "no answer" is crossed,
"maintenance" has a dashed edge, and "not measured" is hatched. The key names the states that occur.
The line above the strips names the newest stretch that was not answered, for each collector; in a
long window it counts the steps instead (`stripWords`). Collectors are never joined.

Example: `<PingStrips view={answer} {zone} />`
-->
<script lang="ts">
	import type { LatencyView } from '#lib/api/types.ts';
	import { hasReading } from './latency.ts';
	import {
		PING_WORDS,
		STEP_WORDS,
		pingStretches,
		stepText,
		stripWords,
		type PingState,
		type Stretch
	} from './ping.ts';
	import { placeOf, timeSpan } from './plot-area.ts';
	import StatePatterns from './StatePatterns.svelte';
	import TimeTrack from './TimeTrack.svelte';

	interface Props {
		view: LatencyView;
		zone: string;
	}

	const { view, zone }: Props = $props();
	const id = $props.id();
	const span = $derived(timeSpan(view.window));
	const live = $derived(view.window.preset !== null);
	const strips = $derived(
		view.positions.map((p) => {
			const stretches = pingStretches(p.loss, view.window);
			const input = { loss: p.loss, stretches, zone, end: span[1], live };
			return {
				key: p.collector_id,
				name: p.position,
				measured: hasReading(p),
				stretches,
				// Two collectors share the line with the key, so it has the worst state of each.
				line: stripWords(input, view.positions.filter(hasReading).length > 1 ? 'first' : 'line'),
				whole: stripWords(input, 'whole')
			};
		})
	);
	const measured = $derived(strips.filter((s) => s.measured));
	const words = $derived(view.positions.some((p) => stepText(p.loss)) ? STEP_WORDS : PING_WORDS);
	const states = $derived(
		(Object.entries(words) as [PingState, string][]).filter(
			([state]) =>
				state === 'answered' || measured.some((s) => s.stretches.some((x) => x.state === state))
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

{#snippet bar(state: PingState, x: string, wide: string)}
	{#if state === 'some'}
		<rect class="base" {x} width={wide} y="1" height="12" />
		<rect class="some" {x} width={wide} y="6" height="7" />
	{:else}
		<rect
			class={state}
			fill={state === 'none' || state === 'unmeasured' ? `url(#${id}-${state})` : undefined}
			{x}
			width={wide}
			y="1"
			height="12"
		/>
	{/if}
{/snippet}

<section class="ping" aria-label="Ping" data-testid="ping">
	<StatePatterns {id} />
	<div class="head">
		<h3>Ping</h3>
		<p data-testid="ping-words">
			{#each strips as s (s.key)}
				<span>
					{#if strips.length > 1}<b>{s.name}:</b>{/if}
					{s.line}
				</span>
			{/each}
		</p>
		<ul class="key" aria-hidden="true">
			{#each states as [state, name] (state)}
				<li><svg width="14" height="14">{@render bar(state, '0', '14')}</svg>{name}</li>
			{/each}
		</ul>
	</div>
	<!-- The words above speak for a collector with no reading: its strip would be empty. -->
	{#each measured as s (s.key)}
		<TimeTrack track="ping" name={s.name} {span} lossAxis words="Ping from {s.name}. {s.whole}">
			{#each s.stretches as part (part.start)}
				{@render bar(part.state, placeOf(part.start, span) ?? '0', width(part))}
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
	.head p span {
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
	.answered,
	.base {
		fill: color-mix(in srgb, var(--edge-good) 30%, var(--surface));
	}
	.some {
		fill: var(--edge-attention);
	}
	.maintenance {
		fill: var(--surface);
		stroke: var(--edge-neutral);
		stroke-dasharray: 2 2;
	}
</style>
