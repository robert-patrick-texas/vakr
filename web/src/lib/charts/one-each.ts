/**
 * One series of each interface for a sum: no counter counts twice (MPOS-008; Appendix E.87 #5).
 *
 * Two interfaces of a sum may come from two collectors, for a device that one of them alone can reach. One
 * interface never does at one time.
 *
 * @packageDocumentation
 */
import type { Series } from '#lib/api/types.ts';
import { epoch } from './series.ts';
import type { Part } from './sum-steps.ts';

/** A series that two collectors measured, each in its own part of the window. */
interface Joined extends Series {
	/** Their positions, the earliest first. */
	from?: string[];
}

/**
 * Whose readings a series has.
 *
 * @param s - The series.
 * @returns The positions of its collectors, the earliest first.
 */
export function readFrom(s: Series): string[] {
	return (s as Joined).from ?? [s.position];
}

/**
 * Put the earlier part of a series before the later one. Where both cover the same time the later one
 * counts alone, so that no counter counts twice.
 *
 * @param later - The series of the collector that reads the interface now.
 * @param earlier - The series of the one before it.
 * @returns One series.
 */
function joined(later: Series, earlier: Series): Series {
	const gaps = later.markers.filter((m) => m.kind === 'gap').map((m) => epoch(m.start));
	const from = Math.min(...later.points.map((p) => epoch(p.t)), ...gaps);
	const before = <T extends { t: string }>(all: readonly T[]) =>
		all.filter((p) => epoch(p.t) < from);
	const points = before(earlier.points);
	if (points.length === 0) return later;
	const both: Joined = {
		...later,
		points: [...points, ...later.points],
		markers: [...earlier.markers.filter((m) => epoch(m.end) <= from), ...later.markers],
		partial_steps: [...before(earlier.partial_steps ?? []), ...(later.partial_steps ?? [])],
		resolutions: [...earlier.resolutions, ...later.resolutions],
		truncated: earlier.truncated || later.truncated,
		newest_at: later.newest_at ?? earlier.newest_at,
		longest_interval_seconds: Math.max(...[earlier, later].map((s) => s.longest_interval_seconds ?? s.interval_seconds ?? 0)) || null, // prettier-ignore
		from: [...new Set([...readFrom(earlier), ...readFrom(later)])]
	};
	return both;
}

/**
 * Give each interface one series of each metric: one counter is never counted twice, and two interfaces may
 * come from two collectors (MPOS-008, E.87 #5).
 *
 * The API gives a series of each collector that read the interface in the window: one, and two over the time of a
 * change, the later one first. The two do not overlap.
 *
 * @param parts - The interfaces.
 * @returns The same ones.
 */
export function oneEach<P extends Part>(parts: readonly P[]): P[] {
	return parts.map((part) => {
		const same = [...Map.groupBy(part.view?.series ?? [], (s) => s.metric).values()];
		if (!part.view || same.every((each) => each.length === 1)) return part;
		return { ...part, view: { ...part.view, series: same.map((each) => each.reduce(joined)) } };
	});
}
