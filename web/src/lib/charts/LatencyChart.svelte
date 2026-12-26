<!--
@component
The drawing "Line" of a device's delay: a line for each collector, with the loss as bars (12.6,
ICMP-009, MPOS-008; Appendix E.58 #5, #6).

The median of each poll is a line that breaks where every probe was lost. Loss
is drawn as bars against the right-hand percent axis. The parts differ by shape,
not only colour (WEB-T09), and the collectors by a solid and a dashed line. They
are never joined. `SmokeGraphs` is the drawing with the spread of the probes.

Example: `<LatencyChart positions={measured} rtt={view.rtt_unit} window={view.window} now={view.generated_at} />`
-->
<script lang="ts">
	import type { PositionLatency, Unit, WindowView } from '#lib/api/types.ts';
	import { formatInstant, knownZone } from '#lib/format/time.ts';
	import UPlotCanvas from './UPlotCanvas.svelte';
	import { delayPart, delayTimes } from './latency.ts';
	import { delayColumns, latencyOptions } from './latency-options.ts';
	import { newestPoll, pollWords } from './latency-words.ts';
	import { timeSpan } from './plot-area.ts';
	import { nearestSample } from './page-graph.ts';
	import { readPalette } from './palette.ts';

	interface Props {
		/** The collectors with a reading in the window. */
		positions: PositionLatency[];
		rtt: Unit;
		window: WindowView;
		/** When the answer was made (UTC ISO 8601). */
		now: string;
		height?: number;
	}

	const { positions, rtt, window, now, height = 200 }: Props = $props();
	const zone = $derived(knownZone(window.timezone) ? window.timezone : 'UTC');
	const xs = $derived(delayTimes(positions));
	const parts = $derived(positions.map((p) => delayPart(p, rtt, xs)));
	const input = $derived({
		parts,
		rtt,
		zone,
		palette: readPalette(),
		height,
		now,
		span: timeSpan(window)
	});
	const names = $derived(positions.map((p) => p.position).join(' and '));

	/**
	 * Say what every collector measured at a moment.
	 *
	 * @param at - Index on the time axis.
	 * @returns Such as `from east median 1.22 ms, loss 0 %, probes 1.1 ms, …`.
	 */
	const readout = (at: number) =>
		parts
			.map((part) => {
				const i = nearestSample({ data: [xs, part.data.loss] as never }, 1, at);
				return `from ${part.position} ${pollWords(part, i, rtt)}`;
			})
			.join('; ');

	/** The newest measured delay and loss of each collector, with the time of an old one. */
	const newest = $derived(
		parts.map((part) => `from ${part.position} ${newestPoll(part, rtt, now, zone)}`).join('; ')
	);

	/**
	 * Word the time of one point.
	 *
	 * @param i - Index on the time axis.
	 * @returns Such as `2026-12-24 14:30:00`.
	 */
	function time(i: number): string {
		const x = xs[i];
		return x === undefined ? '—' : formatInstant(new Date(x * 1000), zone);
	}
</script>

<UPlotCanvas
	options={latencyOptions(input)}
	data={delayColumns(parts, xs)}
	label="Delay from {names}: median and loss"
	name="Delay"
	heading="Delay, {rtt.display}"
	{readout}
	{newest}
	{time}
/>
