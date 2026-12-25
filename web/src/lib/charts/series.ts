/**
 * Graph answers turned into chart data without inventing values (UI-010, 12.6, WEB-T04).
 *
 * The API sends each series as points `{t, value}` where a missing or
 * invalid value is `null`, plus `markers` for gap, baseline, restart,
 * discontinuity, partial, collector, and over-capacity stretches. Charts
 * need one shared time axis. `alignSeries` builds it from the union of all
 * points and keeps two kinds of "nothing" apart:
 *
 * - `null`: the API said there is no valid value here. The line breaks
 *   (a gap); it never drops to zero.
 * - `undefined`: this series simply has no point at another series' time
 *   (two positions polled a few seconds apart). The line is drawn across it.
 *
 * Values are divided by the unit's `divisor`, so the axis shows the unit
 * the API chose (`Mbit/s`, `ms`, `%`).
 *
 * @example
 * ```ts
 * const { xs, ys } = alignSeries(view.series, view.unit);
 * ```
 *
 * @packageDocumentation
 */
import type { GraphView, Marker, Resolution, Series, Unit } from '#lib/api/types.ts';

/**
 * The unit of one series: its own where the API names one, else the graph's.
 *
 * The graph's divisor is for its own unit alone. Dropped packets come as they are: scaled
 * together, 2,000 drops a second made 0.05 errors a second read as 0.
 *
 * @param s - The series.
 * @param unit - The graph's unit.
 * @returns Such as `drop/s` for dropped packets.
 */
export function unitOf(s: Series, unit: Unit): Unit {
	return s.unit ? { base: s.unit, display: s.unit, divisor: 1 } : unit;
}

/**
 * Tell whether a series counts dropped packets.
 *
 * @param s - The series.
 * @returns True for `in_discards` and `out_discards`.
 */
function countsDrops(s: Series): boolean {
	return s.metric.endsWith('_discards');
}

/** An errors answer as two graphs. */
export interface ErrorsAndDrops {
	errors: GraphView;
	/** Null when the answer has no series of dropped packets. */
	drops: GraphView | null;
	/** Why the window has no count of drops, in the API's words; null when it has one. */
	noDrops: string | null;
}

/**
 * Take the dropped packets out of an errors answer, for a graph of their own.
 *
 * @param view - The answer.
 * @returns The errors, and the drops with their own unit.
 */
export function splitDrops(view: GraphView): ErrorsAndDrops {
	const series = view.series.filter(countsDrops);
	const [first] = series;
	const errors = { ...view, series: view.series.filter((s) => !countsDrops(s)) };
	if (!first) return { errors, drops: null, noDrops: null };
	const counted = series.some((s) => s.points.some((p) => p.value !== null));
	const words = new Set(series.flatMap((s) => s.markers.map((m) => m.text)));
	return {
		errors,
		drops: { ...view, kind: 'drops', series, unit: unitOf(first, view.unit) },
		noDrops: counted ? null : [...words].join('; ') || 'no data in this window'
	};
}

/** One time axis and one value array per series. */
export interface Aligned {
	xs: number[];
	ys: (number | null | undefined)[][];
}

/**
 * Convert an ISO 8601 UTC time to Unix seconds.
 *
 * @param iso - Such as `2026-10-20T11:20:00Z`.
 * @returns Seconds since the epoch.
 */
export function epoch(iso: string): number {
	return Date.parse(iso) / 1000;
}

/**
 * Put every series on one time axis, keeping gaps as `null` and alignment holes as `undefined`.
 *
 * @param series - The series of one graph answer.
 * @param unit - The answer's unit; values are divided by `divisor`, or by a series' own.
 * @param axis - Series whose times the axis covers too, so that two graphs line up.
 * @returns The aligned arrays, times ascending.
 */
export function alignSeries(
	series: readonly Series[],
	unit: Unit,
	axis: readonly Series[] = []
): Aligned {
	const times = new Set<number>();
	for (const s of [...series, ...axis]) for (const p of s.points) times.add(epoch(p.t));
	const xs = [...times].sort((a, b) => a - b);
	const index = new Map(xs.map((x, i) => [x, i]));
	const ys = series.map((s) => {
		const { divisor } = unitOf(s, unit);
		const column: (number | null | undefined)[] = new Array<number | null | undefined>(xs.length);
		for (const p of s.points) {
			const i = index.get(epoch(p.t));
			if (i !== undefined) column[i] = p.value === null ? null : p.value / divisor;
		}
		return column;
	});
	return { xs, ys };
}

/** A marked stretch of a graph, in Unix seconds. */
export interface Band {
	start: number;
	end: number;
	kind: Marker['kind'];
	text: string;
	series: string;
	/** Written in the shade, after its letter, where it has the room. */
	says?: string;
}

/**
 * Collect the quality markers of every series as time bands.
 *
 * @param series - The series.
 * @returns Bands, earliest first; a stretch shared by several series appears once per series.
 */
export function markerBands(series: readonly Series[]): Band[] {
	const bands = series.flatMap((s) =>
		s.markers.map((m) => ({
			start: epoch(m.start),
			end: epoch(m.end),
			kind: m.kind,
			text: m.text,
			series: s.label
		}))
	);
	return bands.sort((a, b) => a.start - b.start || a.series.localeCompare(b.series));
}

