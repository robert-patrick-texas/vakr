/**
 * The section "Combined interfaces": its names, its figures, the use of what is left, the warning of a
 * port-channel, and the words of a port's states (RATE-004, RATE-008, UI-011, MPOS-008; Appendix E.80).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { GraphView, InterfaceListRow, Series, StateSegment } from '#lib/api/types.ts';
import { portStretches, portWords } from '#lib/charts/port-states.ts';
import { fullestOf, newestFigure } from '#lib/charts/sum-figures.ts';
import type { Part } from '#lib/charts/sum-steps.ts';
import { useOfSum } from '#lib/charts/sum-use.ts';
import { sumOf, type SummedGraph } from '#lib/charts/sums.ts';
import { pageState } from '#lib/state/page-state.ts';
import { countedTwice, sumNames } from './sum-names.ts';
import { errorFigures, packetFigures, trafficFigures, uncounted } from './sum-strip.ts';

const MINUTES = 10;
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
	const values = (parts: Part[]) => useOfSum(parts)?.series[0]?.points.map((p) => p.value) ?? [];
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
		expect(useOfSum(parts)?.noCapacity).toEqual(['b']);
		expect(useOfSum([traffic('b', 9, 1, [], null)])).toMatchObject({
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
		const use = useOfSum(parts) as SummedGraph;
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
	it('gives an old value its time, and none where nothing was measured', () => {
		const old = sumOf([traffic('a', 600, 50, [6, 7, 8, 9])]) as SummedGraph;
		expect(newestFigure(old, ['in_bps'], 'UTC')).toMatchObject({ note: 'at 10:05' }); // prettier-ignore
		expect(newestFigure(old, ['in_pps'], 'UTC').reading).toMatchObject({ text: '—', value: null });
	});
	it('names the fullest of those that were measured last, not one that is down now', () => {
		expect(fullestOf(parts)).toEqual({ id: 'a', metric: 'in_bps', percent: 60 });
		expect(fullestOf([traffic('a', 600, 50), traffic('b', 990, 1, [9])])?.id).toBe('a');
		expect(fullestOf([traffic('a', 6, 5, [], null)])).toBeNull();
	});
	it('says in the strip why a figure is missing', () => {
		const state = pageState<GraphView[]>({ data: undefined, error: null, isPending: true, dataUpdatedAt: 0 }); // prettier-ignore
		const waiting = trafficFigures({ sum: null, use: null, fullest: null, state }, String, 'UTC');
		expect(waiting.map((f) => f.reading.reason)).toEqual(new Array(4).fill('loading'));
		const ready = pageState({ data: [] as GraphView[], error: null, isPending: false, dataUpdatedAt: 0 }); // prettier-ignore
		const fullest = fullestOf(parts);
		const [into, , , most] = trafficFigures({ sum, use: useOfSum(parts), fullest, state: ready }, () => 'ACME-7001', 'UTC'); // prettier-ignore
		expect(into?.reading.text).toBe('at least 600 bit/s (1 of 2)');
		expect(most).toMatchObject({ reading: { text: '60.0%' }, note: 'ACME-7001, inbound' });
		expect(packetFigures({ sum: null, state: ready }, 'UTC')[0]?.reading.reason).toBe('nothing is ticked'); // prettier-ignore
	});
	it('names one whose drops nobody counts, and keeps its errors in the sum', () => {
		const errors = (id: string, drops: number | null) =>
			part(id, [series('in_errors', 1), series('out_errors', 0), series('in_discards', drops), series('out_discards', drops)], null, 'error/s'); // prettier-ignore
		const all = sumOf([errors('a', 4), errors('b', null)]) as SummedGraph;
		const state = pageState({ data: [] as GraphView[], error: null, isPending: false, dataUpdatedAt: 0 }); // prettier-ignore
		expect(errorFigures({ sum: all, state }, 'UTC').map((f) => f.reading.text)).toEqual(['2.00 / 0 error/s', '4.00 / 4.00 drop/s (1 of 2)']); // prettier-ignore
		expect(uncounted(all)).toEqual(['b']);
		expect(uncounted(null)).toEqual([]);
	});
});

describe('the states of a port in one strip (E.80 #5)', () => {
	const segment = (from: number, to: number, admin: string | null, oper: string | null) =>
		({ start: at(from), end: at(to), admin, oper, samples: oper ? 1 : 0 }) as StateSegment;
	const words = (segments: StateSegment[], live = true) =>
		portWords(portStretches(segments), 'UTC', Date.parse(NOW) / 1000, live);
	it('says when it was down, and since when it is', () => {
		const down = [segment(0, 3, 'up', 'up'), segment(3, 5, 'up', 'down'), segment(5, 6, 'up', 'lower-layer-down')]; // prettier-ignore
		expect(portStretches(down)).toHaveLength(2);
		expect(words([...down, segment(6, 10, 'up', 'up')])).toBe('down 10:03 to 10:06');
		expect(words(down)).toBe('down since 10:03');
		expect(words(down, false)).toBe('down 10:03 to 10:06');
	});
	it('tells a port that a person shut from one that lost its link, and silence from both', () => {
		expect(words([segment(0, 10, 'up', 'up')])).toBe('up');
		expect(words([segment(0, 10, 'down', 'down')])).toBe('shut by a person since 10:00');
		expect(words([segment(0, 10, null, null)])).toBe('no data');
		expect(words([])).toBe('no data');
		expect(words([segment(0, 4, null, null), segment(4, 10, 'up', 'up')])).toBe('no data 10:00 to 10:04'); // prettier-ignore
	});
});
