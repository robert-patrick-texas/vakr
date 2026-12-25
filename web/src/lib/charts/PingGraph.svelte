<!--
@component
The ping of a device from one collector in one graph: delay with its spread, jitter, and loss on a
foot of its own (Appendix E.63 #21; ICMP-009, MPOS-008, WEB-T09).

The three differ by colour and by shape. The legend beside the heading gives the values at the
page's mark, or the newest ones. A poll that is missing is a gap, never 0.

Example: `<PingGraph position={p} rtt={view.rtt_unit} window={view.window} now={view.generated_at} name="Ping from east" />`
-->
<script lang="ts">
	import type { PositionLatency, Unit, WindowView } from '#lib/api/types.ts';
	import { formatInstant, knownZone } from '#lib/format/time.ts';
	import { delayWords, newestWords, pingColumns, pingData, pingOptions } from './ping-graph.ts';
	import { timeSpan } from './plot-area.ts';
	import { plotRoom } from './plot-room.ts';
	import { formatValue } from './series.ts';
	import { readPalette } from './uplot-options.ts';
	import UPlotCanvas from './UPlotCanvas.svelte';

	interface Props {
		position: PositionLatency;
		rtt: Unit;
		window: WindowView;
		/** When the answer was made (UTC ISO 8601). */
		now: string;
		/** Names the graph on the page's slider, and in its heading. */
		name: string;
		/** What the slider says, where the heading alone would not name the subject. */
		subject?: string;
		height?: number;
	}

	const { position, rtt, window, now, name, subject = '', height = 170 }: Props = $props();
	const room = plotRoom();
	const zone = $derived(knownZone(window.timezone) ? window.timezone : 'UTC');
	const data = $derived(pingData(position, rtt));
	const full = $derived([subject, name].filter(Boolean).join(', '));
	const options = $derived(
		pingOptions({
			position,
			data,
			rtt,
			zone,
			palette: readPalette(),
			height,
			now,
			span: timeSpan(window),
			right: room()
		})
	);

	/**
	 * Say the values of one poll.
	 *
	 * @param i - Index on the time axis.
	 * @returns Such as `delay 1.22 ms, 1.10 to 1.90, jitter 0.200 ms, loss 0 %`.
	 */
	function readout(i: number): string {
		if (data.loss[i] == null) return 'not measured';
		const said = [`delay ${delayWords(data, i, rtt.display)}`];
		if (data.jitter[i] != null) said.push(`jitter ${formatValue(data.jitter[i], rtt.display)}`);
		return [...said, `loss ${formatValue(data.loss[i], '%')}`].join(', ');
	}

	/**
	 * Word the time of one poll.
	 *
	 * @param i - Index on the time axis.
	 * @returns Such as `2026-12-24 14:30:00`.
	 */
	function time(i: number): string {
		const x = data.xs[i];
		return x === undefined ? '—' : formatInstant(new Date(x * 1000), zone);
	}
</script>

<section class="graph" data-graph="ping">
	<h3>{name}, {rtt.display}</h3>
	<UPlotCanvas
		{options}
		data={pingColumns(data)}
		label="{full}: delay with its spread, jitter and loss"
		name={full}
		heading="{name}, {rtt.display}"
		{readout}
		newest={newestWords({ position, rtt, now, zone })}
		{time}
	/>
</section>

<style>
	.graph {
		min-width: 0;
	}
	h3 {
		width: max-content;
		height: 1.5rem;
		margin: 0;
		font-size: 0.95rem;
		line-height: 1.5rem;
	}
</style>
