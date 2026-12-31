<!--
@component
An interface's admin and oper state over time (12.5 "state timeline", 12.8).

The segment table is always shown: start, end, admin and oper state, and
the number of samples, with "no data" for a stretch in which nobody read the state, so a
gap is never read as "up". A port that is down has no samples: its state is that of its status record. A line under the chart names the master time
zone, as under every graph (ADR-039). The chart beside it is ECharts,
loaded on demand as its own chunk (E.31 lists the reason). If the chart
cannot load, the table still says everything.

Example: `<StatusTimeline view={timeline} />`
-->
<script lang="ts">
	import { onMount } from 'svelte';
	import type { TimelineView } from '#lib/api/types.ts';
	import { formatInstant, knownZone, zoneLabel } from '#lib/format/time.ts';
	import { inKiosk, scrollRegion } from '#lib/state/kiosk-context.ts';
	import { pageCursor } from '#lib/state/page-cursor.svelte.ts';
	import { backgroundOf } from './picture-menu.ts';
	import { picksRange } from './pick-on.ts';
	import { PLOT_LEFT, momentAt, placeOf, stretchOf, timeSpan } from './plot-area.ts';
	import { plotRoom } from './plot-room.ts';
	import { clock } from './ping.ts';
	import { epoch } from './series.ts';
	import { readPalette, themeColor } from './palette.ts';

	interface Props {
		view: TimelineView;
		/** Whose states they are, where a page has several timelines. */
		subject?: string;
	}

	const { view, subject = '' }: Props = $props();
	const room = plotRoom();
	const kiosk = inKiosk();
	const zone = $derived(knownZone(view.window.timezone) ? view.window.timezone : 'UTC');
	const span = $derived(timeSpan(view.window));
	const cursor = pageCursor();
	const x = $derived(placeOf(cursor?.at ?? null, span));
	const picked = $derived(stretchOf(cursor?.pick.box ?? null, span));
	let host: HTMLDivElement;
	let failed = $state(false);
	let chart = $state.raw<import('./echarts-timeline.ts').Timeline | null>(null);

	/**
	 * Read the theme's colours for the timeline.
	 *
	 * @returns The timeline style.
	 */
	function style() {
		const palette = readPalette();
		return {
			up: themeColor('--ink-good'),
			down: themeColor('--ink-error'),
			degraded: themeColor('--ink-attention'),
			unknown: themeColor('--ink-neutral'),
			word: themeColor('--page'),
			text: palette.muted,
			grid: palette.grid,
			background: backgroundOf(host),
			span: [span[0] * 1000, span[1] * 1000] as [number, number],
			right: room(),
			formatTime: (ms: number) => formatInstant(new Date(ms), zone).slice(5, 16)
		};
	}

	onMount(() => {
		let gone = false;
		import('./echarts-timeline.ts')
			.then((m) => {
				if (!gone) chart = m.createTimeline(host);
			})
			.catch(() => {
				failed = true;
			});
		return () => {
			gone = true;
			chart?.dispose();
		};
	});

	/**
	 * Move the page's cursor to the moment under the pointer.
	 *
	 * @param event - The pointer's move.
	 */
	function follow(event: PointerEvent & { currentTarget: SVGSVGElement }): void {
		cursor?.point(momentAt(event, event.currentTarget, span));
	}

	/**
	 * Say both states at a moment.
	 *
	 * @param at - Unix seconds; null for the end of the window.
	 * @returns Such as `admin up, oper down since 09:41`.
	 */
	function words(at: number | null): string {
		// The timeline holds 7 days at most, and the graphs above it may hold more (E.28).
		const from = view.segments[0] ? epoch(view.segments[0].start) : span[0];
		if (at !== null && at < from)
			return `not in the timeline, which starts ${clock(from, zone, span[1])}`;
		const now =
			view.segments.find((s) => at !== null && at >= epoch(s.start) && at < epoch(s.end)) ??
			view.segments.at(-1);
		if (!now) return 'no data';
		const since = clock(epoch(now.start), zone, span[1]);
		return `admin ${now.admin ?? 'no data'}, oper ${now.oper ?? 'no data'} since ${since}`;
	}

	$effect(() => cursor?.tell([subject, 'State'].filter(Boolean).join(', '), words, () => host));

	$effect(() => {
		// Draws once the chunk has loaded, and again when a refresh brings new segments or the
		// theme changes.
		chart?.update(view.segments, style());
	});
</script>

<div class="frame">
	<div
		class="timeline"
		role="img"
		aria-label="Admin and oper state of {view.subject} over time; the table follows"
		bind:this={host}
	></div>
	{#if cursor}
		<!-- Over the plot alone: the page's cursor, and the pointer that moves it or picks a range (E.77). -->
		<svg
			class="over"
			style:width="calc(100% - {PLOT_LEFT + room()}px)"
			role="presentation"
			onpointermove={follow}
			onpointerleave={() => cursor.point(null)}
			{@attach picksRange(cursor.pick, () => span)}
		>
			{#if picked}<rect class="picked" x={picked.x} width={picked.width} height="100%" />{/if}
			{#if x}<line x1={x} x2={x} y1="0" y2="100%" />{/if}
		</svg>
	{/if}
</div>
{#if failed}<p class="muted">
		The timeline chart could not be loaded; the table has every segment.
	</p>{/if}
<p class="muted zone" data-testid="zone">
	{zoneLabel(view.window.timezone, view.window.site_time_zone)}
</p>
{#if !kiosk}
	<details>
		<summary>State segments ({view.segments.length})</summary>
		<!-- The table holds no link, so its box is in the tab order on every page. -->
		<div class="table-wrap" {...scrollRegion(true, 'State segments')}>
			<table class="density-compact">
				<caption class="sr-only">State segments of {view.subject}</caption>
				<thead>
					<tr>
						<th scope="col">From</th>
						<th scope="col">To</th>
						<th scope="col">Admin</th>
						<th scope="col">Oper</th>
						<th scope="col" class="num">Samples</th>
					</tr>
				</thead>
				<tbody>
					{#each view.segments as s (s.start)}
						<tr>
							<td>{formatInstant(s.start, zone)}</td>
							<td>{formatInstant(s.end, zone)}</td>
							<td>{s.admin ?? 'no data'}</td>
							<td>{s.oper ?? 'no data'}</td>
							<td class="num">{s.samples}</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
	</details>
{/if}

<style>
	.frame {
		position: relative;
	}
	.timeline {
		width: 100%;
		height: 110px;
	}
	/* The grid of echarts-timeline.ts: PLOT_LEFT, the page's room at the right, and its top and bottom. */
	.over {
		position: absolute;
		left: 60px;
		top: 8px;
		height: 74px;
	}
	.over line {
		stroke: var(--ink);
		stroke-width: 1.5;
	}
	/* On paper the drawing has the width of the sheet, as the graphs over it (`paper.css`). */
	@media print {
		.timeline :global(div) {
			width: 100% !important;
		}
		.timeline :global(canvas) {
			width: 100% !important;
			height: auto !important;
		}
	}
	.zone {
		font-size: 0.85rem;
		margin: 0.3rem 0;
	}
</style>