/**
 * The bands that a graph shades: every marker but the plain gaps of dropped packets.
 *
 * No count of drops is no outage: the device may have no such counter, or the time may be from
 * before vakr read it. The list of markers still names each of these gaps.
 *
 * @param series - The series.
 * @returns Bands, earliest first.
 */
export function shadedBands(series: readonly Series[]): Band[] {
	return markerBands(
		series.map((s) =>
			countsDrops(s) ? { ...s, markers: s.markers.filter((m) => m.kind !== 'gap') } : s
		)
	);
}

/** A graph's name and its series, for the markers that several graphs share. */
export interface NamedSeries {
	title: string;
	series: Series[];
}

/** A marked stretch once, with the names of all that have it. */
export type SharedBand = Omit<Band, 'series'> & { of: string[] };

/**
 * List each marked stretch of some graphs once (Appendix E.58 #10).
 *
 * A stretch that every series of a graph has goes by the graph's name. One that only a part of
 * them has, such as use over the capacity in one direction, names those series.
 *
 * @param graphs - The graphs of a page.
 * @returns The stretches, earliest first.
 */
export function sharedBands(graphs: readonly NamedSeries[]): SharedBand[] {
	const several = graphs.length > 1;
	const found = new Map<string, SharedBand>();
	for (const { title, series } of graphs) {
		const bands = Map.groupBy(markerBands(series), (b) =>
			JSON.stringify([b.start, b.end, b.kind, b.text])
		);
		for (const [key, [first, ...rest]] of bands) {
			if (!first) continue;
			const names = [...new Set([first, ...rest].map((b) => b.series))];
			const whole = names.length > 1 && names.length === series.length;
			const all = several ? title : 'every series';
			const of = whole ? [all] : several ? names.map((n) => `${title}: ${n}`) : names;
			const { start, end, kind, text } = first;
			const known = found.get(key)?.of ?? [];
			found.set(key, { start, end, kind, text, of: [...known, ...of] });
		}
	}
	return [...found.values()].sort((a, b) => a.start - b.start);
}

/** Tabular summary of one series (12.6, 12.8: exact values without the chart). */
export interface Summary {
	label: string;
	points: number;
	missing: number;
	min: number | null;
	mean: number | null;
	max: number | null;
	last: number | null;
	lastAt: string | null;
}

/**
 * Summarize one series in its display unit; missing points are counted, never averaged as zero.
 *
 * @param series - The series.
 * @param unit - Its unit.
 * @returns The summary; statistics are `null` when no point has a value.
 */
export function summarize(series: Series, unit: Unit): Summary {
	const values: number[] = [];
	let last: number | null = null;
	let lastAt: string | null = null;
	for (const p of series.points) {
		if (p.value === null) continue;
		const v = p.value / unit.divisor;
		values.push(v);
		last = v;
		lastAt = p.t;
	}
	// In a long window a point has the start of its bucket, and not the time of its last poll.
	if (lastAt !== null) lastAt = series.newest_at ?? lastAt;
	const has = values.length > 0;
	return {
		label: series.label,
		points: series.points.length,
		missing: series.points.length - values.length,
		min: has ? Math.min(...values) : null,
		mean: has ? values.reduce((a, b) => a + b, 0) / values.length : null,
		max: has ? Math.max(...values) : null,
		last,
		lastAt
	};
}

/**
 * Describe what one series rests on: native samples or rollup buckets, per part of the window.
 *
 * @param resolutions - The series' `resolutions`.
 * @returns Such as `native samples` or `15 min rollup buckets`; joined with `then`.
 */
export function resolutionText(resolutions: readonly Resolution[]): string {
	if (resolutions.length === 0) return 'no data in this window';
	const parts = resolutions.map((r) => {
		const bucket = r.bucket_seconds;
		const width =
			bucket === null ? null : bucket >= 3600 ? `${bucket / 3600} h` : `${bucket / 60} min`;
		if (r.source === 'native')
			return width === null ? 'native samples' : `native, ${width} buckets`;
		return width === null ? `${r.source}` : `${width} ${r.source} buckets`;
	});
	return [...new Set(parts)].join(', then ');
}

/**
 * Format a value in a unit for a table cell or tooltip; missing stays a dash.
 *
 * @param value - The value already divided by the unit's divisor, or `null`.
 * @param display - The unit label, such as `Mbit/s`.
 * @returns Such as `12.3 Mbit/s`, or `—`.
 */
export function formatValue(value: number | null | undefined, display: string): string {
	if (value === null || value === undefined || !Number.isFinite(value)) return '—';
	// A measured zero reads plainly, and a value above it never reads as one (E.54 #5).
	if (value === 0) return `0 ${display}`;
	const abs = Math.abs(value);
	// A value above 0 never reads as 0 (12.5).
	if (value > 0 && value < 0.0005) return `under 0.001 ${display}`;
	const digits = abs >= 100 ? 0 : abs >= 10 ? 1 : abs >= 1 ? 2 : 3;
	return `${value.toFixed(digits)} ${display}`;
}
