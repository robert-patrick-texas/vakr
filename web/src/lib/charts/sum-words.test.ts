/**
 * What a graph, its key and the lines above it say of a sum that lacks an interface, and the use of
 * several interfaces (Appendix E.78; RATE-004, RATE-008, UI-010, SNMP-006).
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { GraphView, Series, TimelineView } from '#lib/api/types.ts';
import { isHere, lackWords, lackingOf, reasonsOf, slackOf, type Clock } from './lack-words.ts';
import { newestText } from './newest.ts';
import type { Palette } from './palette.ts';
import { epoch } from './series.ts';
import type { Part } from './sum-steps.ts';
import { useOfSum } from './sum-use.ts';
import { hatchHook, hatchedOf, hatchWords, sumIn, sumText } from './sum-words.ts';
import { sumOf } from './sums.ts';

const at = (minute: number) => new Date(Date.parse('2026-12-31T20:00:00Z') + minute * 60_000).toISOString(); // prettier-ignore
const T = (minute: number) => epoch(at(minute));
const MBIT = { base: 'bit/s', display: 'Mbit/s', divisor: 1e6 };

/**
 * An interface that is polled each minute.
 *
 * @param id - Its ID.
 * @param into - What each poll reads, in Mbit/s; null where it was not measured.
 * @param capacity - In Mbit/s; 0 where none is known.
 * @returns The interface.
 */
function part(id: string, into: (number | null)[], capacity = 100): Part {
	const points = into.map((v, i) => ({ t: at(i), value: v === null ? null : v * 1e6, flags: [] }));
	const last = into.findLastIndex((v) => v !== null);
	const series: Series = { metric: 'in_bps', label: 'In', collector_id: 'e', position: 'east', points, gaps: 0,
		resolutions: [{ source: 'native', start: at(0), end: at(6), bucket_seconds: 60 }], markers: [],
		truncated: false, newest_at: last < 0 ? null : at(last), interval_seconds: 60 }; // prettier-ignore
	const view: GraphView = { kind: 'traffic', subject_id: id, subject: id, available: true, reason: null,
		window: { start: at(0), end: at(6), preset: null, timezone: 'UTC' }, source: 'auto', unit: MBIT,
		references: capacity ? [{ kind: 'capacity', value: capacity * 1e6, label: 'c' }] : [],
		truncated: false, series: [series], generated_at: at(6), notes: [] }; // prettier-ignore
	return { id, view };
}

const FULL = [10, 10, 10, 10, 10, 10];
const DOWN = [10, 10, null, null, 10, 10];
const three = [part('a', FULL), part('b', FULL), part('c', FULL)];
const silent = part(
	's',
	FULL.map(() => null)
);
const inOf = (parts: Part[]) => sumOf(parts)?.series[0] as Series;

describe('the words of a sum', () => {
	it('say "at least", and how many of all are in it, while one is missing', () => {
		const s = inOf([...three, part('d', DOWN)]);
		expect(sumText(sumIn(s), T(1), '40 Mbit/s')).toBe('40 Mbit/s');
		expect(sumText(sumIn(s), T(2), '30 Mbit/s')).toBe('at least 30 Mbit/s (3 of 4)');
		expect(sumText(sumIn(s), T(4), '40 Mbit/s')).toBe('40 Mbit/s');
	});
	it('say how many are in it, and not "at least", where one has no reading at all', () => {
		const s = inOf([...three, silent]);
		expect(sumText(sumIn(s), T(2), '30 Mbit/s')).toBe('30 Mbit/s (3 of 4)');
		expect(hatchedOf([s])).toEqual([]);
	});
	it('are those of the value alone for one interface, and in a gap', () => {
		const [series] = part('a', FULL).view?.series ?? [];
		expect(sumText(sumIn(series as Series), T(2), '10 Mbit/s')).toBe('10 Mbit/s');
		expect(sumText(sumIn(inOf([part('a', DOWN), part('b', DOWN)])), T(2), '—')).toBe('—');
	});
	it('say "in part" where every one was away for a part of the step, and hatch it', () => {
		const parts = ['a', 'b'].map((id) => part(id, FULL));
		for (const { view } of parts)
			for (const s of view?.series ?? []) s.partial_steps = [{ t: at(2), measured: 0.8 }];
		const s = inOf(parts);
		expect(sumText(sumIn(s), T(2), '16 Mbit/s')).toBe('at least 16 Mbit/s (in part)');
		expect(hatchedOf([s])).toEqual([{ start: T(2), end: T(3), says: 'at least (in part)' }]);
		const use = useOfSum(parts, sumOf(parts))?.series ?? [];
		expect(use[0]?.points[2]?.value).toBeCloseTo(10);
		expect(sumText(sumIn(use[0] as Series), T(2), '10 %')).toBe('10 % (in part)');
	});
	it('are on the newest value too, which stays the current one', () => {
		const s = inOf([...three, part('d', [10, 10, 10, null, null, null])]);
		expect(newestText(s, MBIT, at(6), 'UTC')).toBe('at least 30.0 Mbit/s (3 of 4)');
		expect(newestText(s, MBIT, at(9), 'UTC')).toBe('at least 30.0 Mbit/s (3 of 4) at 20:05');
	});
});

