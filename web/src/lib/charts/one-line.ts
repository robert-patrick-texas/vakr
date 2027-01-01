/**
 * One line for each name in a graph (MPOS-008, UI-010; Appendix E.87 #4).
 *
 * A collector that had a device, lost it to the other one and got it back has a series for each of the two
 * times, and both have one name. In the drawing they are one line with a break between them. So the key has
 * one entry for it, which shows the value of either part and switches both off.
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';
import type { Series } from '#lib/api/types.ts';
import { OWN_LINE } from './page-graph.ts';

/**
 * Put the parts of one line after each other, with a point without a value at the end of each but the last.
 *
 * @param parts - The series of one name, the newest first.
 * @returns One series. Its newest value is the newest one of them all.
 */
function joined(parts: readonly [Series, ...Series[]]): Series {
	const [newest] = parts;
	const { newest_at, interval_seconds } =
		parts.find((s) => s.points.some((p) => p.value !== null)) ?? newest;
	const points = parts.toReversed().flatMap((s) => {
		const end = s === newest ? undefined : s.resolutions.at(-1)?.end;
		return end ? [...s.points, { t: end, value: null, high: null, flags: [] }] : s.points;
	});
	const resolutions = parts.toReversed().flatMap((s) => s.resolutions);
	return { ...newest, points, resolutions, newest_at, interval_seconds };
}

/**
 * The lines that a graph draws: one for each name.
 *
 * @param series - The series of the answer; the parts of one collector come newest first.
 * @returns The lines, in the order of the series; the same series where each has a name of its own.
 */
export function linesOf(series: Series[]): Series[] {
	const named = Map.groupBy(series, (s) => s.label);
	if (named.size === series.length) return series;
	return [...named.values()].map((parts) => joined(parts as [Series, ...Series[]]));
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
