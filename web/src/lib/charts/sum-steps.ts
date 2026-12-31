/**
 * The steps of a sum: several interfaces on one time axis, and when one was not measured (Appendix
 * E.78, on the time grid of E.60 #11; RATE-004).
 *
 * Interfaces that are polled at different intervals, or at different moments of one interval, have
 * no step in common on a fine grid. So a step here is at least as long as the longest interval. A
 * step in which no poll of an interface was due is then no missing one: it does not count.
 *
 * The API says where polls are missing: the markers of the kind `gap`. The points alone do not. Over
 * more than 7 days a slow interface comes as single samples, with one empty point in a gap, and none in
 * a gap at the end of the window. So each step in a gap is a missing one, with or without a point.
 *
 * A step may be longer than an outage. The mean of its polls then stands for a part of the step only, and
 * the traffic of that interface may be in the others for the rest. So it counts for that part alone, and
 * the interface is one that the sum lacks there. The API does not say where in the step that part was. So the
 * parts of several interfaces count as if they came one after the other: the sum is not too high. Beside a
 * step in which none was measured they all touch the same gap. So there they cover the longest of them, and the
 * edge of a stop of the collector makes no false dip. That holds for those that were measured the longest on
 * the other side of the step. One that was measured less there may have handed over to another, or taken over
 * from it. So its part is added, as elsewhere.
 *
 * @packageDocumentation
 */
import type { GraphView, Series } from '#lib/api/types.ts';
import { epoch } from './series.ts';

/** One interface of a sum. */
export interface Part {
	id: string;
	/** Its graph from one collector; nothing when the API has none for it. */
	view: GraphView | undefined;
}

/** A stretch in which interfaces of a sum were not measured, in Unix seconds. */
export interface Lack {
	start: number;
	/** The start of the first step after it, or the end of the window. */
	end: number;
	/** The interfaces not measured, or not all the time, in the order of the parts. */
	ids: string[];
	/** None was measured at any time of it: a gap, and no sum. */
	gap?: true;
}

/** What each interface has at the steps that all of them share. */
export interface Steps {
	/** The start of each step, in Unix seconds. */
	xs: number[];
	/** Seconds of a step. */
	width: number;
	/** The interfaces with a reading in the window, in the order of the parts. */
	ids: string[];
	/** A column for each of `ids`: what it adds to the sum; null where it was not measured. */
	own: (number | null)[][];
	/**
	 * A column for each of `ids`: for how much of the time it was measured, 1 for all of it and 0 for none. The
	 * time is the longest one in which any of them can have been measured.
	 */
	share: number[][];
}

/**
 * Tell whether an interface has a reading in the window.
 *
 * @param view - Its graph.
 * @returns False when nothing was measured, in either direction.
 */
export function isMeasured(view: GraphView | undefined): boolean {
	return (view?.series ?? []).some((s) => s.points.some((p) => p.value !== null));
}

/**
 * Keep the series of one collector, the first that has a graph: two of them never add up (MPOS-008).
 *
 * @param parts - The interfaces.
 * @returns The same ones; one that only another collector measured has no series.
 */
export function oneCollector<P extends Part>(parts: readonly P[]): P[] {
	const who = parts.flatMap(({ view }) => view?.series ?? [])[0]?.collector_id;
	return parts.map((part) => {
		const own = part.view?.series.filter((s) => s.collector_id === who) ?? [];
		return { ...part, view: part.view && { ...part.view, series: own } };
	});
}

/**
 * What an interface has at each time of its graph.
 *
 * @param view - Its graph.
 * @param metrics - The metrics that count, added up: such as both directions of the traffic.
 * @returns Unix seconds to a value; null where one of the metrics was not measured.
 */