describe('the hatch', () => {
	afterEach(() => vi.unstubAllGlobals());

	it('stands once where both directions lack one, and never over a gap of all', () => {
		const s = inOf([part('a', [1, 1, null, null, 1, 1]), part('b', [1, null, null, 1, 1, 1])]);
		const some = [
			{ start: T(1), end: T(2), says: 'at least (1 of 2)' },
			{ start: T(3), end: T(4), says: 'at least (1 of 2)' }
		];
		expect(hatchedOf([s, s])).toEqual(some);
		expect(hatchedOf([s], (ids) => ids.join())).toMatchObject([{ says: 'b' }, { says: 'a' }]);
		expect(hatchedOf(part('a', DOWN).view?.series ?? [])).toEqual([]);
	});
	it('stays inside the plot, and has its words only where they have the room', () => {
		vi.stubGlobal('devicePixelRatio', 1);
		vi.stubGlobal('getComputedStyle', () => ({ fontFamily: 'x', backgroundColor: '#ffffff' }));
		const [rects, words]: [number[][], string[]] = [[], []];
		const nothing = () => undefined;
		const ctx = { save: nothing, restore: nothing, beginPath: nothing, clip: nothing, moveTo: nothing,
			lineTo: nothing, stroke: nothing, fillRect: nothing, measureText: () => ({ width: 60 }),
			rect: (...r: number[]) => rects.push(r), fillText: (text: string) => words.push(text) }; // prettier-ignore
		const u = { ctx, root: {}, bbox: { left: 50, top: 0, width: 200, height: 90 }, valToPos: (v: number) => v }; // prettier-ignore
		const stretches = [
			{ start: 20, end: 150, says: 'wide' },
			{ start: 160, end: 180, says: 'narrow' },
			{ start: 10, end: 40, says: 'before the plot' }
		];
		const palette = { muted: '#808080', words: '#000000' } as Palette;
		hatchHook(stretches, palette)(u as unknown as uPlot);
		expect(rects).toEqual([[50, 0, 100, 90], [160, 0, 20, 90]]); // prettier-ignore
		expect(words).toEqual([]);
		// The words come after the lines of the graph, or a line would run through them.
		hatchWords(stretches, palette)(u as unknown as uPlot);
		expect(words).toEqual(['wide']);
	});
});

const segment = (from: number, to: number, oper: string | null, admin = 'up') => ({
	...{ start: at(from), end: at(to), admin: oper && admin, oper },
	samples: oper === 'up' ? to - from : 0
});

const page: Clock = { zone: 'UTC', end: T(120), live: true, newest: T(118), here: false };
const say = (from: number, to: number, segments: TimelineView['segments'], clock = page, slack = 180) =>
	lackWords('ACME-7001', reasonsOf([T(from), T(to)], segments, slack), clock); // prettier-ignore

