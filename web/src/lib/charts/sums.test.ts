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
import { sumOf, unitFor } from './sums.ts';
import { iso, part, series, START, T } from './testkit.ts';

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
		expect(values(parts).filter((v) => v === 300)).toHaveLength(15);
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
			{ start: T(20), end: T(30), ids: ['a', 'b'], gap: true },
			{ start: T(30), end: T(40), ids: ['b'] }
		]);
		expect(values([a, b]).slice(9, 16)).toEqual([7, null, null, null, null, null, 5]);
		expect(into?.gaps).toBe(5);
		expect(into?.markers).toMatchObject([{ kind: 'gap', start: iso(T(20)), end: iso(T(30)) }]);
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
	});
	it('are those too that only a second collector measured: two never add up', () => {
		const west = { ...series('in_bps', 100, NEVER), collector_id: 'w', position: 'west' };
		const parts = [part('a', series('in_bps', 100, NEVER)), part('b', west)];
		expect(new Set(values(parts))).toEqual(new Set([100]));
		expect(sumOf(parts)?.series).toHaveLength(1);
		expect(sumOf(parts)?.series[0]).toMatchObject({ position: 'east', sum: { never: ['b'] } });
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

	it('say when a step holds more than one poll', () => {
		expect(sumOf(four(1))?.series[0]?.sum.averaged).toBe(120);
		const each = part('a', series('in_bps', 1, NEVER, { step: 60 }));
		expect(sumOf([each])?.series[0]?.sum.averaged).toBeNull();
	});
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
		expect(into?.sum).toMatchObject({ averaged: 360, lacks: [] });
		for (const s of parts.flatMap(({ view }) => view?.series ?? []))
			Object.assign(s, { interval_seconds: 60, longest_interval_seconds: 300 }); // once slower (E.82 #6)
		expect(values(parts)).toEqual(new Array(10).fill(12));
	});
	it('are "at least" once, from the first missing step to the next poll', () => {
		const [into] = sumOf([often, seldom('b', 0, [18, 42])])?.series ?? [];
		expect(into?.sum.lacks).toEqual([{ start: T(18), end: T(42), ids: ['b'] }]);
	});
});

// One that reads `there` in the step at 20 minutes, of which only a share was measured.
const cut = (id: string, value: number, there: number, measured: number) => {
	const s = series('in_bps', value, NEVER);
	const points = s.points.map((p) => (p.t === iso(T(20)) ? { ...p, value: there } : p));
	return part(id, { ...s, points, partial_steps: [{ t: iso(T(20)), measured }] });
};

describe('a step that is longer than an outage', () => {
	const often = part('a', series('in_bps', 10, NEVER));

	it('counts an interface for the part in which it was measured, and says "at least"', () => {
		const [into] = sumOf([often, cut('b', 100, 100, 0.4)])?.series ?? [];
		expect(into?.points.slice(9, 12).map((p) => p.value)).toEqual([110, 50, 110]);
		expect(into?.sum.lacks).toEqual([{ start: T(20), end: T(22), ids: ['b'] }]);
		expect(into?.sum.measured.slice(9, 12)).toEqual([2, 1, 2]);
	});
	it('holds for the wider steps of the sum itself, by the empty points and by the gaps', () => {
		// A slow one makes steps of 6 minutes; the other is away for 2 of them.
		const slow = part('s', series('in_bps', 1, NEVER, { interval: 300 }));
		const away = part('b', series('in_bps', 90, [20, 22]));
		const [into] = sumOf([slow, away])?.series ?? [];
		expect(into?.points.slice(2, 5).map((p) => p.value)).toEqual([91, 61, 91]);
		expect(into?.sum.lacks).toEqual([{ start: T(18), end: T(24), ids: ['b'] }]);
		const gap = { kind: 'gap', start: iso(T(20)), end: iso(T(22)), text: '' } as const;
		const bare = series('in_bps', 90, [20, 22]);
		const marked = { ...bare, points: bare.points.filter((p) => p.value !== null), markers: [gap] };
		expect(values([slow, part('b', marked)])[3]).toBe(61);
	});
	it('keeps the reason of the API where none has a reading', () => {
		const text = 'the device does not report dropped packets';
		const none = series('in_discards', 1, [0, 60]);
		none.markers = [{ kind: 'gap', start: iso(START), end: iso(T(60)), text }];
		const sum = sumOf([part('a', series('in_errors', 1, NEVER), none)]);
		expect(splitDrops(sum as GraphView).noDrops).toBe(text);
	});
});

