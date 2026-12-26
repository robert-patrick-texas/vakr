<!--
@component
The delay as steps of colour, one row for each collector, with more colour where it is slower (12.6;
Appendix E.58 #6).

The key names both ends of the scale in ms. A cell with no reading is hatched, and one whose polls
nobody answered is crossed, as on the ping strip above it. The value under
the page's cursor stands beside the key, in words, so the colour is never the only sign. With no
moment marked it is the newest measured one, with its time when it is an old one (E.58 #19).

Example: `<DelayShades positions={measured} rtt={view.rtt_unit} window={view.window} now={view.generated_at} />`
-->
<script lang="ts">
	import type { PositionLatency, Unit, WindowView } from '#lib/api/types.ts';
	import { pageCursor } from '#lib/state/page-cursor.svelte.ts';
	import { knownZone } from '#lib/format/time.ts';
	import { newestText, oldText } from './newest.ts';
	import { placeOf, timeSpan } from './plot-area.ts';
	import { formatValue } from './series.ts';
	import { SHADES, delayCells, shadeOf, shadeScale, type Cell } from './shades.ts';
	import StatePatterns from './StatePatterns.svelte';
	import TimeTrack from './TimeTrack.svelte';

	interface Props {
		/** The collectors with a reading in the window. */
		positions: PositionLatency[];
		rtt: Unit;
		window: WindowView;
		/** When the answer was made (UTC ISO 8601). */
		now: string;
	}

	const { positions, rtt, window, now }: Props = $props();
	const id = $props.id();
	const cursor = pageCursor();
	const span = $derived(timeSpan(window));
	const zone = $derived(knownZone(window.timezone) ? window.timezone : 'UTC');
	const rows = $derived(
		positions.map((p) => ({
			key: p.collector_id,
			name: p.position,
			median: p.median,
			cells: delayCells(p, rtt, span)
		}))
	);
	const scale = $derived(shadeScale(rows.map((r) => r.cells)));

	/**
	 * Say what one cell holds.
	 *
	 * @param cell - The cell.
	 * @returns Such as `1.22 ms`, `no answer` or `not measured`.
	 */
	function held(cell: Cell | undefined): string {
		if (cell?.value != null) return formatValue(cell.value, rtt.display);
		return cell?.unanswered ? 'no answer' : 'not measured';
	}

	/**
	 * Say what the last cell holds, and the newest measured delay where it holds none.
	 *
	 * @param row - The collector's row.
	 * @returns Such as `1.22 ms`, or `no answer, 1.36 ms at 16:46`.
	 */
	function newest(row: (typeof rows)[number]): string {
		const { cells, median } = row;
		const cell = cells.at(-1);
		if (cell?.value != null) return `${held(cell)}${oldText(median, now, zone)}`;
		const last = newestText(median, rtt, now, zone);
		return last === null ? held(cell) : `${held(cell)}, ${last}`;
	}

	/**
	 * Say each collector's delay in the cell of a moment.
	 *
	 * @param at - Unix seconds; null for the newest measured delay.
	 * @returns Such as `from east 1.22 ms; from west not measured`.
	 */
	function words(at: number | null): string {
		return rows
			.map((r) => {
				if (at === null) return `from ${r.name} ${newest(r)}`;
				return `from ${r.name} ${held(r.cells.find((c) => at < c.end) ?? r.cells.at(-1))}`;
			})
			.join('; ');
	}

	const summary = (cells: Cell[]) => {
		const own = shadeScale([cells]);
		if (!own) return cells.some((c) => c.unanswered) ? 'No answer' : 'Not measured';
		const range = `From ${formatValue(own[0], rtt.display)} to ${formatValue(own[1], rtt.display)}`;
		return cells.some((c) => c.unanswered) ? `${range}, with no answer in between` : range;
	};

	let box: HTMLDivElement;
	$effect(() => cursor?.tell('Delay', words, () => box));
</script>

<StatePatterns {id} />
<div class="shades" data-testid="delay-shades" bind:this={box}>
	<p>
		<span data-testid="shade-now">
			{words(cursor?.at ?? null)}
		</span>
		{#if scale}
			<span class="key">
				{formatValue(scale[0], rtt.display)}
				<svg width={SHADES * 14} height="12" aria-hidden="true">
					{#each { length: SHADES }, i (i)}
						<rect class="s{i + 1}" x={i * 14} y="0" width="14" height="12" />
					{/each}
				</svg>
				{formatValue(scale[1], rtt.display)}, more colour is slower
			</span>
		{/if}
	</p>
	{#each rows as r (r.key)}
		<TimeTrack
			track="shades"
			name={r.name}
			{span}
			lossAxis
			words="Delay from {r.name}. {summary(r.cells)}."
		>
			{#each r.cells as c (c.start)}
				{const x = $derived(placeOf(c.start, span) ?? '0')}
				<rect
					class={c.value === null || !scale ? null : `s${shadeOf(c.value, scale)}`}
					fill={c.value === null
						? `url(#${id}-${c.unanswered ? 'none' : 'unmeasured'})`
						: undefined}
					{x}
					width="{((c.end - c.start) / (span[1] - span[0])) * 100}%"
					y="0"
					height="14"
				/>
			{/each}
		</TimeTrack>
	{/each}
</div>

<style>
	/* The first line is the heading's, as in the other drawings. */
	.shades {
		margin-top: -1.5rem;
	}
	p {
		display: flex;
		flex-wrap: wrap;
		justify-content: flex-end;
		gap: 0 1rem;
		min-height: 1.5rem;
		margin: 0 0 0.3rem;
		padding-left: 7rem;
		font-size: 0.87rem;
	}
	@media (max-width: 40rem) {
		.shades {
			margin-top: 0;
		}
		p {
			padding-left: 0;
			justify-content: flex-start;
		}
	}
	.key {
		color: var(--ink-secondary);
	}
	.key svg {
		vertical-align: -1px;
	}
	.s1 {
		fill: color-mix(in srgb, var(--series-latency-1) 14%, var(--surface));
	}
	.s2 {
		fill: color-mix(in srgb, var(--series-latency-1) 34%, var(--surface));
	}
	.s3 {
		fill: color-mix(in srgb, var(--series-latency-1) 56%, var(--surface));
	}
	.s4 {
		fill: color-mix(in srgb, var(--series-latency-1) 78%, var(--surface));
	}
	.s5 {
		fill: var(--series-latency-1);
	}
</style>
