<!--
@component
A device's pings in a list, over the last 24 hours or a page's window: one bar for each collector, never
joined (MPOS-008, UI-010, WEB-T09; Appendix E.62 #3, E.63 #31).

The states, their shapes and their words are those of the strips on a device's page. What a bar shows
is said in its text alternative and in its title. With `fill` the bars take the room of their cell, and with `names` they say whose they are.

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
		/** The time that the bars cover, in words. */
		time?: string;
		/** Take the room of the cell. */
		fill?: boolean;
		/** Write the collector before its bar, where there are several. */
		names?: boolean;
		/** The time ends now: a state that lasts is "since", and not "from … to". */
		live?: boolean;
		/** Since when the device is down (UTC), where the row says so: one outage has one start time. */
		down?: string | null | undefined;
	}

	const {
		view,
		patterns,
		time = '24 hours',
		fill = false,
		names = false,
		live = true,
		down = null
	}: Props = $props();
	const span = $derived(timeSpan(view.window));
	const zone = $derived(knownZone(view.window.timezone) ? view.window.timezone : 'UTC');
	const bars = $derived(
		view.positions.filter(hasReading).map((p) => {
			const stretches = pingStretches(p.loss, view.window);
			const since = down ? Date.parse(down) / 1000 : null;
			const input = { loss: p.loss, stretches, zone, end: span[1], live, down: since };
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
	{const named = $derived(names && bars.length > 1)}
	<div class={{ named }}>
		{#if named}<span class="muted" aria-hidden="true">{bar.name}</span>{/if}
		<svg
			class={{ fill }}
			{height}
			role="img"
			aria-label="Ping from {bar.name}, {time}. {bar.words}"
		>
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
	</div>
{:else}
	<span class="muted">Not measured in {time}</span>
{/each}

<style>
	svg {
		display: block;
		width: 12rem;
		max-width: 100%;
		overflow: hidden;
	}
	.fill {
		width: 100%;
	}
	.named {
		display: grid;
		grid-template-columns: 4rem minmax(0, 1fr);
		align-items: center;
		font-size: 0.85em;
		line-height: 1.2;
	}
	.named span {
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
</style>
