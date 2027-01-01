/**
 * A sum of interfaces that two collectors read: each one counts once (MPOS-008, MPOS-T10; Appendix E.87 #5).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { Series } from '#lib/api/types.ts';
import type { Part } from './sum-steps.ts';
import { sumOf } from './sums.ts';
import { iso, part, series, T } from './testkit.ts';

const NEVER: [number, number] = [0, 0];
const values = (parts: Part[]) => sumOf(parts)?.series[0]?.points.map((p) => p.value) ?? [];

const of = (who: string, s: Series): Series => ({
	...s,
	collector_id: who,
	position: who,
	label: `Inbound (${who})`
});
/**
 * Keep what a collector has of an interface that it read for a part of the window.
 *
 * @param who - The collector.
 * @param value - What each poll reads.
 * @param from - The first minute.
 * @param to - The minute after the last one.
 * @returns Its series.
 */
const between = (who: string, value: number, from: number, to: number) => {
	const whole = of(who, series('in_bps', value, NEVER));
	return {
		...whole,
		points: whole.points.filter((p) => p.t >= iso(T(from)) && p.t < iso(T(to)))
	};
};
const east = part('a', of('east', series('in_bps', 100, NEVER)));

describe('interfaces of two collectors (MPOS-T10)', () => {
	it('count once each, and the label names both collectors', () => {
		const parts = [east, part('b', of('west', series('in_bps', 7, NEVER)))];
		const [into] = sumOf(parts)?.series ?? [];
		expect(new Set(values(parts))).toEqual(new Set([107]));
		expect(into).toMatchObject({ label: 'Inbound (east and west)', position: 'east and west' });
		expect(into?.sum).toMatchObject({ of: 2, never: [], lacks: [] });
	});
	it('never count twice where both collectors read one interface at the same time', () => {
		const both = part(
			'b',
			of('west', series('in_bps', 7, NEVER)),
			of('east', series('in_bps', 8, NEVER))
		);
		expect(new Set(values([both]))).toEqual(new Set([7]));
		expect(sumOf([both])?.series).toHaveLength(1);
		expect(sumOf([both])?.series[0]?.label).toBe('Inbound (west)');
	});
});

describe('a sum over the time of a change (MPOS-T10)', () => {
	it('goes on, each step from the collector that read it then', () => {
		const changed = part('b', between('west', 7, 30, 60), between('east', 8, 0, 30));
		const [into] = sumOf([east, changed])?.series ?? [];
		expect(values([east, changed])).toEqual([...Array(15).fill(108), ...Array(15).fill(107)]);
		expect(into).toMatchObject({ label: 'Inbound (east and west)', markers: [] });
		expect(into?.sum.lacks).toEqual([]);
	});
	it('has no dip in a step that holds the change: it has a poll of each collector', () => {
		const late = between('west', 8, 30, 60);
		const first = { t: iso(T(29)), value: 8, flags: [] };
		const changed = part(
			'b',
			{ ...late, points: [first, ...late.points] },
			between('east', 8, 0, 30)
		);
		const [into] = sumOf([east, changed])?.series ?? [];
		expect(new Set(values([east, changed]))).toEqual(new Set([108]));
		expect(into?.sum.lacks).toEqual([]);
	});
	it('says "at least" where the second collector had no reading yet', () => {
		const late = between('west', 7, 40, 60);
		const gap = { kind: 'gap' as const, start: iso(T(30)), end: iso(T(40)), text: 'no data' };
		const changed = part('b', { ...late, markers: [gap] }, between('east', 8, 0, 30));
		const [into] = sumOf([east, changed])?.series ?? [];
		expect(into?.sum.lacks).toEqual([{ start: T(30), end: T(40), ids: ['b'] }]);
	});
});