export function readings(
	view: GraphView | undefined,
	metrics: readonly string[]
): Map<number, number | null> {
	const [first = new Map<number, number | null>(), ...rest] = metrics.map((metric) => {
		const series = view?.series.find((s) => s.metric === metric);
		return new Map((series?.points ?? []).map((p) => [epoch(p.t), p.value]));
	});
	const add = (a: number | null, b: number | null) => (a === null || b === null ? null : a + b);
	const shared = [...first].filter(([t]) => rest.every((other) => other.has(t)));
	return new Map(
		shared.map(([t, value]) => [t, rest.reduce((n, other) => add(n, other.get(t) ?? null), value)])
	);
}

/**
 * The highest of some numbers, and 1 at least.
 *
 * @param values - The numbers.
 * @returns The highest.
 */
function most(values: readonly (number | null | undefined)[]): number {
	return values.reduce<number>((n, v) => Math.max(n, v ?? 0), 1);
}

/**
 * How long a step of a sum is: that of the graphs, or as many of them as the longest interval takes. That is the
 * longest one in the whole window: a device may be polled more often now than it was (E.82 #6).
 *
 * @param series - The series of every interface.
 * @returns Seconds.
 */
function widthOf(series: readonly Series[]): number {
	const interval = most(series.map((s) => s.longest_interval_seconds ?? s.interval_seconds));
	const step = most(series.flatMap((s) => s.resolutions.map((r) => r.bucket_seconds)));
	return Math.ceil(interval / step) * step;
}

/** What one interface has in a step. */
interface Step {
	/** The mean of what was measured. */
	mean: number;
	/** The share of the step in which it was measured. */
	share: number;
}

/**
 * How long a series was not measured in each step.
 *
 * @param s - The series, with its gaps as the API has them.
 * @param width - Seconds of a step.
 * @returns The start of each step with a gap to its seconds.
 */
function gapsIn(s: Series, width: number): Map<number, number> {
	const found = new Map<number, number>();
	for (const { kind, start, end } of s.markers) {
		const [from, to] = [epoch(start), epoch(end)];
		for (let step = startOf(from, width); kind === 'gap' && step < to; step += width) {
			const inside = Math.min(to, step + width) - Math.max(from, step);
			found.set(step, (found.get(step) ?? 0) + inside);
		}
	}
	return found;
}

const startOf = (t: number, width: number) => Math.floor(t / width) * width;

/**
 * Put the readings of one interface into steps: the mean of what was measured in each, and for how
 * much of it.
 *
 * @param series - Its series of the metrics that count.
 * @param values - Its readings.
 * @param width - Seconds of a step.
 * @returns The start of each step to what it has, null where nothing was measured; not in the order of time.
 */
function inSteps(
	series: readonly Series[],
	values: ReadonlyMap<number, number | null>,
	width: number
): Map<number, Step | null> {
	const interval = most(series.map((s) => s.interval_seconds));
	const grain = most(series.flatMap((s) => s.resolutions.map((r) => r.bucket_seconds ?? interval)));
	const partial = new Map<number, number>();
	for (const { t, measured } of series.flatMap((s) => s.partial_steps ?? []))
		partial.set(epoch(t), Math.min(measured, partial.get(epoch(t)) ?? 1));
	const gaps = series.map((s) => gapsIn(s, width));
	const found = Map.groupBy(values, ([t]) => startOf(t, width));
	const all = new Set([...found.keys(), ...gaps.flatMap((g) => [...g.keys()])]);
	return new Map(
		[...all].map((step) => {
			const points = found.get(step) ?? [];
			const known = points.flatMap(([t, value]) =>
				value === null ? [] : [{ value, share: partial.get(t) ?? 1 }]
			);
			if (known.length === 0) return [step, null];
			const read = known.length * Math.max(grain, interval);
			const empty = (points.length - known.length) * grain;
			const missing = Math.max(empty, ...gaps.map((g) => g.get(step) ?? 0));
			const shares = known.reduce((n, k) => n + k.share, 0);
			const mean = known.reduce((n, k) => n + k.value * k.share, 0) / shares;
			return [step, { mean, share: (shares / known.length) * (read / (read + missing)) }];
		})
	);
}

