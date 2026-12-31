/**
 * The section "Combined interfaces": its names, its figures, the use of what is left, the warning of a
 * port-channel, and the words of a port's states (RATE-004, RATE-008, UI-011, MPOS-008; Appendix E.80).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { GraphView, InterfaceListRow, Series, StateSegment } from '#lib/api/types.ts';
import { portStretches, stateWords } from '#lib/charts/port-states.ts';
import { fullestOf, newestFigure } from '#lib/charts/sum-figures.ts';
import type { Part } from '#lib/charts/sum-steps.ts';
import { useOfSum } from '#lib/charts/sum-use.ts';
import { sumOf, type SummedGraph } from '#lib/charts/sums.ts';
import { pageState } from '#lib/state/page-state.ts';
import { countedTwice, sumNames } from './sum-names.ts';
import { errorFigures, lackingIn, packetFigures, trafficFigures } from './sum-strip.ts';

const MINUTES = 10;
// The use of a sum comes from the sum that the page draws too.
const useOf = (parts: Part[]) => useOfSum(parts, sumOf(parts));
const at = (minute: number) => new Date(Date.UTC(2026, 11, 24, 10, minute)).toISOString();
const NOW = at(MINUTES);

/**
 * A series of one poll a minute.
 *
 * @param metric - Such as `in_bps`.
 * @param value - What each poll reads.
 * @param away - The minutes without a poll.
 * @returns The series.
 */
function series(metric: string, value: number | null, away: number[] = []): Series {
	const points = Array.from({ length: MINUTES }, (_, i) => {
		return { t: at(i), value: away.includes(i) ? null : value, flags: [] };
	});
	return { metric, label: metric, collector_id: 'e', position: 'east', points, gaps: 0, markers: [],
		resolutions: [], truncated: false, newest_at: null, interval_seconds: 60,
		unit: metric.endsWith('_discards') ? 'drop/s' : null }; // prettier-ignore
}

/**
 * One interface of a sum.
 *
 * @param id - Its ID.
 * @param all - Its series.
 * @param capacity - Its capacity in both directions; null for none.
 * @param base - The unit of its graph.
 * @returns The interface.
 */
function part(id: string, all: Series[], capacity: number | null = 1000, base = 'bit/s'): Part {
	const view: GraphView = { kind: 'traffic', subject_id: id, subject: id, available: true, reason: null,
		source: 'auto', series: all, window: { start: at(0), end: NOW, preset: null, timezone: 'UTC' },
		unit: { base, display: base, divisor: 1 }, truncated: false, notes: [], generated_at: NOW,
		references: capacity === null ? [] : [{ kind: 'capacity', value: capacity, label: '' }] }; // prettier-ignore
	return { id, view };
}

const traffic = (id: string, into: number, out: number, away: number[] = [], capacity: number | null = 1000) =>
	part(id, [series('in_bps', into, away), series('out_bps', out, away)], capacity); // prettier-ignore

/**
 * A row of the interface list.
 *
 * @param device - Its device.
 * @param name - The port.
 * @param circuit - Carrier and circuit ID.
 * @returns The row.
 */
function row(device: string, name: string, ...circuit: string[]): InterfaceListRow {
	const [carrier = null, carrier_circuit_id = null] = circuit;
	const ref = { interface_id: `${device}/${name}`, device_id: device, device, name, carrier, carrier_circuit_id }; // prettier-ignore
	return { ref } as InterfaceListRow;
}

describe('the names in a sum (E.80 #6)', () => {
	it('names a circuit where that says which one, and the port where two read the same', () => {
		const rows = [
			row('east-1', 'Gi1', 'ACME', 'ACME-7001'),
			row('east-2', 'Gi2', 'Globex'),
			row('west-1', 'Gi2', 'Globex'),
			row('west-2', 'Te1')
		];
		expect(sumNames(rows).map((n) => n.whole)).toEqual(['ACME ACME-7001', 'east-2 Gi2', 'west-1 Gi2', 'west-2 Te1']); // prettier-ignore
	});
	it('warns of a port-channel beside another port of its device, and of nothing else', () => {
		const channel = row('core', 'Port-channel1');
		expect(countedTwice([channel, row('core', 'Te1/0/1')])[0]).toMatch(/^core: Port-channel1 and Te1\/0\/1 may count/); // prettier-ignore
		expect(countedTwice([row('core', 'Po1'), row('core', 'Po1.100')])).toHaveLength(1);
		expect(countedTwice([channel, row('edge', 'Te1/0/1')])).toEqual([]);
		expect(countedTwice([channel, row('core', 'Port-channel2')])).toEqual([]);
		expect(countedTwice([row('core', 'POS1/0'), row('core', 'Te1/0/1')])).toEqual([]);
	});
});

