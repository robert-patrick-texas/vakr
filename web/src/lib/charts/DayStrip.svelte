<!--
@component
The last 24 hours of a device's pings in a list: one bar for each collector, never joined (MPOS-008,
UI-010, WEB-T09; Appendix E.62 #3).

The states, their shapes and their words are those of the strips on a device's page. What a bar shows
is said in its text alternative and in its title.

Example: `<DayStrip view={answer.devices[0]} patterns={id} />`
-->
<script lang="ts">
	import type { LatencyView } from '#lib/api/types.ts';
	import { knownZone } from '#lib/format/time.ts';
	import { hasReading } from './latency.ts';
	import { pingStretches, stripWords } from './ping.ts';
	import PingRect from './PingRect.svelte';
	import { placeOf, timeSpan } from './plot-area.ts';

	interface Props {
		view: LatencyView;
		/** The ID of the list's `StatePatterns`. */
		patterns: string;
	}

	const { view, patterns }: Props = $props();
	const span = $derived(timeSpan(view.window));
	const zone = $derived(knownZone(view.window.timezone) ? view.window.timezone : 'UTC');
	const bars = $derived(
		view.positions.filter(hasReading).map((p) => {
			const stretches = pingStretches(p.loss, view.window);
			const input = { loss: p.loss, stretches, zone, end: span[1], live: true };
			return {
				key: p.collector_id,
				name: p.position,
				stretches,
				words: stripWords(input, 'whole')
			};
		})
	);
	const share = (from: number, to: number) =>
		`${Math.max(((to - from) / (span[1] - span[0])) * 100, 0.5).toFixed(2)}%`;
	const height = $derived(bars.length > 1 ? 10 : 14);
</script>

{#each bars as bar (bar.key)}
	<svg class="day" {height} role="img" aria-label="Ping from {bar.name}, 24 hours. {bar.words}">
		<title>{bar.name}: {bar.words}</title>
		{#each bar.stretches as part (part.start)}
			<PingRect
				state={part.state}
				x={placeOf(part.start, span) ?? '0'}
				width={share(part.start, part.end)}
				{patterns}
				{height}
			/>
		{/each}
	</svg>
{:else}
	<span class="muted">Not measured in 24 h</span>
{/each}

<style>
	.day {
		display: block;
		width: 12rem;
		max-width: 100%;
	}
</style>