/**
 * How much of a step the interfaces cover together (E.78 #10).
 *
 * @param columns - What each interface has in each step.
 * @param step - The start of the step.
 * @param width - Seconds of a step.
 * @returns Their share of it, 1 at most.
 */
function coverOf(
	columns: readonly ReadonlyMap<number, Step | null>[],
	step: number,
	width: number
): number {
	const none = (at: number) => columns.every((c) => c.get(at) === null);
	const far = none(step - width) ? step + width : none(step + width) ? step - width : null;
	const beyond = columns.map((c) => (far === null ? null : c.get(far)));
	const highest = Math.max(...beyond.map((has) => has?.share ?? 0));
	let [longest, others] = [0, 0];
	columns.forEach((column, k) => {
		const share = column.get(step)?.share ?? 0;
		const has = beyond[k];
		// Nothing at all there: no poll of it was due, which tells nothing.
		const same = has === undefined || (has?.share ?? 0) === highest;
		if (far !== null && same) longest = Math.max(longest, share);
		else others += share;
	});
	return Math.min(1, longest + others);
}

/**
 * Line up the interfaces: the steps that all of them share, and what each one has there.
 *
 * @param parts - The interfaces.
 * @param metrics - The metrics that count, added up.
 * @returns The steps; an interface without any reading is left out.
 */
export function stepsOf(parts: readonly Part[], metrics: readonly string[]): Steps {
	const all = parts.map(({ id, view }) => {
		const series = view?.series.filter((s) => metrics.includes(s.metric)) ?? [];
		const gaps = series.flatMap((s) => s.markers.filter((m) => m.kind === 'gap'));
		return { id, series, gaps, values: readings(view, metrics) };
	});
	const inside = all.filter(({ values }) => [...values.values()].some((v) => v !== null));
	const width = widthOf(inside.flatMap(({ series }) => series));
	const columns = inside.map(({ series, values }) => inSteps(series, values, width));
	const shared = [...(columns[0]?.keys() ?? [])]
		.filter((step) => columns.every((column) => column.has(step)))
		.sort((a, b) => a - b);
	// The window may cut the first step: it then begins at its first point or gap, as the API has it.
	const first = Math.min(
		...inside.flatMap(({ values, gaps }) => [...values.keys(), ...gaps.map((g) => epoch(g.start))])
	);
	const any = shared.map((step) => coverOf(columns, step, width));
	const share = columns.map((column) =>
		shared.map((step, i) => (column.get(step)?.share ?? 0) / (any[i] || 1))
	);
	return {
		xs: shared.map((step) => Math.max(first, step)),
		width,
		ids: inside.map(({ id }) => id),
		own: columns.map((column, k) =>
			shared.map((step, i) => {
				const has = column.get(step);
				return has ? has.mean * (share[k]?.[i] ?? 0) : null;
			})
		),
		share
	};
}

/**
 * Find the stretches in which interfaces were not measured, or not all the time: a new one where others
 * are missing, and where a gap begins or ends.
 *
 * @param steps - What each interface has.
 * @param end - The end of the window, in Unix seconds.
 * @returns The stretches, earliest first.
 */
export function lacksOf(steps: Steps, end: number): Lack[] {
	const { xs, width, ids, own, share } = steps;
	const lacks: Lack[] = [];
	let before = '';
	xs.forEach((start, i) => {
		const missing = ids.filter((_, k) => (share[k]?.[i] ?? 0) < 1);
		const gap = own.every((column) => column[i] === null);
		const until = xs[i + 1] ?? Math.min(start + width, end);
		const last = lacks.at(-1);
		const same = `${gap} ${missing.join()}`;
		if (last && missing.length > 0 && same === before) last.end = until;
		else if (missing.length > 0)
			lacks.push({ start, end: until, ids: missing, ...(gap && { gap }) });
		before = same;
	});
	return lacks;
}
