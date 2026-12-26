<!--
@component
The drawing "Smoke" of a device's delay, in the style of SmokePing: the median of each poll in the colour of its
loss, with the spread of the probes around it (12.6, ICMP-009, MPOS-008, UI-010; Appendix E.71).

Each collector has a graph of its own, one under the other on one scale, because two smokes in one graph hide
each other. They cover the same times, which stand once under the lowest, and the page's cursor marks one
moment in all of them. The heading of the first graph is its owner's, one line over this component. The key stands
beside that heading where both have the room, else under the graphs.

Example: `<SmokeGraphs positions={measured} rtt={view.rtt_unit} window={view.window} now={view.generated_at} height={200} />`
-->
<script lang="ts">
	import type { PositionLatency, Unit, WindowView } from '#lib/api/types.ts';
	import { formatInstant, knownZone } from '#lib/format/time.ts';
	import { delayPart, type DelayPart } from './latency.ts';
	import { newestPoll, pollWords } from './latency-words.ts';
	import { legendLines } from './legend-lines.ts';
	import { readPalette } from './palette.ts';
	import { stepOf } from './ping.ts';
	import { timeSpan } from './plot-area.ts';
	import { smokeOf } from './smoke.ts';
	import { NO_TIMES, smokeOptions } from './smoke-options.ts';
	import SmokeKey from './SmokeKey.svelte';
	import UPlotCanvas from './UPlotCanvas.svelte';

	interface Props {
		/** The collectors with a reading in the window. */
		positions: PositionLatency[];
		rtt: Unit;
		window: WindowView;
		/** When the answer was made (UTC ISO 8601). */
		now: string;
		/** Of all the graphs together, without the first line of the first key. */
		height: number;
	}

	const { positions, rtt, window, now, height }: Props = $props();
	/** The line with the values of a graph under the first. */
	const LINE = 24;
	/** What the times add to the lowest graph. */
	const TIMES = 28 - NO_TIMES;
	/** A drawing of fewer pixels says nothing. */
	const LEAST = 60;
	/** Width from which the key has room beside the heading and the values. */
	const WIDE = 1150;
	const zone = $derived(knownZone(window.timezone) ? window.timezone : 'UTC');
	const heading = $derived(`Delay, ${rtt.display}`);
	let width = $state(0);
	let key = $state(0);
	/** What the values take beyond one line each, once an old one has its time beside it. */
	let lines = $state(0);
	const beside = $derived(width >= WIDE);
	/** On a laptop the drawings give those lines up, so the last graph ends where it did (E.58 #1). */
	const extra = $derived(beside ? lines : 0);
	const several = $derived(positions.length > 1);
	const graphs = $derived(
		positions.map((p) => {
			const part = delayPart(p, rtt);
			return { id: p.collector_id, part, smoke: smokeOf(part.data, part.envelope, stepOf(p.loss)) };
		})
	);
	const highest = $derived(Math.max(...graphs.map((g) => g.smoke.highest)));
	const each = $derived(
		Math.max(
			LEAST,
			Math.floor((height - extra - TIMES - LINE * (graphs.length - 1)) / graphs.length)
		)
	);
	const shared = $derived({
		highest,
		rtt,
		zone,
		palette: readPalette(),
		span: timeSpan(window),
		now
	});

	/**
	 * Word the time of one point.
	 *
	 * @param part - The collector.
	 * @param i - Index on its time axis.
	 * @returns Such as `2026-12-24 14:30:00`.
	 */
	function time(part: DelayPart, i: number): string {
		const x = part.data.xs[i];
		return x === undefined ? '—' : formatInstant(new Date(x * 1000), zone);
	}
</script>

<div class={['smoke', { beside }]} bind:clientWidth={width} style:--title="{heading.length + 2}ch">
	<div {@attach legendLines((px) => (lines = px))}>
		{#each graphs as { id, part, smoke }, n (id)}
			{const last = $derived(n === graphs.length - 1)}
			{const tall = $derived(last ? each + TIMES : each)}
			<div class={['one', { under: n > 0 }]}>
				<UPlotCanvas
					options={smokeOptions({ ...shared, part, smoke, height: tall, timesBelow: !last })}
					data={[part.data.xs, part.data.median, part.data.loss] as never}
					label="Delay from {part.position}: median in the colour of its loss, and {part.envelope
						? 'the lowest to the highest median'
						: 'the spread of the probes'}"
					name="Delay from {part.position}"
					heading={n === 0 ? heading : ''}
					taken={n === 0 && beside ? key : 0}
					readout={(i) => pollWords(part, i, rtt)}
					newest={newestPoll(part, rtt, now, zone)}
					time={(i) => time(part, i)}
				/>
				{#if several}<b title={part.position} style:bottom="{tall - 28}px">{part.position}</b>{/if}
			</div>
		{/each}
	</div>
	<div class="key" bind:clientWidth={key}>
		<SmokeKey
			probes={graphs.some((g) => !g.part.envelope)}
			medians={graphs.some((g) => g.part.envelope)}
		/>
	</div>
</div>

<style>
	.smoke,
	.one {
		position: relative;
	}
	/* The first graph reaches up into the heading's line, and the key finds that line from here. */
	.smoke {
		display: flow-root;
	}
	/* Its values stand over it, where the first graph has the heading's line. */
	.under {
		padding-top: 1.5rem;
	}
	/* The name of a graph's collector, beside its plot: the loss of the other drawings has its axis there. */
	b {
		position: absolute;
		right: 0;
		width: 45px;
		overflow: hidden;
		font-size: 0.8rem;
		line-height: 18px;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	/* The series draw nothing themselves, and the loss has no place on the scale of the delay. */
	.smoke :global(.u-bare .u-marker),
	.smoke :global(.u-dotless .u-marker),
	.smoke :global(.u-dotless.u-cursor-pt) {
		display: none;
	}
	/* As wide as its words: the values of the first graph leave that room free. */
	.key {
		width: max-content;
		max-width: 100%;
		padding-left: 60px;
	}
	@media screen {
		.beside .key {
			position: absolute;
			top: -1.5rem;
			left: var(--title);
			max-width: none;
			padding: 0;
		}
	}
	/* The key stands under the graphs there, so the values have its room; and a drawing is as high as its width lets it be. */
	@media print {
		.smoke :global(.headed .u-legend) {
			padding-left: var(--title);
		}
		b {
			bottom: 45% !important;
		}
	}
	@media (max-width: 40rem) {
		.under {
			padding-top: 0;
		}
		.key {
			padding-left: 0;
		}
	}
</style>
