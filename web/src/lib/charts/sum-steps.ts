/**
 * The steps of a sum: several interfaces on one time axis, and when one was not measured (Appendix
 * E.60 #11; RATE-004).
 *
 * Interfaces that are polled at different intervals, or at different moments of one interval, have
 * no step in common on a fine grid. So a step here is at least as long as the longest interval. A
 * step in which no poll of an interface was due is then no missing one: it does not count.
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
	/** The interfaces that were not measured, in the order of the parts. All of the sum: a gap. */
	ids: string[];
}

/** What each interface has at the steps that all of them share. */
export interface Steps {
	/** The start of each step, in Unix seconds. */
	xs: number[];
	/** Seconds of a step. */
	width: number;
	/** The interfaces with a reading in the window, in the order of the parts. */
	ids: string[];
	/** A column for each of `ids`; null where it was not measured. */
	own: (number | null)[][];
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
 * How long a step of a sum is: that of the graphs, or as many of them as the longest interval takes.
 *
 * @param series - The series of every interface.
 * @returns Seconds.
 */
function widthOf(series: readonly Series[]): number {
	const most = (values: (number | null | undefined)[]) =>
		values.reduce<number>((n, v) => Math.max(n, v ?? 0), 1);
	const interval = most(series.map((s) => s.interval_seconds));
	const step = most(series.flatMap((s) => s.resolutions.map((r) => r.bucket_seconds)));
	return Math.ceil(interval / step) * step;
}

/**
 * Put the readings of one interface into steps: the mean of what was measured in each.
 *
 * @param values - Its readings.
 * @param width - Seconds of a step.
 * @returns The start of each step to its value; null for one in which nothing was measured.
 */
function inSteps(
	values: ReadonlyMap<number, number | null>,
	width: number
): Map<number, number | null> {
	const steps = Map.groupBy(values, ([t]) => Math.floor(t / width) * width);
	return new Map(
		[...steps].map(([step, found]) => {
			const measured = found.flatMap(([, value]) => value ?? []);
			const total = measured.reduce((a, b) => a + b, 0);
			return [step, measured.length === 0 ? null : total / measured.length];
		})
	);
}

/**
 * Line up the interfaces: the steps that all of them share, and what each one has there.
 *
 * @param parts - The interfaces.
 * @param metrics - The metrics that count, added up.
 * @returns The steps; an interface without any reading is left out.
 */
export function stepsOf(parts: readonly Part[], metrics: readonly string[]): Steps {
	const all = parts.map(({ id, view }) => ({ id, view, values: readings(view, metrics) }));
	const inside = all.filter(({ values }) => [...values.values()].some((v) => v !== null));
	const width = widthOf(
		inside.flatMap(({ view }) => view?.series.filter((s) => metrics.includes(s.metric)) ?? [])
	);
	const columns = inside.map(({ values }) => inSteps(values, width));
	const shared = [...(columns[0]?.keys() ?? [])]
		.filter((step) => columns.every((column) => column.has(step)))
		.sort((a, b) => a - b);
	// The window may cut the first step: it then begins at its first point, as the API has it.
	const first = Math.min(...inside.flatMap(({ values }) => [...values.keys()]));
	return {
		xs: shared.map((step) => Math.max(first, step)),
		width,
		ids: inside.map(({ id }) => id),
		own: columns.map((column) => shared.map((step) => column.get(step) ?? null))
	};
}

/**
 * Find the stretches in which interfaces were not measured: a new one where others are missing.
 *
 * @param steps - What each interface has.
 * @param end - The end of the window, in Unix seconds.
 * @returns The stretches, earliest first.
 */
export function lacksOf(steps: Steps, end: number): Lack[] {
	const { xs, width, ids, own } = steps;
	const lacks: Lack[] = [];
	let before = '';
	xs.forEach((start, i) => {
		const missing = ids.filter((_, k) => own[k]?.[i] === null);
		const until = xs[i + 1] ?? Math.min(start + width, end);
		const last = lacks.at(-1);
		if (last && missing.length > 0 && missing.join() === before) last.end = until;
		else if (missing.length > 0) lacks.push({ start, end: until, ids: missing });
		before = missing.join();
	});
	return lacks;
}