describe('a step in which every interface was away for a part', () => {
	const steps = (parts: Part[]) => values(parts).slice(9, 12);

	it('never has a false peak where circuits were away in turn, or one took over from another', () => {
		// Together they always carry 400. Each was away for 10 minutes of 60, and the others then had it all.
		const two = ['a', 'b'].map((id) => cut(id, 200, 240, 5 / 6));
		const four = ['a', 'b', 'c', 'd'].map((id) => cut(id, 100, 120, 5 / 6));
		const swap = [cut('a', 400, 400, 0.45), cut('b', 0, 400, 0.55)];
		for (const parts of [two, four, swap]) {
			expect(steps(parts).map((v) => Math.round(v ?? 0))).toEqual([400, 400, 400]);
			const { markers, sum } = sumOf(parts)?.series[0] ?? {};
			expect(sum?.lacks).toEqual([{ start: T(20), end: T(22), ids: parts.map(({ id }) => id) }]);
			expect(markers).toEqual([]);
			expect(sum?.measured.slice(9, 12)).toEqual([parts.length, 0, parts.length]);
		}
	});
	it('is "at least" a lower sum where a collector stood still inside one long step: nobody can tell the two apart', () => {
		const parts = ['a', 'b', 'c'].map((id) => cut(id, 100, 100, 0.4));
		expect(steps(parts)).toEqual([300, 120, 300]);
		expect(sumOf(parts)?.series[0]?.sum.lacks).toMatchObject([{ ids: ['a', 'b', 'c'] }]);
		// One alone is all of its sum: there is no other that may have had its traffic.
		expect(steps([cut('a', 100, 100, 0.4)])).toEqual([100, 100, 100]);
	});
});

describe('a step beside a gap of all', () => {
	it('has no false dip: every one of them lacks the same polls there', () => {
		// The collector stood still from 22 to 28 minutes, and for 4 of 5 polls of the step before or after it.
		for (const beside of [20, 28]) {
			const parts = ['a', 'b', 'c', 'd'].map((id) => {
				const s = series('in_bps', 100, [22, 28]);
				return part(id, { ...s, partial_steps: [{ t: iso(T(beside)), measured: 0.2 }] });
			});
			expect(new Set(values(parts))).toEqual(new Set([400, null]));
			expect(sumOf(parts)?.series[0]?.sum.lacks).toMatchObject([{ start: T(22), end: T(28), gap: true }]); // prettier-ignore
		}
		// One that came back later than the others lacks more of that step than they do.
		const late = ['a', 'b'].map((id, k) => {
			const s = series('in_bps', 100, [22, 28]);
			return part(id, { ...s, partial_steps: [{ t: iso(T(28)), measured: 0.8 - 0.6 * k }] });
		});
		expect(values(late)[14]).toBeCloseTo(125);
		expect(sumOf(late)?.series[0]?.sum.lacks.at(-1)).toMatchObject({ start: T(28), ids: ['b'] });
	});
	it('has no false dip while the poll of one of them is still to come in the newest step', () => {
		const back = ['a', 'b'].map((id, k) => {
			const s = series('in_bps', 100, [50, 56]);
			const points = s.points.slice(0, 30 - k);
			return part(id, { ...s, points, partial_steps: [{ t: iso(T(56)), measured: 0.2 }] });
		});
		expect(values(back).slice(-2)).toEqual([null, 200]);
	});
	it('has no false peak where one circuit takes over from another', () => {
		// The collector stood still from 22 to 28 minutes. These steps have 400 of each, for a part of them.
		const having = (id: string, away: [number, number], shares: Record<number, number>) => {
			const s = series('in_bps', 400, away);
			const parts = new Map(Object.entries(shares).map(([m, share]) => [iso(T(Number(m))), share]));
			const points = s.points.map((p) => (parts.has(p.t) ? { ...p, value: 400 } : p));
			return part(id, { ...s, points, partial_steps: [...parts].map(([t, measured]) => ({ t, measured })) }); // prettier-ignore
		};
		const before = [having('a', [20, 60], { 20: 0.4 }), having('b', [0, 28], { 20: 0.6 })];
		const after = [having('a', [22, 60], { 28: 0.4 }), having('b', [0, 28], { 28: 0.6 })];
		// The first one is back in the next step, and the second one goes.
		const back = [
			having('a', [22, 28], { 28: 0.4, 30: 0.3 }),
			having('b', [0, 60], { 28: 0.6, 30: 0.7 })
		];
		for (const swap of [before, after, back])
			expect(new Set(values(swap).map((v) => v && Math.round(v)))).toEqual(new Set([400, null]));
	});
});

