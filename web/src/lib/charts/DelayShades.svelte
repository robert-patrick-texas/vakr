<!--
@component
The delay as steps of colour, one row for each collector, with more colour where it is slower (12.6;
Appendix E.58 #6).

The key names both ends of the scale in ms. A cell with no reading is hatched. The value under
the page's cursor stands beside the key, in words, so the colour is never the only sign.

Example: `<DelayShades positions={measured} rtt={view.rtt_unit} window={view.window} />`
-->
<script lang="ts">
	import type { PositionLatency, Unit, WindowView } from '#lib/api/types.ts';
	import { pageCursor } from '#lib/state/page-cursor.svelte.ts';
	import { placeOf, timeSpan } from './plot-area.ts';
	import { formatValue } from './series.ts';
	import { SHADES, delayCells, shadeOf, shadeScale, type Cell } from './shades.ts';
	import TimeTrack from './TimeTrack.svelte';

	interface Props {
		/** The collectors with a reading in the window. */
		positions: PositionLatency[];
		rtt: Unit;
		window: WindowView;
	}

	const { positions, rtt, window }: Props = $props();
	const id = $props.id();
	const cursor = pageCursor();
	const span = $derived(timeSpan(window));
	const rows = $derived(
		positions.map((p) => ({
			key: p.collector_id,
			name: p.position,
			cells: delayCells(p, rtt, span)
		}))
	);
	const scale = $derived(shadeScale(rows.map((r) => r.cells)));

	/**
	 * Say each collector's delay in the cell of a moment.
	 *
	 * @param at - Unix seconds.
	 * @returns Such as `from east 1.22 ms; from west not measured`.
	 */
	function words(at: number): string {
		return rows
			.map((r) => {
				const cell = r.cells.find((c) => at < c.end) ?? r.cells.at(-1);
				const value = cell?.value == null ? 'not measured' : formatValue(cell.value, rtt.display);
				return `from ${r.name} ${value}`;
			})
			.join('; ');
	}

	const summary = (cells: Cell[]) => {
		const own = shadeScale([cells]);
		return own
			? `From ${formatValue(own[0], rtt.display)} to ${formatValue(own[1], rtt.display)}`
			: 'Not measured';
	};

	$effect(() => cursor?.tell('Delay', words));
</script>

<svg class="patterns" aria-hidden="true" width="0" height="0">
	<defs>
		<pattern {id} width="6" height="6" patternUnits="userSpaceOnUse">
			<path class="hatch" d="M-1 1L1 -1M0 6L6 0M5 7L7 5" />
		</pattern>
	</defs>
</svg>
<div class="shades" data-testid="delay-shades">
	<p>
		<span data-testid="shade-now">
			{words(cursor?.at ?? span[1])}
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
					fill={c.value === null ? `url(#${id})` : undefined}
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
	.patterns {
		position: absolute;
	}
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
	.hatch {
		stroke: var(--ink-muted);
		stroke-width: 1.2;
	}
	.s1 {
		fill: color-mix(in srgb, var(--series-4) 14%, var(--surface));
	}
	.s2 {
		fill: color-mix(in srgb, var(--series-4) 34%, var(--surface));
	}
	.s3 {
		fill: color-mix(in srgb, var(--series-4) 56%, var(--surface));
	}
	.s4 {
		fill: color-mix(in srgb, var(--series-4) 78%, var(--surface));
	}
	.s5 {
		fill: var(--series-4);
	}
</style>
