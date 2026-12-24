<!--
@component
The ping of a device over the window: one strip for each collector, on the time axis of the delay
graph under them (ICMP-009, MPOS-008, WEB-T09; Appendix E.58 #4).

A state has a shape as well as a colour: "some loss" is half as high, "no answer" is crossed,
"maintenance" has a dashed edge, and "not measured" is hatched. The line above the strips names
the newest stretch that was not answered, for each collector. Collectors are never joined.

Example: `<PingStrips view={answer} {zone} />`
-->
<script lang="ts">
	import type { LatencyView } from '#lib/api/types.ts';
	import { hasReading } from './latency.ts';
	import { PING_WORDS, pingStretches, pingWords, type PingState, type Stretch } from './ping.ts';
	import { placeOf, timeSpan } from './plot-area.ts';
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
		view.positions.map((p) => ({
			key: p.collector_id,
			name: p.position,
			measured: hasReading(p),
			stretches: pingStretches(p.loss, view.window)
		}))
	);
	const STATES = Object.entries(PING_WORDS) as [PingState, string][];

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
		<rect class={state} {x} width={wide} y="1" height="12" />
		{#if state === 'none' || state === 'unmeasured'}
			<rect fill="url(#{id}-{state})" {x} width={wide} y="1" height="12" />
		{/if}
	{/if}
{/snippet}

<section class="ping" aria-label="Ping" data-testid="ping">
	<!-- Percent and pixels in one drawing: a pattern in user space keeps its shape. -->
	<svg class="patterns" aria-hidden="true" width="0" height="0">
		<defs>
			<pattern id="{id}-none" width="6" height="6" patternUnits="userSpaceOnUse">
				<path class="cross" d="M0 0L6 6M6 0L0 6" />
			</pattern>
			<pattern id="{id}-unmeasured" width="6" height="6" patternUnits="userSpaceOnUse">
				<path class="hatch" d="M-1 1L1 -1M0 6L6 0M5 7L7 5" />
			</pattern>
		</defs>
	</svg>
	<div class="head">
		<h3>Ping</h3>
		<p data-testid="ping-words">
			{#each strips as s (s.key)}
				<span>
					{#if strips.length > 1}<b>{s.name}:</b>{/if}
					{pingWords(s.stretches, zone, span[1], 1, live)}
				</span>
			{/each}
		</p>
		<ul class="key" aria-hidden="true">
			{#each STATES as [state, words] (state)}
				<li><svg width="14" height="14">{@render bar(state, '0', '14')}</svg>{words}</li>
			{/each}
		</ul>
	</div>
	<!-- The words above speak for a collector with no reading: its strip would be empty. -->
	{#each strips.filter((s) => s.measured) as s (s.key)}
		<TimeTrack
			track="ping"
			name={s.name}
			{span}
			lossAxis
			words="Ping from {s.name}. {pingWords(s.stretches, zone, span[1], 5, live)}"
		>
			{#each s.stretches as part (part.start)}
				{@render bar(part.state, placeOf(part.start, span) ?? '0', width(part))}
			{/each}
		</TimeTrack>
	{/each}
</section>

<style>
	.patterns {
		position: absolute;
	}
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
	.none {
		fill: var(--edge-error);
	}
	.maintenance {
		fill: var(--surface);
		stroke: var(--edge-neutral);
		stroke-dasharray: 2 2;
	}
	.unmeasured {
		fill: var(--surface);
	}
	.cross {
		stroke: var(--surface);
		stroke-width: 1.4;
	}
	.hatch {
		stroke: var(--ink-muted);
		stroke-width: 1.2;
	}
</style>