describe('a slow interface over 8 days, which the API gives as single samples', () => {
	const HOURS = 8 * 24;
	const at = (hours: number) => T(hours * 60);
	// One of the sum, over 8 days.
	const long = (id: string, s: Series): Part => {
		const { view } = part(id, s);
		return { id, view: view && { ...view, window: { ...view.window, end: iso(at(HOURS)) } } };
	};
	const often = (id: string) =>
		long(id, series('in_bps', 10, NEVER, { step: 7200, end: HOURS * 60 }));
	// Polled each hour. A gap has one empty point, and none at the end; its marker has all of it.
	const hourly = (id: string, [from, to]: [number, number]) => {
		const all = series('in_bps', 1, NEVER, { step: 3600, interval: 3600, end: HOURS * 60 });
		const points = all.points.flatMap((p, h) => {
			if (h === from && to < HOURS) return [{ ...p, value: null, high: null }];
			return h >= from && h < to ? [] : [p];
		});
		const resolutions = all.resolutions.map((r) => ({ ...r, bucket_seconds: null }));
		const gap = { kind: 'gap', start: iso(at(from)), end: iso(at(to)), text: 'no data' } as const;
		return long(id, { ...all, points, resolutions, markers: [gap] });
	};

	it('leaves the others in the sum while it is down in the middle', () => {
		const parts = [often('a'), often('b'), hourly('c', [60, 108])];
		const [into] = sumOf(parts)?.series ?? [];
		expect(into?.points).toHaveLength(HOURS / 2);
		expect(values(parts).filter((v) => v === 20)).toHaveLength(24);
		expect(into?.sum.lacks).toEqual([{ start: at(60), end: at(108), ids: ['c'] }]);
	});
	it('leaves the others in the sum up to the end while it is down now', () => {
		const parts = [often('a'), often('b'), hourly('c', [142, HOURS])];
		const [into] = sumOf(parts)?.series ?? [];
		expect(into?.points).toHaveLength(HOURS / 2);
		expect(into?.sum.lacks).toEqual([{ start: at(142), end: at(HOURS), ids: ['c'] }]);
	});
	it('has a gap up to the end, or from the start, where every one is such an interface', () => {
		const now = sumOf([hourly('c', [142, HOURS]), hourly('d', [142, HOURS])])?.series[0];
		expect(now?.markers).toMatchObject([{ start: iso(at(142)), end: iso(at(HOURS)) }]);
		const later = sumOf([hourly('c', [0, 20]), hourly('d', [0, 20])])?.series[0];
		expect(later?.markers).toMatchObject([{ start: iso(at(0)), end: iso(at(20)) }]);
		expect(new Set(later?.points.map((p) => p.t)).size).toBe(HOURS);
	});
});
