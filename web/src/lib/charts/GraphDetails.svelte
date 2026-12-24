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
in as zero. On a narrow screen the table scrolls in a named box that the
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
	import { MARKER_LETTER } from './uplot-options.ts';
	import { formatValue, markerBands, resolutionText, summarize, unitOf } from './series.ts';

	interface Props {
		graphs: GraphNumbers[];
	}

	const { graphs }: Props = $props();
	const window = $derived(graphs[0]?.window);
	const zone = $derived(window?.timezone ?? 'UTC');
	const several = $derived(graphs.length > 1);
	const rows = $derived(
		graphs.flatMap((g) =>
			g.series.map((s) => {
				const unit = g.unitFor?.(s) ?? unitOf(s, g.unit);
				return { ...summarize(s, unit), display: unit.display, key: g.key, title: g.title };
			})
		)
	);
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
	/** Each marked stretch once, with the graphs or the series that have it. */
	const bands = $derived.by(() => {
		const found = graphs.flatMap((g) =>
			markerBands(g.series).map((b) => ({ ...b, series: several ? g.title : b.series }))
		);
		const same = Map.groupBy(found, (b) => JSON.stringify([b.start, b.end, b.kind, b.text]));
		return [...same.values()]
			.flatMap(([first, ...rest]) =>
				first ? [{ ...first, of: [...new Set([first, ...rest].map((b) => b.series))] }] : []
			)
			.sort((a, b) => a.start - b.start);
	});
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
						<th scope="col" class="num">Points (missing)</th>
					</tr>
				</thead>
				<tbody>
					{#each rows as s (`${s.key} ${s.label}`)}
						<tr data-numbers={s.key}>
							{#if several}<td>{s.title}</td>{/if}
							<th scope="row">{s.label}</th>
							<td class="num">{formatValue(s.last, s.display)}</td>
							<td>{formatInstant(s.lastAt, zone)}</td>
							<td class="num">{formatValue(s.min, s.display)}</td>
							<td class="num">{formatValue(s.mean, s.display)}</td>
							<td class="num">{formatValue(s.max, s.display)}</td>
							<td class="num">{s.points} ({s.missing})</td>
						</tr>
					{/each}
				</tbody>
			</table>
		</div>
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
