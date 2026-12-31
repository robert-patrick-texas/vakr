/**
 * The sum of several interfaces: "at least" where one is missing, a gap where all are, and no
 * flicker between two poll intervals (RATE-004, UI-010; Appendix E.60 #11).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { GraphView, Series } from '#lib/api/types.ts';
import { splitDrops } from './series.ts';
import type { Part } from './sum-steps.ts';
import { isAtLeast, sumOf, unitFor } from './sums.ts';

const START = Date.parse('2026-12-24T10:00:00Z') / 1000;
const MINUTE = 60;
const T = (minutes: number) => START + minutes * MINUTE;
const iso = (seconds: number) => new Date(seconds * 1000).toISOString();

/** How a series is read. */
interface Read {
	/** Seconds of a step of the grid. */
	step?: number;
	interval?: number;
	/** Seconds from the start to the first poll. */
	from?: number;
}

/**
 * A series on a grid as the API makes it: a point for each step with a poll, and one without a value for
 * each step of a stretch without polls.
 *
 * @param metric - Such as `in_bps`.
 * @param value - What each poll reads.
 * @param away - The stretch without polls, in minutes.
 * @param read - The steps and the polls.
 * @returns The series, over an hour.
 */
function series(metric: string, value: number, away: [number, number], read: Read = {}): Series {
	const { step = 120, interval = 60, from = 0 } = read;
	const at = new Map<number, number | null>();
	for (let t = T(away[0]); t < T(away[1]); t += step) at.set(t, null);
	let newest: string | null = null;
	for (let t = START + from; t < T(60); t += interval) {
		if (t >= T(away[0]) && t < T(away[1])) continue;
		at.set(Math.floor(t / step) * step, value);
		newest = iso(t);
	}
	const points = [...at].sort(([a], [b]) => a - b).map(([t, v]) => ({ t: iso(t), value: v, flags: [], high: v })); // prettier-ignore
	return { metric, label: metric, collector_id: 'e', position: 'east', points, gaps: 0, markers: [],
		resolutions: [{ source: 'native', start: iso(START), end: iso(T(60)), bucket_seconds: step }],
		truncated: false, newest_at: newest, interval_seconds: interval,
		unit: metric.endsWith('_discards') ? 'drop/s' : null }; // prettier-ignore
}

/**
 * One interface of a sum.
 *
 * @param id - Its ID.
 * @param all - Its series.
 * @returns The interface with its graph.
 */
function part(id: string, ...all: Series[]): Part {
	const view: GraphView = { kind: 'traffic', subject_id: id, subject: id, available: all.length > 0,
		reason: all.length > 0 ? null : 'telemetry unavailable', source: 'auto', series: all,
		window: { start: iso(START), end: iso(T(60)), preset: null, timezone: 'UTC' },
		unit: { base: 'bit/s', display: 'Mbit/s', divisor: 1e6 }, truncated: false,
		references: [{ kind: 'capacity', value: 1e9, label: 'Capacity' }], generated_at: iso(T(60)),
		notes: ['one'] }; // prettier-ignore
	return { id, view };
}

const NEVER: [number, number] = [0, 0];
const four = (value: number, away = NEVER) =>
	['a', 'b', 'c', 'd'].map((id) =>
		part(id, series('in_bps', value, id === 'c' ? away : NEVER), series('out_bps', 1, NEVER))
	);
const values = (parts: Part[], k = 0) => sumOf(parts)?.series[k]?.points.map((p) => p.value) ?? [];