describe('the use of a sum (RATE-008, E.80 #3)', () => {
	const values = (parts: Part[]) => useOf(parts)?.series[0]?.points.map((p) => p.value) ?? [];
	it('is the use of what is left while an interface is down', () => {
		const use = values([traffic('a', 600, 1), traffic('b', 200, 1, [4, 5], 3000)]);
		expect(use[0]).toBeCloseTo(20); // 800 of 4000
		expect(use[4]).toBeCloseTo(60); // 600 of the 1000 that are left
		expect(use[6]).toBeCloseTo(20);
	});
	it('has a gap where none was measured, and never a 0', () => {
		expect(values([traffic('a', 600, 1, [4]), traffic('b', 200, 1, [4])])[4]).toBeNull();
	});
	it('leaves the traffic of one without a capacity out, and names it', () => {
		const parts = [traffic('a', 600, 1), traffic('b', 900, 1, [], null)];
		expect(new Set(values(parts))).toEqual(new Set([60]));
		expect(useOf(parts)?.noCapacity).toEqual(['b']);
		expect(useOf([traffic('b', 9, 1, [], null)])).toMatchObject({
			available: false,
			series: []
		});
	});
});

describe('the figures of a sum (E.80 #2)', () => {
	const parts = [traffic('a', 600, 50), traffic('b', 200, 100, [8, 9])];
	const sum = sumOf(parts) as SummedGraph;
	it('says "at least" and how many, while the newest step lacks an interface', () => {
		expect(newestFigure(sum, ['in_bps'], 'UTC').reading.text).toBe('at least 600 bit/s (1 of 2)');
		const use = useOf(parts) as SummedGraph;
		expect(newestFigure(use, ['in_bps', 'out_bps'], 'UTC').reading.text).toBe('60.0 / 5.00 % (1 of 2)'); // prettier-ignore
	});
	it('counts one that was never measured, and does not say "at least" for it', () => {
		const never = sumOf([traffic('a', 600, 50), traffic('b', 0, 0, [...Array(MINUTES).keys()])]);
		expect(newestFigure(never as SummedGraph, ['in_bps'], 'UTC').reading.text).toBe('600 bit/s (1 of 2)'); // prettier-ignore
	});
	it('takes the unit of the newest value, not of the highest one', () => {
		const falling = sumOf([traffic('a', 70e6, 5e6)]) as SummedGraph;
		falling.unit = { base: 'bit/s', display: 'Gbit/s', divisor: 1e9 };
		expect(newestFigure(falling, ['in_bps', 'out_bps'], 'UTC').reading.text).toBe('70.0 / 5.00 Mbit/s'); // prettier-ignore
	});
	it('says "in part" where every interface lacks a part of the newest step (E.78 #2)', () => {
		const half = [traffic('a', 300, 50), traffic('b', 100, 50)];
		const partial = [{ t: at(MINUTES - 1), measured: 0.5 }];
		for (const s of half.flatMap(({ view }) => view?.series ?? []))
			if (s.metric === 'in_bps') s.partial_steps = partial;
		const both = sumOf(half) as SummedGraph;
		expect(newestFigure(both, ['in_bps'], 'UTC').reading.text).toBe('at least 200 bit/s (in part)');
		// Two directions have the words of the one that lacks more.
		expect(newestFigure(both, ['out_bps', 'in_bps'], 'UTC').reading.text).toBe('at least 100 / 200 bit/s (in part)'); // prettier-ignore
	});
	it('gives an old value its time, and none where nothing was measured', () => {
		const old = sumOf([traffic('a', 600, 50, [6, 7, 8, 9])]) as SummedGraph;
		expect(newestFigure(old, ['in_bps'], 'UTC')).toMatchObject({ note: 'at 10:05' }); // prettier-ignore
		expect(newestFigure(old, ['in_pps'], 'UTC').reading).toMatchObject({ text: '—', value: null });
	});
});

