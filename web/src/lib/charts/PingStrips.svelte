<!--
@component
The ping of a device over the window: one strip for each collector, on the time axis of the delay
graph under them (ICMP-009, MPOS-008, WEB-T09; Appendix E.58 #4).

The line above the strips names the newest stretch that was not answered, for each collector; in a
long window it counts the steps instead (`stripWords`). Collectors are never joined. `StripBoard` draws
the strips and their key.

Example: `<PingStrips view={answer} {zone} />`
-->
<script lang="ts">
	import type { LatencyView } from '#lib/api/types.ts';
	import { hasReading } from './latency.ts';
	import { pingStretches, stepText, stripWords, type Strip } from './ping.ts';
	import { timeSpan } from './plot-area.ts';
	import StripBoard from './StripBoard.svelte';

	interface Props {
		view: LatencyView;
		zone: string;
		/** Since when the device is down (UTC), where the page says so: one outage has one start time. */
		down?: string | null | undefined;
	}

	const { view, zone, down = null }: Props = $props();
	const span = $derived(timeSpan(view.window));
	const live = $derived(view.window.preset !== null);
	const strips = $derived(
		view.positions.map((p): Strip & { measured: boolean; line: string } => {
			const stretches = pingStretches(p.loss, view.window);
			const since = down ? Date.parse(down) / 1000 : null;
			const input = { loss: p.loss, stretches, zone, end: span[1], live, down: since };
			return {
				key: p.collector_id,
				name: p.position,
				stretches,
				steps: stepText(p.loss) !== null,
				says: `Ping from ${p.position}. ${stripWords(input, 'whole')}`,
				measured: hasReading(p),
				// Two collectors share the line with the key, so it has the worst state of each.
				line: stripWords(input, view.positions.filter(hasReading).length > 1 ? 'first' : 'line')
			};
		})
	);
</script>

<!-- The words speak for a collector with no reading: its strip would be empty. -->
<StripBoard strips={strips.filter((s) => s.measured)} {span} lossAxis>
	{#each strips as s (s.key)}
		<span>
			{#if strips.length > 1}<b>{s.name}:</b>{/if}
			{s.line}
		</span>
	{/each}
</StripBoard>