describe('which one is missing, when, and why', () => {
	it('takes the stretches of all sums together, one after the other', () => {
		const lacks = [
			{ start: 50, end: 60, ids: ['b'] },
			{ start: 10, end: 20, ids: ['a'] },
			{ start: 20, end: 30, ids: ['a', 'b'] }
		];
		expect(lackingOf(lacks)).toEqual(new Map([['a', [[10, 30]]], ['b', [[20, 30], [50, 60]]]])); // prettier-ignore
	});
	it('has the state of the port as the reason, also where the two begin some polls apart', () => {
		const down = [
			segment(0, 21, 'up'),
			segment(21, 69, 'lower-layer-down'),
			segment(69, 120, 'up')
		];
		expect(say(20, 70, down)).toBe('ACME-7001 was down 20:21 to 21:09');
		// A step of an hour, two hours of them: the timeline knows the minutes.
		expect(say(0, 120, down, { ...page, newest: T(120) }, 3720)).toBe('ACME-7001 was down 20:21 to 21:09'); // prettier-ignore
	});
	it('tells a port that a person shut, and gives no reason that nobody knows', () => {
		expect(say(20, 70, [segment(20, 70, 'down', 'down')])).toBe('ACME-7001 was admin down 20:20 to 21:10'); // prettier-ignore
		expect(say(20, 70, [segment(20, 70, 'unknown')])).toBe('ACME-7001 not measured 20:20 to 21:10'); // prettier-ignore
		expect(say(20, 70, [segment(20, 70, 'not-present')])).toBe('ACME-7001 was down 20:20 to 21:10'); // prettier-ignore
	});
	it('says "not measured" where nothing says why: no state, a port that is up, no answer', () => {
		for (const segments of [[], [segment(0, 120, 'up')], [segment(20, 70, null)]])
			expect(say(20, 70, segments)).toBe('ACME-7001 not measured 20:20 to 21:10');
	});
	it('gives the port no blame for the part in which nobody read it', () => {
		const half = [segment(0, 20, 'up'), segment(20, 40, 'down'), segment(40, 70, null)];
		expect(say(20, 70, half)).toBe(
			'ACME-7001 was down 20:20 to 20:40, not measured 20:40 to 21:10'
		);
	});
	it('gives a change the step of the graph and two polls', () => {
		const [sum] = sumOf(three)?.series ?? [];
		expect(sum && slackOf(sum)).toBe(180);
	});
});

