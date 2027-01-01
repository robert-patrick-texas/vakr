<!--
@component
The delay of up to eight devices from one collector, a line for each (Appendix E.79; ICMP-009,
MPOS-008, UI-010, WEB-T09).

The key beside the heading names the devices, each with a sample of its line and its delay at the page's
mark, or its newest one. The number before a name stands on its line too. Pointing at a name makes its line thick and the others faint. A line stops where its
device gave no answer or was not measured; the key says which, and `GroupStrips` shows it.

Example: `<GroupDelayGraph {group} rtt={view.rtt_unit} window={view.window} now={view.generated_at} name="East routers" />`
-->
<script lang="ts">
	import type uPlot from 'uplot';
	import type { Unit, WindowView } from '#lib/api/types.ts';
	import { formatInstant, knownZone } from '#lib/format/time.ts';
	import { measured, SIZE } from '#lib/plots/letters.ts';
	import { delayAt, groupOptions, newestDelay, ownSample, type GroupDelay } from './group-delay.ts';
	import { readPalette } from './palette.ts';
	import { timeSpan } from './plot-area.ts';
	import { plotRoom } from './plot-room.ts';
	import UPlotCanvas from './UPlotCanvas.svelte';

	interface Props {
		group: GroupDelay;
		rtt: Unit;
		window: WindowView;
		/** When the answer was made (UTC ISO 8601). */
		now: string;
		/** Names the group on the page's slider. */
		name: string;
		/** The top of a scale that several groups share; null for one of its own. */
		top?: number | null;
		height?: number;
	}

	const { group, rtt, window, now, name, top = null, height = 170 }: Props = $props();
	const room = plotRoom();
	const zone = $derived(knownZone(window.timezone) ? window.timezone : 'UTC');
	const words = $derived({ rtt, now, zone, live: window.preset !== null });
	const options = $derived(
		groupOptions({
			...{ ...words, group, height, top },
			palette: readPalette(),
			span: timeSpan(window),
			right: room()
		})
	);
	/**
	 * The room that the longest of some texts takes in the key, by the size of its letters: a wall display has
	 * larger ones.
	 *
	 * @param texts - The texts.
	 * @param bold - Written as the names are.
	 * @returns Such as `6.1em`.
	 */
	const roomFor = (texts: string[], bold: boolean) =>
		`${Math.max(0, ...texts.map((text) => measured(text, bold))) / SIZE}em`;
	const newest = $derived(group.lines.map((l) => newestDelay(l, words)));
	const data = $derived([group.xs, ...group.lines.map((l) => l.delay)] as uPlot.AlignedData);

	/**
	 * Say what each device gave at one time.
	 *
	 * @param at - Index on the time axis.
	 * @returns Such as `hou-rtr-01 1.22 ms, hou-rtr-02 no answer`.
	 */
	const readout = (at: number) =>
		group.lines
			.map((l, k) => `${l.whole} ${delayAt(l, ownSample({ data }, k + 1, at), rtt.display)}`)
			.join(', ');

	/**
	 * Word the time of one point.
	 *
	 * @param i - Index on the time axis.
	 * @returns Such as `2026-12-24 14:30:00`.
	 */
	function time(i: number): string {
		const x = group.xs[i];
		return x === undefined ? '—' : formatInstant(new Date(x * 1000), zone);
	}
</script>

<section
	class="graph"
	data-graph="group-delay"
	style:--name={roomFor(
		group.lines.map((l) => l.name),
		true
	)}
	style:--newest={roomFor(newest, false)}
>
	<h3>Delay, {rtt.display}</h3>
	<UPlotCanvas
		{options}
		{data}
		label="Delay of {group.lines.map((l) => l.whole).join(', ')}, a line for each"
		name="{name}, delay"
		heading="Delay, {rtt.display}"
		{readout}
		newest={group.lines.map((l, k) => `${l.whole} ${newest[k]}`).join(', ')}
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
	/* Each name keeps its place whatever stands after it, so the graph under the key never moves. A column has
	   the room of the longest name, of the number and the sample before it, and of the words after it: "no answer since 13:20", or
	   the longest newest words, which in a past window have two dates. */
	.graph :global(.u-legend tbody) {
		display: grid;
		grid-template-columns: repeat(
			auto-fill,
			minmax(min(100%, calc(var(--name) + max(14.9em, var(--newest) + 4.1em))), 1fr)
		);
		text-align: left;
	}
	.graph :global(.line-number) {
		width: 0.65em;
		margin-right: 0.25em;
	}
	.graph :global(.u-legend .u-series) {
		overflow: hidden;
		margin: 0;
		white-space: nowrap;
		text-overflow: ellipsis;
	}
</style>
