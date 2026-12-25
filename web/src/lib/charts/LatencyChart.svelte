<!--
@component
The delay of a device: a line for each collector, with the loss as bars (12.6, ICMP-009,
MPOS-008; Appendix E.58 #5, #6).

The median of each poll is a line that breaks where every probe was lost. Loss
is drawn as bars against the right-hand percent axis. With `drawing="range"`,
every probe's RTT is a dot (the "smoke"); for long windows the API sends no
probes, and the band between the lowest and highest per-poll median replaces
the smoke (E.28 #9). The parts differ by shape, not only colour (WEB-T09), and
the collectors by a solid and a dashed line. They are never joined.

Example: `<LatencyChart positions={measured} rtt={view.rtt_unit} window={view.window} now={view.generated_at} drawing="line" />`
-->
<script lang="ts">
	import type { PositionLatency, Unit, WindowView } from '#lib/api/types.ts';
	import { formatInstant, knownZone } from '#lib/format/time.ts';
	import UPlotCanvas from './UPlotCanvas.svelte';
	import { delayTimes, latencyData } from './latency.ts';
	import {
		delayColumns,
		latencyOptions,
		type DelayDrawing,
		type DelayPart
	} from './latency-options.ts';
	import { timeSpan } from './plot-area.ts';
	import { newestText, oldText } from './newest.ts';
	import { formatValue } from './series.ts';
	import { nearestSample } from './page-graph.ts';
	import { readPalette } from './uplot-options.ts';

	interface Props {
		/** The collectors with a reading in the window. */
		positions: PositionLatency[];
		rtt: Unit;
		window: WindowView;
		/** When the answer was made (UTC ISO 8601). */
		now: string;
		drawing: DelayDrawing;
		height?: number;
	}

	const { positions, rtt, window, now, drawing, height = 200 }: Props = $props();
	const PERCENT: Unit = { base: '%', display: '%', divisor: 1 };
	const zone = $derived(knownZone(window.timezone) ? window.timezone : 'UTC');
	const xs = $derived(delayTimes(positions));
	const parts = $derived(
		positions.map((p): DelayPart => ({
			position: p.position,
			data: latencyData(p, rtt, xs),
			median: p.median,
			loss: p.loss,
			envelope: p.smoke_mode === 'median_envelope'
		}))
	);
	const input = $derived({
		parts,
		drawing,
		rtt,
		zone,
		palette: readPalette(),
		height,
		now,
		span: timeSpan(window)
	});
	const names = $derived(positions.map((p) => p.position).join(' and '));

	/**
	 * Say one collector's median, loss and probes at a moment.
	 *
	 * @param part - The collector.
	 * @param at - Index on the time axis.
	 * @returns Such as `from east median 1.22 ms, loss 0 %, probes 1.1 ms, …`.
	 */
	function said(part: DelayPart, at: number): string {
		const { position, data, envelope } = part;
		const i = nearestSample({ data: [xs, data.loss] as never }, 1, at);
		const probes = (data.smoke[i] ?? []).map((v) => formatValue(v, rtt.display)).join(', ');
		if (data.loss[i] == null) return `from ${position} not measured`;
		const median = data.median[i] == null ? 'no reply' : formatValue(data.median[i], rtt.display);
		const seen = envelope ? '' : `, probes ${probes || 'none'}`;
		return `from ${position} median ${median}, loss ${formatValue(data.loss[i], '%')}${seen}`;
	}

	const readout = (at: number) => parts.map((part) => said(part, at)).join('; ');

	/** The newest measured delay and loss of each collector, with the time of an old one. */
	const newest = $derived(
		parts
			.map((part) => {
				const { position, median, loss, data } = part;
				if (!oldText(median, now, zone) && !oldText(loss, now, zone))
					return said(part, data.loss.findLastIndex((v) => v != null)); // prettier-ignore
				const delay = newestText(median, rtt, now, zone) ?? 'no reply';
				return `from ${position} median ${delay}, loss ${newestText(loss, PERCENT, now, zone) ?? '—'}`;
			})
			.join('; ')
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
	data={delayColumns(input, xs)}
	label="Delay from {names}: median, loss{drawing === 'range' ? ' and range' : ''}"
	name="Delay"
	heading="Delay, {rtt.display}"
	{readout}
	{newest}
	{time}
/>
