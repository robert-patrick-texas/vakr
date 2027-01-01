<!--
@component
What the graphs of a page rest on, once for all of them, in words: resolution, zone, quality
markers, one table of numbers, exports (12.6, 12.8, UI-010, UI-015, API-012; Appendix E.58 #3,
#10).

Every series names its source per part of the window (native samples,
native buckets, or rollup buckets); where all are alike, it is said once. The
zone line names the display zone and the site's zone. A marker stretch that
several series share is listed once, with the API's reason, so a gap is
explained instead of looking like zero. The table gives exact values for
keyboard and screen-reader users; missing points are counted, never averaged
in as zero. The lowest and the highest value are measured ones, and not averages of a step; the highest
has its time (E.72). On a narrow screen the table scrolls in a named box that the
keyboard can reach, so the page never scrolls sideways (UI-011). Exports are
the API's bounded CSV and JSON files for the same window.

Example: `<GraphDetails graphs={[{ key: 'traffic', title: 'Traffic', series, unit, window, exports }]} />`
-->
<script module lang="ts">
	import type { Series, Unit, WindowView } from '#lib/api/types.ts';

	/** One graph of the page. */
	export interface GraphNumbers {
		/** Finds its rows, such as `traffic`. */
		key: string;
		title: string;
		series: Series[];
		unit: Unit;
		/** The unit of one series, when the series differ (delay and loss). */
		unitFor?: (s: Series) => Unit;
		window: WindowView;
		/** Bounded export links (CSV and JSON). */
		exports?: { label: string; href: string }[];
		notes?: string[];
		truncated?: boolean;
	}
</script>

<script lang="ts">
	import { formatInstant, zoneLabel } from '#lib/format/time.ts';
	import { scrollRegion } from '#lib/state/kiosk-context.ts';
	import { extreme, whenText, type Peak } from './peak.ts';
	import { measuredText } from './percentile.ts';
	import { MARKER_LETTER } from './uplot-options.ts';
	import { formatValue, resolutionText, sharedBands, summarize, unitOf } from './series.ts';

	interface Props {
		graphs: GraphNumbers[];
	}

	const { graphs }: Props = $props();

	/**
	 * Say when the highest value was: the time of its poll, or the step that holds it.
	 *
	 * @param peak - The highest value.
	 * @returns Such as `in the 2 h from 2026-12-24 14:00`.
	 */
	function whenOf(peak: Peak): string {
		return whenText(peak, (iso) => {
			const text = formatInstant(iso, zone);
			return peak.step === null ? text : text.slice(0, 16);
		});
	}
	const window = $derived(graphs[0]?.window);
	const zone = $derived(window?.timezone ?? 'UTC');
	const several = $derived(graphs.length > 1);
	const rows = $derived(
		graphs.flatMap((g) =>
			g.series.map((s) => {
				const unit = g.unitFor?.(s) ?? unitOf(s, g.unit);
				const scaled = (value?: number | null) =>
					formatValue(value == null ? null : value / unit.divisor, unit.display);
				const highest = extreme(s, 'high');
				return {
					...summarize(s, unit),
					...{ display: unit.display, key: g.key, title: g.title },
					min: scaled(extreme(s, 'low')?.value),
					max: scaled(highest?.value),
					maxAt: highest ? whenOf(highest) : '—',
					p95: s.p95?.value == null ? '—' : `${s.p95.text} (${measuredText(s)})`
				};
			})
		)
	);
	const reasons = $derived([
		...new Set(graphs.flatMap((g) => g.series.flatMap((s) => s.p95?.reason ?? [])))
	]);
	const percentiles = $derived(graphs.some((g) => g.series.some((s) => s.p95)));
	const resolution = $derived.by(() => {
		const each = graphs.flatMap((g) =>
			g.series.map((s) => ({ of: s.label, says: resolutionText(s.resolutions) }))
		);
		const kinds = new Set(each.map((e) => e.says));
		if (kinds.size === 1) return [...kinds].join('');
		return [...new Set(each.map((e) => `${e.of}: ${e.says}`))].join('; ');
	});
	const capped = $derived(graphs.some((g) => g.truncated || g.series.some((s) => s.truncated)));
	const notes = $derived([...new Set(graphs.flatMap((g) => g.notes ?? []))]);
	const exported = $derived(graphs.filter((g) => (g.exports ?? []).length > 0));
	const bands = $derived(sharedBands(graphs));
</script>

{#if window}
	<div class="details">
		<p class="disclosure muted">
			<span data-testid="zone">{zoneLabel(zone, window.site_time_zone)}</span>.
			<span data-testid="resolution">Resolution: {resolution}</span>.
			{#if capped}
				<strong>Points were capped</strong> at the point limit; buckets are wider than the poll interval.
			{/if}
		</p>
		{#each notes as note (note)}<p class="muted note">{note}</p>{/each}

		{#if bands.length > 0}
			<details>
				<summary>Quality markers ({bands.length})</summary>
				<ul class="markers">
					{#each bands as band, i (i)}
						<li>
							<span class="letter" aria-hidden="true">{MARKER_LETTER[band.kind]}</span>
							<strong>{band.kind.replace('_', ' ')}</strong>
							{formatInstant(new Date(band.start * 1000), zone)} – {formatInstant(
								new Date(band.end * 1000),
								zone
							)}
							({band.of.join(', ')}): {band.text}
						</li>
					{/each}
				</ul>
			</details>
		{/if}

		<!-- The table holds no link, so its box is in the tab order on every page. -->
		<div class="table-wrap" {...scrollRegion(true, 'Numbers of each series')}>
			<table class="summary density-compact">
				<caption class="sr-only">Numbers of each series in this window</caption>
				<thead>
					<tr>
						{#if several}<th scope="col">Graph</th>{/if}
						<th scope="col">Series</th>
						<th scope="col" class="num">Last</th>
						<th scope="col">At</th>
						<th scope="col" class="num">Min</th>
						<th scope="col" class="num">Mean</th>
						<th scope="col" class="num">Max</th>
						<th scope="col">Max at</th>
						{#if percentiles}<th scope="col" class="num">95th percentile</th>{/if}
						<th scope="col" class="num">Points (missing)</th>
					</tr>
				</thead>
				<tbody>
					<!-- A collector that got a device back has two series of one name (E.87 #4). -->
					{#each rows as s, i (i)}
						<tr data-numbers={s.key}>
							{#if several}<td>{s.title}</td>{/if}
							<th scope="row">{s.label}</th>
							<td class="num">{formatValue(s.last, s.display)}</td>
							<td>{formatInstant(s.lastAt, zone)}</td>
							<td class="num">{s.min}</td>
							<td class="num">{formatValue(s.mean, s.display)}</td>
							<td class="num">{s.max}</td>
							<td>{s.maxAt}</td>
							{#if percentiles}<td class="num">{s.p95}</td>{/if}
							<td class="num">{s.points} ({s.missing})</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
		{#if percentiles}
			<p class="muted note" data-testid="percentile-note">
				The 95th percentile is of the 15-minute averages of the whole window. A bill often takes
				5-minute averages, which usually give a slightly higher figure.
				{#each reasons as reason (reason)}No figure: {reason}.{/each}
			</p>
		{/if}
		{#if exported.length > 0}
			<p class="exports" data-testid="downloads">
				Download this window:
				{#each exported as g (g.key)}
					<span>
						{#if several}{g.title}{/if}
						{#each g.exports ?? [] as link (link.href)}
							<a href={link.href} download aria-label="{g.title}: {link.label}">{link.label}</a>
						{/each}
					</span>
				{/each}
			</p>
		{/if}
	</div>
{/if}

<style>
	.disclosure,
	.note {
		font-size: 0.85rem;
		margin: 0.3rem 0;
	}
	.markers {
		font-size: 0.85rem;
		padding-left: 1.1rem;
	}
	.letter {
		font-family: var(--font-mono);
		border: 1px solid var(--border);
		padding: 0 0.25em;
		margin-right: 0.3em;
	}
	.summary {
		margin-top: 0.4rem;
		font-size: 0.85rem;
	}
	.exports {
		font-size: 0.85rem;
	}
	.exports span {
		margin-left: 0.8rem;
	}
	.exports a {
		margin-left: 0.4rem;
	}
</style>