describe('the time of a missing one', () => {
	it('says "since" for what lasts, and only in a window that ends now', () => {
		const down = [segment(80, 120, 'down')];
		expect(say(80, 119, down)).toBe('ACME-7001 down since 21:20');
		expect(say(80, 120, [])).toBe('ACME-7001 not measured since 21:20');
		expect(say(80, 120, down, { ...page, live: false })).toBe('ACME-7001 was down 21:20 to 22:00');
	});
	it('does not say "since" for one that is back, whatever the length of a step', () => {
		const back = [segment(0, 100, 'up'), segment(100, 117, 'down'), segment(117, 120, 'up')];
		expect(say(100, 117, back)).toBe('ACME-7001 was down 21:40 to 21:57');
		// It is back in the newest step, which lacks it for a part.
		expect(say(60, 120, back, { ...page, newest: T(60) }, 3720)).toBe('ACME-7001 was down 21:40 to 21:57'); // prettier-ignore
	});
	it('does not say "since" without a reason for one that has a reading in the newest step', () => {
		// Silent from 40 to 3 minutes ago, in steps of 10 minutes: the newest step has it for a part.
		const steps = { ...page, newest: T(110), here: true };
		expect(say(80, 120, [], steps, 600)).toBe('ACME-7001 not measured 21:20 to 22:00');
		expect(say(80, 120, [], { ...steps, here: false }, 600)).toBe('ACME-7001 not measured since 21:20'); // prettier-ignore
		// The timeline proves that a port is down, whatever a step has.
		expect(say(80, 120, [segment(80, 120, 'down')], steps, 600)).toBe('ACME-7001 down since 21:20'); // prettier-ignore
	});
	it('knows which one is back: in every sum that has it', () => {
		const back = part('b', FULL);
		for (const s of back.view?.series ?? []) s.partial_steps = [{ t: at(5), measured: 0.2 }];
		const away = part('d', [10, 10, 10, 10, 10, null]);
		const sums = sumOf([part('a', FULL), back, away, silent])?.series ?? [];
		expect(sums[0]?.sum.lacks.at(-1)?.ids).toEqual(['b', 'd']);
		expect(['a', 'b', 'd'].map((id) => isHere(sums, id))).toEqual([true, true, false]);
		const drops = sumOf([part('a', FULL), part('b', DOWN), silent])?.series ?? [];
		expect(isHere([...sums, ...drops], 'b')).toBe(true);
		const none = sumOf([part('a', FULL), part('b', [10, 10, 10, 10, 10, null])])?.series ?? [];
		expect(isHere([...sums, ...none], 'b')).toBe(false);
	});
	it('names an outage that is known before a longer stretch without a reason', () => {
		// Over 7 days a step is an hour, so a gap of half an hour looks longer than an outage of 50 minutes.
		const known = [segment(0, 12, 'up'), segment(12, 62, 'down'), segment(62, 239, 'up')];
		const all = [reasonsOf([T(0), T(70)], known, 720), reasonsOf([T(100), T(160)], [], 720), reasonsOf([T(170), T(230)], [], 720)]; // prettier-ignore
		expect(lackWords('x', all.flat(), { ...page, end: T(239), newest: T(238) })).toBe(
			'x was down 20:12 to 21:02, not measured 21:40 to 22:40 and 1 more'
		);
	});
	it('names the two longest, and counts the others', () => {
		const reasons = [[0, 1], [10, 30], [40, 45], [50, 80]].flatMap(([a = 0, b = 0]) => reasonsOf([T(a), T(b)], [], 0)); // prettier-ignore
		expect(lackWords('x', reasons, page)).toBe(
			'x not measured 20:10 to 20:30, 20:50 to 21:20 and 2 more'
		);
	});
});

describe('the use of several interfaces (RATE-008)', () => {
	const useOf = (parts: Part[]) => useOfSum(parts, sumOf(parts));
	const use = (parts: Part[]) => useOf(parts)?.series[0]?.points.map((p) => p.value);

	it('is the traffic over the capacity of those that were measured', () => {
		const parts = [part('a', [50, 50, 50], 100), part('b', [100, null, 100], 400)];
		expect(use(parts)).toEqual([30, 50, 30]);
		const view = useOf(parts);
		expect(view).toMatchObject({
			...{ kind: 'utilization', available: true, noCapacity: [], unit: { display: '%' } },
			references: [{ value: 100 }]
		});
		const [s] = view?.series ?? [];
		// The use of what is left is no "at least": the one that is missing may have been idle.
		expect(s && sumText(sumIn(s), T(1), '50%')).toBe('50% (1 of 2)');
		expect(s && hatchedOf([s])).toMatchObject([{ says: '1 of 2' }]);
	});
	it('takes the capacity for as long as the traffic, where a step was measured in part', () => {
		const b = part('b', [100, 100], 400);
		const [s] = b.view?.series ?? [];
		if (s) s.partial_steps = [{ t: at(1), measured: 0.5 }];
		// 50 of 100 all the time, and 100 of 400 for half of it.
		expect(use([part('a', [50, 50], 100), b])).toEqual([30, (100 * 100) / 300]);
	});
	it('leaves out one without a capacity, and names it', () => {
		const parts = [part('a', [50, 50], 100), part('b', [50, 50], 0), silent];
		expect(use(parts)).toEqual([50, 50]);
		const view = useOf(parts);
		expect(view?.noCapacity).toEqual(['b']);
		expect(view?.series[0]?.sum).toMatchObject({ of: 3, never: ['s', 'b'] });
	});
	it('says why there is none where no capacity is known, and while no answer is there', () => {
		const none = useOf([part('a', [50], 0)]);
		expect(none).toMatchObject({ available: false, series: [], noCapacity: ['a'] });
		expect(none?.reason).toContain('capacity');
		expect(useOf([{ id: 'a', view: undefined }])).toBeNull();
	});
});