describe('a sum of interfaces', () => {
	it('adds up every step, and shows it in a unit of its own', () => {
		const sum = sumOf(four(400e6));
		expect(new Set(values(four(400e6)))).toEqual(new Set([1600e6]));
		expect(sum?.unit).toEqual({ base: 'bit/s', display: 'Gbit/s', divisor: 1e9 });
		expect(sum?.series.map((s) => s.metric)).toEqual(['in_bps', 'out_bps']);
		expect(sum?.series[0]).toMatchObject({ gaps: 0, markers: [], newest_at: iso(T(59)) });
		expect(sum?.series[0]?.sum).toMatchObject({ of: 4, never: [], lacks: [] });
	});
	it('has no peak, no level line and no note of one interface', () => {
		const sum = sumOf(four(1));
		expect(sum?.series[0]?.points.some((p) => p.high != null)).toBe(false);
		expect(sum).toMatchObject({ references: [], notes: [], subject: '4 interfaces together' });
	});
	it('takes its units from the same rule as the API', () => {
		expect([2e12, 3e6, 10].map((v) => unitFor('pkt/s', v).display)).toEqual(['Tpkt/s', 'Mpkt/s', 'pkt/s']); // prettier-ignore
	});
	it('goes on without a circuit that is down, and says "at least" for that stretch', () => {
		const parts = four(100, [20, 50]);
		const [into, out] = sumOf(parts)?.series ?? [];
		expect(new Set(values(parts))).toEqual(new Set([400, 300]));
		expect(into?.sum.lacks).toEqual([{ start: T(20), end: T(50), ids: ['c'] }]);
		expect(into?.markers).toEqual([]);
		const flagged = into?.points.filter((_, i) => isAtLeast(into.sum, i)) ?? [];
		expect(flagged.map((p) => p.value)).toEqual(new Array(15).fill(300));
		expect(into?.sum.measured.slice(9, 11)).toEqual([4, 3]);
		expect(out?.sum.lacks).toEqual([]);
	});
	it('says who is missing now, up to the end of the window', () => {
		const [into] = sumOf(four(1, [50, 60]))?.series ?? [];
		expect(into?.sum.lacks).toEqual([{ start: T(50), end: T(60), ids: ['c'] }]);
	});
	it('starts a new stretch where another one is missing, and has a gap where all are', () => {
		const a = part('a', series('in_bps', 5, [10, 30]));
		const b = part('b', series('in_bps', 7, [20, 40]));
		const [into] = sumOf([a, b])?.series ?? [];
		expect(into?.sum.lacks).toEqual([
			{ start: T(10), end: T(20), ids: ['a'] },
			{ start: T(20), end: T(30), ids: ['a', 'b'] },
			{ start: T(30), end: T(40), ids: ['b'] }
		]);
		expect(values([a, b]).slice(9, 16)).toEqual([7, null, null, null, null, null, 5]);
		expect(into?.gaps).toBe(5);
		expect(into?.markers).toMatchObject([{ kind: 'gap', start: iso(T(20)), end: iso(T(30)) }]);
		expect([5, 10, 15].map((i) => into && isAtLeast(into.sum, i))).toEqual([true, false, true]);
	});
});

describe('interfaces without a reading', () => {
	it('are left out of the sum, and make no stretch of it', () => {
		const silent = part('s', series('in_bps', 1, [0, 60]));
		const sum = sumOf([...four(1), silent, part('gone'), { id: 'lost', view: undefined }]);
		expect(sum?.available).toBe(true);
		expect(sum?.series[0]?.sum).toMatchObject({
			of: 7,
			never: ['s', 'gone', 'lost'],
			lacks: []
		});
		expect(sum?.series[0]?.sum.measured[0]).toBe(4);
		expect(sum?.series[0]?.sum.measured.some((_, i) => sum.series[0] && isAtLeast(sum.series[0].sum, i))).toBe(false); // prettier-ignore
	});
	it('have the reason where there is no sum at all', () => {
		expect(sumOf([{ id: 'a', view: undefined }])).toBeNull();
		expect(sumOf([part('a')])).toMatchObject({ available: false, series: [] });
		const [into] = sumOf([part('s', series('in_bps', 1, [0, 60]))])?.series ?? [];
		expect(into).toMatchObject({ points: [], newest_at: null, sum: { of: 1, never: ['s'] } });
	});
	it('are told apart for errors and for drops', () => {
		const counts = (id: string, away: [number, number]) =>
			part(id, series('in_errors', 1, NEVER), series('in_discards', 9000, away));
		const sum = sumOf([counts('a', NEVER), counts('b', [0, 60])]);
		expect(sum?.unit.display).toBe('bit/s'); // the drops do not scale the errors
		const { errors, drops } = splitDrops(sum as GraphView);
		expect(errors.series[0]).toMatchObject({ sum: { of: 2, never: [] } });
		expect(drops?.series[0]).toMatchObject({ unit: 'drop/s', sum: { of: 2, never: ['b'] } });
	});
});

describe('interfaces that are polled at 1 and at 5 minutes', () => {
	const often = part('a', series('in_bps', 10, NEVER));
	const seldom = (id: string, from: number, away = NEVER) =>
		part(id, series('in_bps', 1, away, { interval: 300, from }));

	it('do not flicker: a step without a poll that was due is no missing one', () => {
		const parts = [often, seldom('b', 0)];
		expect(new Set(values(parts))).toEqual(new Set([11]));
		expect(sumOf(parts)?.series[0]?.sum.lacks).toEqual([]);
	});
	it('have a sum also when each one is polled at its own moment', () => {
		// On a grid of 2 minutes these two never have a poll in the same step.
		const parts = [often, seldom('b', 0), seldom('c', 130)];
		const [into] = sumOf(parts)?.series ?? [];
		expect(new Set(values(parts))).toEqual(new Set([12]));
		expect(into?.points).toHaveLength(10);
		expect(into?.resolutions[0]?.bucket_seconds).toBe(360);
		expect(into?.interval_seconds).toBe(300);
		expect(into?.sum.lacks).toEqual([]);
	});
	it('are "at least" once, from the first missing step to the next poll', () => {
		const [into] = sumOf([often, seldom('b', 0, [18, 42])])?.series ?? [];
		expect(into?.sum.lacks).toEqual([{ start: T(18), end: T(42), ids: ['b'] }]);
	});
});
