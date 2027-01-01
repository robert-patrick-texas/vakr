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
import { newestSum, stackOf, stackTime } from './bands.ts';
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
	median: series('rtt', [2000, null, 4000], 500), loss: series('loss_pct', [0, null, 40]),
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

const circuit = (id: string, view: GraphView) => ({ id, name: id, view });
const a = circuit('a', traffic([10, 20, 30], [1, 2, 3]));
const b = circuit('b', traffic([5, null, 5], [5, 5, 5]));
const c = circuit('c', traffic([7, 7, 7], [1, 1, 1]));

describe('stacked bands (E.63 #23, E.78)', () => {
	it('puts the circuits on each other, the first at the bottom', () => {
		const { tops, own, highest, circuits } = stackOf([a, b], 'out');
		expect(circuits.map((one) => one.id)).toEqual(['a', 'b']);
		expect(tops).toEqual([[1, 2, 3], [6, 7, 8]]); // prettier-ignore
		expect(own[1]).toEqual([5, 5, 5]);
		expect(highest).toBe(8);
	});
	it('goes on without one that was not measured, and those above it move down', () => {
		const { tops, own, total } = stackOf([a, b, c], 'in');
		expect(tops).toEqual([[10, 20, 30], [15, 20, 35], [22, 27, 42]]); // prettier-ignore
		expect(own[1]).toEqual([5, null, 5]);
		expect(total?.points.map((p) => p.value)).toEqual([22, 27, 42]);
		expect(total?.sum.lacks).toEqual([{ start: T(1), end: T(2), ids: ['b'] }]);
		expect(stackOf([a, b, c], 'both').tops[2]).toEqual([29, 30, 51]);
	});
	it('has a gap only where none was measured', () => {
		const down = circuit('d', traffic([9, null, null], [9, 9, 9]));
		const { tops, total } = stackOf([b, down], 'in');
		expect(tops).toEqual([[5, null, 5], [14, null, 5]]); // prettier-ignore
		expect(total?.markers).toMatchObject([{ kind: 'gap' }]);
	});
	it('keeps its bands where each circuit was measured for a part of the step', () => {
		const partly = (one: typeof a) => ({ ...one, view: { ...one.view,
			series: one.view.series.map((s) => ({ ...s, partial_steps: [{ t: at(1), measured: 0.5 }] })) } }); // prettier-ignore
		const { tops, total } = stackOf([partly(a), partly(c)], 'in');
		expect(tops).toEqual([[10, 10, 30], [17, 13.5, 37]]); // prettier-ignore
		expect(total?.markers).toEqual([]);
	});
});

describe('the circuits of a stack, and its newest sum', () => {
	it('leaves out a circuit without any reading, and says nothing was measured', () => {
		const silent = circuit('s', traffic([null, null], [null, null]));
		const { circuits, total } = stackOf([a, silent], 'in');
		expect(circuits.map((one) => one.id)).toEqual(['a']);
		expect(total?.sum).toMatchObject({ of: 2, never: ['s'], lacks: [] });
		expect(stackOf([silent], 'in')).toMatchObject({ xs: [], circuits: [], highest: 0 });
		expect(stackOf([], 'in')).toMatchObject({ xs: [], total: null });
	});
	it('takes the times that all circuits have, for one that is polled less often', () => {
		const seldom = circuit('s', traffic([7], [7]));
		expect(stackOf([a, seldom], 'in').xs).toEqual([T(0)]);
	});
	it('counts each circuit once, from the collector that reads it (MPOS-008, MPOS-T10)', () => {
		const from = (who: string) =>
			b.view.series.map((s) => ({ ...s, collector_id: who, position: who }));
		const only = { ...b, view: { ...b.view, series: from('west') } };
		const both = { ...b, view: { ...b.view, series: [...from('west'), ...from('east')] } };
		const whole = stackOf([a, b], 'in').highest;
		expect(stackOf([a, only], 'in').circuits.map((one) => one.id)).toEqual(['a', 'b']);
		expect([only, both].map((one) => stackOf([a, one], 'in').highest)).toEqual([whole, whole]);
	});

	it('is current while a circuit is, and has the time of the newest sum after that (E.58 #19)', () => {
		const polled = (one: typeof a, newest: number) => ({ ...one, view: { ...one.view,
			series: one.view.series.map((s) => ({ ...s, interval_seconds: 60, newest_at: at(newest) })) } }); // prettier-ignore
		const down = circuit('d', traffic([9, null, null], [9, null, null]));
		const stack = stackOf([polled(a, 2), polled(down, 0)], 'in');
		expect(newestSum(stack)).toBe(2);
		expect(stackTime(stack, at(3), 'UTC')).toBe('');
		expect(stackTime(stack, at(8), 'UTC')).toBe('10:02');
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