describe('the fullest interface of a sum (E.80 #2)', () => {
	const parts = [traffic('a', 600, 50), traffic('b', 200, 100, [8, 9])];
	it('names the fullest of those that were measured last, not one that is down now', () => {
		expect(fullestOf(parts, 'UTC')).toEqual({ id: 'a', metric: 'in_bps', percent: 60, time: '' });
		expect(fullestOf([traffic('a', 600, 50), traffic('b', 990, 1, [9])], 'UTC')?.id).toBe('a');
		expect(fullestOf([traffic('a', 6, 5, [], null)], 'UTC')).toBeNull();
	});
	it('takes the mean of one that is just back, and does not count its missing polls as 0', () => {
		const back = traffic('a', 900, 50);
		for (const s of back.view?.series ?? [])
			s.partial_steps = [{ t: at(MINUTES - 1), measured: 0.2 }];
		const fullest = fullestOf([back, traffic('b', 300, 1)], 'UTC');
		expect(fullest).toMatchObject({ id: 'a', metric: 'in_bps', time: '' });
		expect(fullest?.percent).toBeCloseTo(90);
	});
	it('says in the strip why a figure is missing', () => {
		const state = pageState<GraphView[]>({ data: undefined, error: null, isPending: true, dataUpdatedAt: 0 }); // prettier-ignore
		const waiting = trafficFigures({ sum: null, use: null, fullest: null, state }, String, 'UTC');
		expect(waiting.map((f) => f.reading.reason)).toEqual(new Array(4).fill('loading'));
		const ready = pageState({ data: [] as GraphView[], error: null, isPending: false, dataUpdatedAt: 0 }); // prettier-ignore
		const [sum, fullest] = [sumOf(parts), fullestOf(parts, 'UTC')];
		const [into, , , most] = trafficFigures({ sum, use: useOf(parts), fullest, state: ready }, () => 'ACME-7001', 'UTC'); // prettier-ignore
		expect(into?.reading.text).toBe('at least 600 bit/s (1 of 2)');
		expect(most).toMatchObject({ reading: { text: '60.0%' }, note: 'ACME-7001, inbound' });
		expect(packetFigures({ sum: null, state: ready }, 'UTC')[0]?.reading.reason).toBe('nothing is ticked'); // prettier-ignore
	});
});

describe('the age of the figures (UI-015, E.80 #2)', () => {
	it('gives every figure the time of an old value, the fullest one too', () => {
		const silent = [traffic('a', 600, 50, [6, 7, 8, 9]), traffic('b', 200, 100, [6, 7, 8, 9])];
		const state = pageState({ data: [] as GraphView[], error: null, isPending: false, dataUpdatedAt: 0 }); // prettier-ignore
		const all = { sum: sumOf(silent), use: useOf(silent), fullest: fullestOf(silent, 'UTC'), state }; // prettier-ignore
		expect(trafficFigures(all, String, 'UTC').map((f) => f.note)).toEqual(['at 10:05', 'at 10:05', 'at 10:05', 'a, inbound at 10:05']); // prettier-ignore
	});
	it('gives the figures of an old answer its time, once a refresh failed', () => {
		const state = pageState({ data: [] as GraphView[], error: new Error('busy'), isPending: true, dataUpdatedAt: 0 }); // prettier-ignore
		const parts = [traffic('a', 600, 50), traffic('b', 200, 100)];
		const all = {
			sum: sumOf(parts),
			use: useOf(parts),
			fullest: fullestOf(parts, 'UTC'),
			state
		};
		const figures = trafficFigures(all, String, 'UTC');
		expect(figures.map((f) => f.note)).toEqual(['at 10:10', 'at 10:10', 'at 10:10', 'a, inbound at 10:10']); // prettier-ignore
		expect(figures.every((f) => f.reading.stale)).toBe(true);
	});
});

