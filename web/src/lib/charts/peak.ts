/**
 * The largest use of an interface in a graph's window (E.58 #12, RATE-008).
 *
 * @packageDocumentation
 */
import type { GraphView } from '#lib/api/types.ts';

/** The largest point of a use graph. */
export interface Peak {
	value: number;
	at: string;
	direction: 'in' | 'out';
	/** Seconds of the bucket that the point is the mean of; null for a single sample. */
	bucket: number | null;
}

/**
 * Find the largest use in the window, in either direction.
 *
 * @param view - The use graph's answer.
 * @returns The point; null when no point has a value.
 */
export function peakUse(view: GraphView | undefined): Peak | null {
	let best: Peak | null = null;
	for (const s of view?.available ? view.series : []) {
		const direction = s.metric.startsWith('out_') ? 'out' : 'in';
		const bucket = s.resolutions.at(-1)?.bucket_seconds ?? null;
		for (const p of s.points) {
			if (p.value === null || (best && p.value <= best.value)) continue;
			best = { value: p.value, at: p.t, direction, bucket };
		}
	}
	return best;
}
