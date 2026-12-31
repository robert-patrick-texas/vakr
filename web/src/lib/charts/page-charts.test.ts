/**
 * The graphs of custom pages: the ping graph, stacked bands and the use of capacity (E.63 #21 to
 * #24; ICMP-009, RATE-004, RATE-008, UI-010).
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';
import { describe, expect, it } from 'vitest';
import type { GraphView, PositionLatency, Series } from '#lib/api/types.ts';
import { byteSize, unmeasured } from '#lib/format/volume.ts';
import { gapWords, rateUnit, stackOf, stackTime } from './bands.ts';
import {
	delayRange,
	delayWords,
	lossRange,
	newestWords,
	pingData,
	pingOptions
} from './ping-graph.ts';
import { epoch } from './series.ts';
import type { Palette } from './palette.ts';
import { isMeasured } from './sum-steps.ts';
import { useGraph } from './use-graph.ts';

const MS = { base: 'us', display: 'ms', divisor: 1000 };
const at = (minute: number) => `2026-12-24T10:${String(minute).padStart(2, '0')}:00Z`;
const T = (minute: number) => epoch(at(minute));

/**
 * A series with one point for each value, a minute apart.
 *
 * @param metric - Such as `in_bps`.
 * @param values - The values; null is a gap.
 * @param edge - How far its low and high are from a value.
 * @returns The series.
 */
function series(metric: string, values: (number | null)[], edge = 0): Series {
	const points = values.map((value, i) => ({
		t: at(i), value, flags: [],
		low: value === null || !edge ? null : value - edge,
		high: value === null || !edge ? null : value + edge
	})); // prettier-ignore
	return { metric, label: metric, collector_id: 'e', position: 'east', points, gaps: 0,
		resolutions: [], markers: [], truncated: false }; // prettier-ignore
}

/**
 * A traffic answer.
 *
 * @param into - Inbound bits per second, a minute apart.
 * @param out - Outbound.
 * @param references - The capacity lines.
 * @returns The answer.
 */
function traffic(
	into: (number | null)[],
	out: (number | null)[],
	references: GraphView['references'] = []
): GraphView {
	return { kind: 'traffic', subject_id: 'i', subject: 'core1 Gi0/0/1', available: true, reason: null,
		window: { start: at(0), end: at(10), preset: null, timezone: 'UTC' }, source: 'auto',
		unit: { base: 'bit/s', display: 'Mbit/s', divisor: 1e6 }, references, truncated: false,
		series: [series('in_bps', into), series('out_bps', out)], generated_at: at(10), notes: [] }; // prettier-ignore
}

/** One collector with a poll that is missing. */
const position = { collector_id: 'e', position: 'east', smoke_mode: 'median_envelope', probes: [],
	probes_truncated: false, median: series('rtt', [2000, null, 4000], 500), loss: series('loss_pct', [0, null, 40]),
	jitter: series('jitter', [100, null, 300]),
	polls: { measured: 2, with_loss: 1, unanswered: 0, counted_from: null, reason: null } } as PositionLatency; // prettier-ignore

describe('the ping graph (E.63 #21)', () => {
	it('has the delay with its spread, the jitter and the loss on one time axis', () => {
		const data = pingData(position, MS);
		expect(data.delay).toEqual([2, null, 4]);
		expect([data.low[0], data.high[2]]).toEqual([1.5, 4.5]);
		expect(data.jitter).toEqual([0.1, null, 0.3]);
		expect(data.loss).toEqual([0, null, 40]);
		expect(delayWords(data, 0, 'ms')).toBe('2.00 ms, 1.50 to 2.50');
		expect(delayWords(data, 1, 'ms')).toBe('—');
	});
	it('takes the spread from the single probes where the answer has them', () => {
		const probes = [
			{ t: at(0), rtts_us: [1000, null, 3000], median_us: 2000, loss_pct: 33, flags: [] }
		];
		const data = pingData({ ...position, smoke_mode: 'probes', probes }, MS);
		expect([data.low[0], data.high[0], data.low[2]]).toEqual([1, 3, null]);
	});
	it('keeps the loss on its foot: 100% never reaches the zero of the delay', () => {
		for (const height of [110, 170, 260]) {
			const [low, top] = delayRange(50, height);
			const [, whole] = lossRange(height);
			expect(-low / (top - low)).toBeGreaterThan(100 / whole);
		}
	});
});

describe('the numbers beside a ping graph (E.63 #21, E.58 #19)', () => {
	it('leaves the spread out of the numbers beside a narrow graph, so they keep to one line', () => {
		const hues = {
			delay: ['#111111', '#222222'],
			muted: '#333333',
			grid: '#444444',
			loss: '#555555'
		};
		const options = pingOptions({ position, data: pingData(position, MS), rtt: MS, zone: 'UTC',
			palette: hues as unknown as Palette, height: 110, now: at(3), span: [T(0), T(10)], right: 10 }); // prettier-ignore
		const value = options.series[1]?.value as (u: uPlot, v: number, s: number, i: number) => string;
		const beside = (width: number) => value({ width, cursor: { idx: 0 } } as uPlot, 2, 1, 0);
		expect([beside(620), beside(900)]).toEqual(['2.00 ms', '2.00 ms, 1.50 to 2.50']);
	});
	it('says the newest measured values, with their time once they are old (E.58 #19)', () => {
		const said = (now: string, seconds: number) => {
			const series = { interval_seconds: seconds };
			const { median, jitter, loss } = position;
			const all = { median: { ...median, ...series }, jitter: { ...jitter, ...series }, loss: { ...loss, ...series } };
			return newestWords({ position: { ...position, ...all }, rtt: MS, now, zone: 'UTC' });
		}; // prettier-ignore
		expect(said(at(3), 60)).toBe('delay 4.00 ms, jitter 0.300 ms, loss 40.0 %');
		expect(said(at(9), 60)).toBe(
			'delay 4.00 ms at 10:02, jitter 0.300 ms at 10:02, loss 40.0 % at 10:02'
		);
	});
});

