/**
 * The sum of several interfaces as one graph, step by step (Appendix E.78, on the time grid of E.60 #11;
 * RATE-004, UI-010).
 *
 * The API gives a graph for each interface, and the browser adds them up. So one interface can be left
 * out with no request, and stacked bands and sums follow one rule:
 *
 * - A step has the sum of every interface that was measured in it.
 * - Some of them were not: the sum goes on, and is **at least** what it says. `lacks` has the stretch.
 * - One was measured for a part of the step: it counts for that part, and the sum is "at least" too, also
 *   where each of them was measured for a part.
 * - None was measured: a gap. A missing value is never 0 and never guessed (invariant 1).
 * - An interface without any reading in the window is not in the sum. It makes no stretch: the graph
 *   says once that it is left out (`never`).
 * - A step in which no poll of an interface was due is no missing step (`sum-steps.ts`).
 *
 * Errors and drops can lack different interfaces, and so can the two directions. So each series says
 * for itself what it lacks.
 *
 * @example
 * ```ts
 * const sum = sumOf(rows.map((r) => ({ id: r.id, view: views.get(r.id) })));
 * sum?.series[0]?.sum.lacks; // [{ start: 1797000000, end: 1797003000, ids: ['0190…'] }]
 * ```
 *
 * @packageDocumentation
 */
import type { GraphView, Marker, Point, Series, Unit } from '#lib/api/types.ts';
import { oneEach, readFrom } from './one-each.ts';
import { epoch } from './series.ts';
import { lacksOf, stepsOf, type Lack, type Part, type Steps } from './sum-steps.ts';

/** What a series of a sum rests on. */
export interface Whole {
	/** How many interfaces were asked for. */
	of: number;
	/** Those without any reading in the window: they are not in the sum. */
	never: string[];
	/** How many interfaces each point has for the whole of its step, in the order of the points. */
	measured: number[];
	/** Those with a reading in the newest step, also where it is for a part of it. */
	here: string[];
	/** Where the sum lacks an interface that it has elsewhere, earliest first; one set for each. */
	lacks: Lack[];
	/** Seconds of a step that holds more than one poll of an interface; null where each is one poll. */
	averaged: number | null;
	/** The value is the use of what was measured, and so never "at least" (`sum-use.ts`). */
	share?: true;
}

/** One series of a sum. Its points have no peak: the peak of a sum is not the sum of the peaks. */
export interface SummedSeries extends Series {
	sum: Whole;
}

/** The sum of several interfaces, for the components that draw one interface's graph. */
export interface SummedGraph extends GraphView {
	series: SummedSeries[];
}

const PREFIXES = [[1e12, 'T'], [1e9, 'G'], [1e6, 'M'], [1e3, 'k']] as const; // prettier-ignore

/**
 * The unit in which a highest value reads well, by the rule of the API.
 *
 * @param base - Such as `bit/s`.
 * @param highest - The value.
 * @returns Such as `Mbit/s` with the divisor 1e6.
 */
export function unitFor(base: string, highest: number): Unit {
	const [divisor, prefix] = PREFIXES.find(([factor]) => highest >= factor) ?? [1, ''];
	return { base, display: `${prefix}${base}`, divisor };
}

/**
 * When the newest sum was measured: it is as old as the oldest reading in it.
 *
 * @param points - The points of the sum.
 * @param series - The series of the interfaces in it.
 * @returns UTC ISO 8601; null without a value.
 */
function newestOf(points: readonly Point[], series: readonly Series[]): string | null {
	const last = points.findLast((p) => p.value !== null);
	if (!last) return null;
	const times = series.flatMap((s) => (s.newest_at ? [s.newest_at] : []));
	const inIt = times.filter((t) => epoch(t) >= epoch(last.t)).sort((a, b) => epoch(a) - epoch(b));
	return inIt[0] ?? last.t;
}

/** Some interfaces added up. */
export interface Total {
	/** What each one has. */
	steps: Steps;
	series: SummedSeries;
}

/**
 * Seconds of a step that is the average of several polls.
 *
 * @param width - Seconds of a step.
 * @param series - The series of the interfaces.
 * @returns The width; null where no interface has more than one poll in a step.
 */
function averagedOver(width: number, series: readonly Series[]): number | null {
	const intervals = series.flatMap((s) => s.interval_seconds ?? []);
	return intervals.length > 0 && width > Math.min(...intervals) ? width : null;
}

/**
 * The stretches in which nothing was measured, as the markers of a graph.
 *
 * @param gaps - The stretches.
 * @returns Markers of the kind `gap`.
 */
