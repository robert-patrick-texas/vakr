/**
 * SmokePing-style latency data for one collector position (12.6, ICMP-009, WEB-T05).
 *
 * The API sends, per position, every poll's per-probe RTTs (`probes`, the
 * "smoke"), the median series, the loss series, and jitter. `latencyData`
 * lays them on one time axis in the RTT display unit:
 *
 * - `smoke[i]` holds every probe RTT of poll `i`; a lost probe is left out
 *   (it has no RTT), and the loss series counts it.
 * - `median` and `loss` keep `null` for polls without a value, so the
 *   median line breaks where every probe was lost instead of dropping to 0.
 * - In `median_envelope` mode (long windows) there are no probes; `low`
 *   and `high` bound the per-poll medians in each bucket.
 *
 * Positions are never merged (MPOS-008): one call per position. `delayTimes` gives the time axis
 * that two positions share in one graph (E.58 #5); a position has no value (`undefined`) at the
 * other's times.
 *
 * @example
 * ```ts
 * const d = latencyData(view.positions[0], view.rtt_unit);
 * ```
 *
 * @packageDocumentation
 */
import type { PositionLatency, Series, Unit } from '#lib/api/types.ts';
import { epoch } from './series.ts';

/** One position's latency on one time axis. */
export interface LatencyData {
	xs: number[];
	smoke: number[][];
	median: (number | null | undefined)[];
	loss: (number | null | undefined)[];
	low: (number | null | undefined)[];
	high: (number | null | undefined)[];
	lostProbes: number;
	probes: number;
}

/** One collector's part of a delay graph. */
export interface DelayPart {
	position: string;
	data: LatencyData;
	/** The answer's series, which say when their newest values were measured. */
	median: Series;
	loss: Series;
	/** The spread is the band between the lowest and the highest median; false: every probe. */
	envelope: boolean;
}

/**
 * The times at which any of some positions has a poll or a bucket.
 *
 * @param positions - Entries of `positions[]` of a `LatencyView`.
 * @returns Unix seconds, ascending.
 */
export function delayTimes(positions: readonly PositionLatency[]): number[] {
	const times = new Set<number>();
	for (const position of positions) {
		position.probes.forEach((p) => times.add(epoch(p.t)));
		position.median.points.forEach((p) => times.add(epoch(p.t)));
		position.loss.points.forEach((p) => times.add(epoch(p.t)));
	}
	return [...times].sort((a, b) => a - b);
}

/**
 * Tell whether a collector has any reading in the window.
 *
 * @param position - The collector's entry.
 * @returns False when nothing was stored; a poll that no probe answered is a reading.
 */
export function hasReading(position: PositionLatency): boolean {
	return position.probes.length > 0 || position.loss.points.some((p) => p.value !== null);
}

/**
 * Lay out one position's smoke, median, loss, and envelope.
 *
 * @param position - One `positions[]` entry of a `LatencyView`.
 * @param rtt - The RTT unit (`us` shown as `ms`).
 * @param xs - The time axis; the position's own when left out.
 * @returns The arrays, times ascending.
 */
export function latencyData(
	position: PositionLatency,
	rtt: Unit,
	xs: number[] = delayTimes([position])
): LatencyData {
	const at = new Map(xs.map((x, i) => [x, i]));
	const empty = () => new Array<number | null | undefined>(xs.length);
	const out: LatencyData = {
		xs,
		smoke: xs.map(() => []),
		median: empty(),
		loss: empty(),
		low: empty(),
		high: empty(),
		lostProbes: 0,
		probes: 0
	};
	for (const p of position.probes) {
		const i = at.get(epoch(p.t));
		if (i === undefined) continue;
		for (const r of p.rtts_us) {
			out.probes += 1;
			if (r === null) out.lostProbes += 1;
			else out.smoke[i]?.push(r / rtt.divisor);
		}
	}
	for (const p of position.median.points) {
		const i = at.get(epoch(p.t));
		if (i === undefined) continue;
		out.median[i] = p.value === null ? null : p.value / rtt.divisor;
		out.low[i] = p.low === null || p.low === undefined ? null : p.low / rtt.divisor;
		out.high[i] = p.high === null || p.high === undefined ? null : p.high / rtt.divisor;
	}
	for (const p of position.loss.points) {
		const i = at.get(epoch(p.t));
		if (i !== undefined) out.loss[i] = p.value;
	}
	return out;
}

/**
 * Take one collector's part of an answer.
 *
 * @param position - The collector's entry.
 * @param rtt - The unit of the delay.
 * @param xs - The time axis; the collector's own when left out.
 * @returns Its readings and its series.
 */
export function delayPart(position: PositionLatency, rtt: Unit, xs?: number[]): DelayPart {
	return {
		position: position.position,
		data: latencyData(position, rtt, xs),
		median: position.median,
		loss: position.loss,
		envelope: position.smoke_mode === 'median_envelope'
	};
}