describe('the lines above the graphs of a sum (E.80 #8)', () => {
	const errors = (id: string, drops: number | null, out = drops) =>
		part(id, [series('in_errors', 1), series('out_errors', 0), series('in_discards', drops), series('out_discards', out)], null, 'error/s'); // prettier-ignore
	it('names one whose drops nobody counts, and keeps its errors in the sum', () => {
		const all = sumOf([errors('a', 4), errors('b', null)]) as SummedGraph;
		const state = pageState({ data: [] as GraphView[], error: null, isPending: false, dataUpdatedAt: 0 }); // prettier-ignore
		expect(errorFigures({ sum: all, state }, 'UTC').map((f) => f.reading.text)).toEqual(['2.00 / 0 error/s', '4.00 / 4.00 drop/s (1 of 2)']); // prettier-ignore
		const { told, apart } = lackingIn(all.series);
		expect(apart).toEqual([{ words: 'No count of drops, so not in their sum', ids: ['b'] }]);
		expect(told.map((s) => [s.metric, s.sum.never])).toEqual([['in_errors', []], ['out_errors', []]]); // prettier-ignore
		// Nobody counts drops: the graph of the errors says so itself.
		expect(lackingIn(sumOf([errors('a', null), errors('b', null)])?.series ?? []).apart).toEqual([]); // prettier-ignore
	});
	it('tells one whose drops are counted in one direction from one without any count of them (E.57 #3)', () => {
		const one = 'No count of drops in one direction, so not in that sum';
		const apart = (...parts: Part[]) => lackingIn(sumOf(parts)?.series ?? []).apart;
		expect(apart(errors('a', 4), errors('b', null, 2))).toEqual([{ words: one, ids: ['b'] }]);
		expect(apart(errors('a', 4), errors('b', null, 2), errors('c', null))).toEqual([
			{ words: 'No count of drops, so not in their sum', ids: ['c'] },
			{ words: one, ids: ['b'] }
		]);
	});
	it('names the graph that lacks an interface, and "not measured" only one that every graph lacks', () => {
		const packets = (id: string, value: number | null) =>
			part(id, [series('in_pps', value), series('out_pps', value)], null, 'pkt/s');
		const none = [...Array(MINUTES).keys()];
		const rate = sumOf([traffic('a', 600, 50), traffic('b', 200, 1), traffic('c', 0, 0, none)]);
		const count = sumOf([packets('a', 5), packets('b', null), packets('c', null)]);
		const { told, apart } = lackingIn([rate, count].flatMap((one) => one?.series ?? []));
		expect(apart).toEqual([{ words: 'No count of packets, so not in their sum', ids: ['b'] }]);
		expect(told.map((s) => s.sum.never)).toEqual(new Array(4).fill(['c']));
		// Those that a sum can have: a and b carry traffic, and a alone counts packets.
		expect(told.map((s) => s.sum.of - s.sum.never.length)).toEqual([2, 2, 1, 1]);
	});
});

describe('the states of a port in one strip (E.80 #5)', () => {
	const segment = (from: number, to: number, admin: string | null, oper: string | null) =>
		({ start: at(from), end: at(to), admin, oper, samples: oper ? 1 : 0 }) as StateSegment;
	const words = (segments: StateSegment[], live = true, long = false, cut = false) => {
		const page = { zone: 'UTC', end: Date.parse(NOW) / 1000, live, long, cut };
		return stateWords(portStretches(segments, cut), page);
	};
	it('says when it was down, and since when it is', () => {
		const down = [segment(0, 3, 'up', 'up'), segment(3, 5, 'up', 'down'), segment(5, 6, 'up', 'lower-layer-down')]; // prettier-ignore
		expect(portStretches(down)).toHaveLength(2);
		expect(words([...down, segment(6, 10, 'up', 'up')])).toBe('down 10:03 to 10:06');
		expect(words(down)).toBe('down since 10:03');
		expect(words(down, false)).toBe('down 10:03 to 10:06');
	});
	it('tells a port that a person shut from one that lost its link, and silence from both', () => {
		expect(words([segment(0, 10, 'up', 'up')])).toBe('up');
		expect(words([segment(0, 10, 'down', 'down')])).toBe('admin down since 10:00');
		expect(words([segment(0, 10, null, null)])).toBe('no data');
		expect(words([])).toBe('no data');
		expect(words([segment(0, 4, null, null), segment(4, 10, 'up', 'up')])).toBe('no data 10:00 to 10:04'); // prettier-ignore
	});
	it('has the rule of every list (E.56): a port under test is shut, one that is not there is down', () => {
		expect(words([segment(0, 10, 'up', 'not-present')])).toBe('down since 10:00');
		expect(words([segment(0, 10, 'testing', 'up')])).toBe('admin down since 10:00');
		expect(words([segment(0, 10, null, 'up')])).toBe('no data');
	});
	it('says how much of the window it knows: 7 days at most, and what one answer holds', () => {
		const up = segment(0, 6, 'up', 'up');
		expect(words([up], true, true)).toBe('last 7 days: up');
		// The 7 days before the end of a window of the past are not the last ones before today.
		expect(words([up], false, true)).toBe('last 7 days of the window: up');
		// The API left out the newest samples, so the silence at the end is not that of the port.
		const cut = [up, segment(6, 10, null, null)];
		expect(words(cut)).toBe('no data since 10:06');
		expect(words(cut, true, false, true)).toBe('up, read to 10:06 only');
		expect(words([segment(0, 6, 'up', 'down'), cut[1] as StateSegment], true, false, true)).toBe('down 10:00 to 10:06, read to 10:06 only'); // prettier-ignore
	});
});