function gapMarkers(gaps: readonly Lack[]): Marker[] {
	return gaps.map((gap) => ({
		kind: 'gap',
		start: new Date(gap.start * 1000).toISOString(),
		end: new Date(gap.end * 1000).toISOString(),
		text: 'no data: none of the interfaces was measured'
	}));
}

/**
 * Say whose readings a sum has, in its label: `Inbound (east)`, or `Inbound (east and west)`.
 *
 * @param like - A series of the sum.
 * @param inside - Every series in it.
 * @returns The label and the position.
 */
function named(like: Series, inside: readonly Series[]): Pick<Series, 'label' | 'position'> {
	const all = [...new Set(inside.flatMap(readFrom))].sort();
	if (all.length < 2) return { label: like.label, position: all[0] ?? like.position };
	const position = all.join(' and ');
	return { label: like.label.replace(`(${like.position})`, `(${position})`), position };
}

/**
 * Add up some metrics of interfaces.
 *
 * @param parts - The interfaces, each with one series of a metric (`oneEach`).
 * @param metrics - Such as `in_bps`, or both directions for one sum of them.
 * @returns The sum, with what each interface has; null when none has such a metric.
 */
export function totalOf(parts: readonly Part[], metrics: readonly string[]): Total | null {
	const found = parts.flatMap(({ id, view }) =>
		(view?.series ?? []).filter((s) => metrics.includes(s.metric)).map((series) => ({ id, series }))
	);
	const steps = stepsOf(parts, metrics);
	const inside = found.filter(({ id }) => steps.ids.includes(id)).map(({ series }) => series);
	const like = inside[0] ?? found[0]?.series;
	const end = parts.flatMap(({ view }) => view?.window.end ?? [])[0];
	if (!like || end === undefined) return null;
	const points = steps.xs.map((x, i): Point => {
		const values = steps.own.flatMap((column) => column[i] ?? []);
		const value = values.length === 0 ? null : values.reduce((a, b) => a + b, 0);
		return { t: new Date(x * 1000).toISOString(), value, flags: [] };
	});
	const lacks = lacksOf(steps, epoch(end));
	const series: SummedSeries = {
		...like,
		...named(like, inside),
		points,
		gaps: points.filter((p) => p.value === null).length,
		resolutions: like.resolutions.map((r) => ({ ...r, bucket_seconds: steps.width })),
		// Without any reading there is no step: the reason is what the API says of the interface.
		markers:
			steps.ids.length === 0
				? like.markers.filter((m) => m.kind === 'gap')
				: gapMarkers(lacks.filter((lack) => lack.gap)),
		truncated: inside.some((s) => s.truncated),
		newest_at: newestOf(points, inside),
		interval_seconds: Math.max(0, ...inside.map((s) => s.interval_seconds ?? 0)) || null,
		p95: null,
		sum: {
			of: parts.length,
			never: parts.map(({ id }) => id).filter((id) => !steps.ids.includes(id)),
			measured: steps.xs.map((_, i) => steps.share.filter((c) => c[i] === 1).length),
			here: steps.ids.filter((_, k) => (steps.share[k]?.at(-1) ?? 0) > 0),
			lacks,
			averaged: averagedOver(steps.width, inside)
		}
	};
	return { steps, series };
}

/**
 * Add up the graphs of several interfaces, each metric apart.
 *
 * Call it only when every request of the window has its answer. An interface whose answer is on its way
 * or failed would be named as one without a reading (`never`), and the sum would be too small with no
 * mark. Each interface counts once, from the collector that reads it (MPOS-008).
 *
 * @param parts - The interfaces, in the order of the reader; each one once.
 * @returns The sum; null while no interface has an answer.
 */
export function sumOf(parts: readonly Part[]): SummedGraph | null {
	const views = parts.flatMap(({ view }) => view ?? []);
	const like = views.find((v) => v.available) ?? views[0];
	if (!like) return null;
	const same = oneEach(parts);
	const metrics = new Set(same.flatMap(({ view }) => view?.series.map((s) => s.metric) ?? []));
	const series = [...metrics].flatMap((metric) => totalOf(same, [metric])?.series ?? []);
	// A series with a unit of its own, such as the drops, never sets the unit of the others.
	const values = series.flatMap((s) => (s.unit ? [] : s.points.map((p) => p.value ?? 0)));
	return {
		...like,
		subject_id: '',
		subject: `${parts.length} interfaces together`,
		series,
		unit: unitFor(like.unit.base, Math.max(0, ...values)),
		// The lines and the notes of one interface are not those of the sum.
		references: [],
		notes: [],
		truncated: series.some((s) => s.truncated)
	};
}
