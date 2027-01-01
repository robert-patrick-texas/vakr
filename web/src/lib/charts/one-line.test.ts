/**
 * Two parts of one collector are one line with a break (MPOS-008, UI-010, WEB-T04; Appendix E.87 #4).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { Series } from '#lib/api/types.ts';
import { breaksOf, linesOf } from './one-line.ts';
import { oldText } from './newest.ts';
import { alignSeries } from './series.ts';
import { iso, series, T } from './testkit.ts';

/**
 * What one collector read in a part of an hour, as the API makes it: a point each two minutes.
 *
 * @param position - The collector.
 * @param from - The start of the part, in minutes.
 * @param end - Its end.
 * @param value - What it read; null for a part without a reading.
 * @returns The series.
 */
function partOf(position: string, from: number, end: number, value: number | null): Series {
	const s = series('in_bps', value ?? 0, [0, from], { end });
	const points = s.points.filter((p) => Date.parse(p.t) / 1000 >= T(from));
	return {
		...s,
		position,
		collector_id: position,
		label: `Inbound (${position})`,
		points: value === null ? points.map((p) => ({ ...p, value: null, high: null })) : points,
		newest_at: value === null ? null : s.newest_at,
		resolutions: [{ source: 'native', start: iso(T(from)), end: iso(T(end)), bucket_seconds: 120 }]
	};
}

const UNIT = { base: 'bit/s', display: 'bit/s', divisor: 1 };
const [EAST, WEST, AGAIN] = [
	partOf('east', 0, 20, 1),
	partOf('west', 20, 30, 2),
	partOf('east', 30, 60, 3)
];

describe('E.87 #4: one line for each name', () => {
	it('has one line of a collector that got the device back, with a break where the other read it', () => {
		const lines = linesOf([AGAIN, WEST, EAST]);
		expect(lines.map((s) => s.label)).toEqual(['Inbound (east)', 'Inbound (west)']);
		const { xs, ys } = alignSeries(lines, UNIT);
		const at = (minute: number) => ys[0]?.[xs.indexOf(T(minute))];
		expect([18, 20, 22, 30].map(at)).toEqual([1, null, undefined, 3]);
		expect(ys[0]?.filter((v) => v === 1 || v === 3)).toHaveLength(25); // every point of both parts
		expect(oldText(lines[0] as Series, iso(T(60)), 'UTC')).toBe('');
	});

	it('shows the last value that there is when the newest part has none, with its time', () => {
		const [west] = linesOf([partOf('west', 40, 60, null), partOf('east', 30, 40, 1), WEST]);
		expect(west?.points.findLast((p) => p.value !== null)?.value).toBe(2);
		expect(oldText(west as Series, iso(T(60)), 'UTC')).toBe(' at 10:29');
	});

	it('leaves a graph alone in which each series has a name of its own', () => {
		const all = [AGAIN, WEST];
		expect(linesOf(all)).toBe(all);
		expect(breaksOf(['east'])).toEqual({});
	});

	it('leaves two collectors of one position apart: a host that was built again', () => {
		const old = { ...partOf('west', 0, 60, null), collector_id: 'a' };
		const all = [old, { ...partOf('west', 0, 60, 2), collector_id: 'b' }];
		expect(linesOf(all)).toBe(all);
	});

	it('puts the break at a time that the graph has, so the cursor finds a reading there', () => {
		const late = (s: Series, seconds: number): Series => ({
			...s,
			points: s.points.map((p) => ({ ...p, t: iso(Date.parse(p.t) / 1000 + seconds) }))
		});
		const all = [late(AGAIN, 20), late(WEST, 40), EAST];
		const { xs, ys } = alignSeries(linesOf(all), UNIT);
		expect(xs).not.toContain(T(20));
		expect(ys[0]?.[xs.indexOf(T(20) + 40)]).toBeNull();
		expect(xs).toHaveLength(all.flatMap((s) => s.points).length);
	});

	it('draws nothing of a line over the time of the other collector', () => {
		const { xs, ys } = alignSeries(linesOf([AGAIN, WEST, EAST]), UNIT);
		const chart = { data: [xs, ...ys], valToPos: (x: number) => (x - T(0)) / 60 };
		const gaps = breaksOf(['east', 'west']).gaps as (...a: unknown[]) => [number, number][];
		expect(gaps(chart, 1, 0, xs.length - 1)).toEqual([[18, 30]]);
	});
});