describe('stacked bands (E.63 #23)', () => {
	const SPAN = [T(0), T(5)] as const;
	const circuit = (id: string, view: GraphView) => ({ id, name: id, view });
	const a = circuit('a', traffic([10, 20, 30], [1, 2, 3]));
	const b = circuit('b', traffic([5, null, 5], [5, 5, 5]));

	it('puts the circuits on each other, the first at the bottom', () => {
		const { tops, own, highest, circuits } = stackOf([a, b], 'out', SPAN);
		expect(circuits.map((c) => c.id)).toEqual(['a', 'b']);
		expect(tops).toEqual([[1, 2, 3], [6, 7, 8]]); // prettier-ignore
		expect(own[1]).toEqual([5, 5, 5]);
		expect(highest).toBe(8);
	});
	it('has a gap for all where one was not measured, and never a smaller sum', () => {
		expect(stackOf([a, b], 'in', SPAN).tops).toEqual([[10, null, 30], [15, null, 35]]); // prettier-ignore
		expect(stackOf([a, b], 'both', SPAN).tops[1]).toEqual([21, null, 43]);
	});
	it('leaves out a circuit without any reading, and says nothing was measured', () => {
		const silent = circuit('c', traffic([null, null], [null, null]));
		expect(isMeasured(silent.view)).toBe(false);
		expect(stackOf([a, silent], 'in', SPAN).circuits.map((c) => c.id)).toEqual(['a']);
		expect(stackOf([silent], 'in', SPAN)).toMatchObject({ xs: [], highest: 0 });
	});
	it('takes the times that all circuits have, for one that is polled less often', () => {
		const seldom = circuit('s', traffic([7], [7]));
		expect(stackOf([a, seldom], 'in', SPAN).xs).toEqual([T(0)]);
	});
	it('names the stretches without a sum', () => {
		const late = circuit('l', traffic([null, null, null, null, 9, 9], [1, 1, 1, 1, 1, 1]));
		const stack = stackOf([late], 'in', SPAN);
		expect(stack.gaps).toEqual([{ start: T(0), end: T(4), names: ['l'] }]);
	});

	it('says the time of the newest sum once a circuit has no value of its last poll (E.58 #19)', () => {
		const polled = (c: typeof a) => ({ ...c, view: { ...c.view,
			series: c.view.series.map((s) => ({ ...s, interval_seconds: 60 })) } }); // prettier-ignore
		const stack = stackOf([polled(a), polled(b)], 'in', SPAN);
		expect(stackTime(stack, at(3), 'UTC')).toBe('');
		expect(stackTime(stack, at(8), 'UTC')).toBe('10:02');
	});
	it('chooses a unit that reads well', () => {
		expect([rateUnit(2e9), rateUnit(3e6), rateUnit(10)].map((u) => u.display)).toEqual([
			'Gbit/s',
			'Mbit/s',
			'bit/s'
		]);
	});
});

describe('whose gap it is (E.63 #23)', () => {
	const named = (id: string, view: GraphView) => ({ id, name: id, view });
	it('names the circuit without data, and never one that was measured', () => {
		const well = named('well', traffic([1, 1, 1, 1, 1, 1], [1, 1, 1, 1, 1, 1]));
		const late = named('late', traffic([null, null, null, null, 9, 9], [1, 1, 1, 1, 1, 1]));
		const stack = stackOf([well, late], 'in', [T(0), T(5)]);
		expect(stack.gaps.map((g) => g.names)).toEqual([['late']]);
		// One that missed a part of that time is no reason for it; two that share it are.
		const part = named('part', traffic([1, 1, null, null, 1, 1], [1, 1, 1, 1, 1, 1]));
		expect(stackOf([part, late], 'in', [T(0), T(5)]).gaps[0]?.names).toEqual(['late']);
		const rest = named('rest', traffic([1, 1, 1, null, null, null], [1, 1, 1, 1, 1, 1]));
		expect(stackOf([late, rest], 'in', [T(0), T(5)]).gaps[0]?.names).toEqual(['late', 'rest']);
		expect(gapWords(stack, 'UTC', T(5))).toBe('late 10:00 to 10:04');
		expect(gapWords(stackOf([well], 'in', [T(0), T(5)]), 'UTC', T(5))).toBe('');
	});
});

describe('the use from a traffic answer (E.63 #22, RATE-008)', () => {
	it('measures each direction against its own capacity', () => {
		const view = useGraph(
			traffic(
				[50, null],
				[30, 60],
				[
					{ kind: 'capacity_in', value: 200, label: 'in' },
					{ kind: 'capacity_out', value: 60, label: 'out' }
				]
			)
		);
		expect(view.series.map((s) => s.points.map((p) => p.value))).toEqual([[25, null], [50, 100]]); // prettier-ignore
		expect(view).toMatchObject({
			available: true,
			unit: { display: '%' },
			references: [{ value: 100 }]
		});
	});
	it('says why there is no use without a capacity', () => {
		expect(useGraph(traffic([1], [1]))).toMatchObject({ available: false, series: [] });
	});
});

describe('volumes in words (E.63 #24)', () => {
	it('has decimal units, and a dash for what was not measured', () => {
		expect([null, 0, 950, 2.38e12, 1.5e6].map(byteSize)).toEqual([
			'—',
			'0 bytes',
			'950 bytes',
			'2.38 TB',
			'1.50 MB'
		]);
		expect([0, 30, 150, 4320].map(unmeasured)).toEqual(['', '30 min', '2.5 h', '3.0 days']);
	});
});
