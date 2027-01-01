/**
 * One line for each name of one collector in a graph (MPOS-008, UI-010; Appendix E.87 #4).
 *
 * A collector that had a device, lost it to the other one and got it back has a series for each of the two
 * times, and both have one name. In the drawing they are one line with a break between them. So the key has
 * one entry for it, which shows the value of either part and switches both off. Two collectors can have one
 * position, and so one name: a host that was built again. Their lines stay apart.
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';
import type { Series } from '#lib/api/types.ts';
import { OWN_LINE } from './page-graph.ts';
import { epoch } from './series.ts';

/**
 * Find a time for the break after a part of a line: one that the graph has already, so that no cursor stops
 * at a time without a reading.
 *
 * @param all - Every series of the graph.
 * @param end - The end of the part.
 * @param next - The first point of the part after it.
 * @returns The time of the first point between the two; the end itself where there is none.
 */
function breakAt(all: readonly Series[], end: string, next: string | undefined): string {
	const until = next === undefined ? Infinity : epoch(next);
	const between = all
		.flatMap((s) => s.points.map((p) => p.t))
		.filter((t) => epoch(t) >= epoch(end) && epoch(t) < until);
	return between.reduce((first, t) => (epoch(t) < epoch(first) ? t : first), between[0] ?? end);
}

/**
 * Put the parts of one line after each other, with a point without a value after each but the last.
 *
 * @param parts - The series of one name, the newest first.
 * @param all - Every series of the graph.
 * @returns One series. Its newest value is the newest one of them all.
 */
function joined(parts: readonly [Series, ...Series[]], all: readonly Series[]): Series {
	const [newest] = parts;
	const { newest_at, interval_seconds } =
		parts.find((s) => s.points.some((p) => p.value !== null)) ?? newest;
	const earliest = parts.toReversed();
	const points = earliest.flatMap((s, i) => {
		const end = s === newest ? undefined : s.resolutions.at(-1)?.end;
		if (!end) return s.points;
		const t = breakAt(all, end, earliest[i + 1]?.points[0]?.t);
		return [...s.points, { t, value: null, high: null, flags: [] }];
	});
	const resolutions = earliest.flatMap((s) => s.resolutions);
	return { ...newest, points, resolutions, newest_at, interval_seconds };
}

/**
 * The lines that a graph draws: one for each name of one collector.
 *
 * @param series - The series of the answer; the parts of one collector come newest first.
 * @returns The lines, in the order of the series; the same series where none has a second part.
 */
export function linesOf(series: Series[]): Series[] {
	const named = Map.groupBy(series, (s) => `${s.collector_id} ${s.label}`);
	if (named.size === series.length) return series;
	return [...named.values()].map((parts) => joined(parts as [Series, ...Series[]], series));
}

/**
 * How the lines of a graph break at a gap. With one collector that is the library's own way. Two collectors
 * have their points at different times, and then each line looks at its own points alone.
 *
 * @param positions - The collectors of the graph.
 * @returns Options of each line.
 */
export function breaksOf(positions: readonly string[]): Partial<uPlot.Series> {
	return positions.length > 1 ? OWN_LINE : {};
}
