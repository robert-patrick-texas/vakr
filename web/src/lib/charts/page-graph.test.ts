/**
 * What the graphs of one page share: the cursor's moment, each series' own sample, the plot's
 * place, and the steps of colour (UI-010, MPOS-008; Appendix E.58 #6, #13).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { PositionLatency, Series } from '#lib/api/types.ts';
import { PageCursor, nearest } from '#lib/state/page-cursor.svelte.ts';
import { loneValues, nearestSample, ownGaps } from './page-graph.ts';
import { placeOf } from './plot-area.ts';
import { formatValue, sharedBands } from './series.ts';
import { delayCells, shadeOf, shadeScale } from './shades.ts';

const T = (second: number) => new Date(second * 1000).toISOString();

describe('E.58 #13: one cursor for a page', () => {
	it('follows the pointer, then goes back to what the slider holds', () => {
		const cursor = new PageCursor();
		expect(cursor.at).toBeNull();
		cursor.pin(100);
		cursor.point(140);
		expect([cursor.at, cursor.pinned]).toEqual([140, 100]);
		cursor.point(null);
		expect(cursor.at).toBe(100);
		cursor.pin(null);
		expect(cursor.at).toBeNull();
	});

	it('says every graph at a moment, and no graph that has gone', () => {
		const cursor = new PageCursor();
		cursor.tell('Traffic', (at) => `${at} in`);
		const gone = cursor.tell('Errors', () => 'none');
		expect(cursor.words(5)).toBe('Traffic: 5 in. Errors: none');
		gone();
		expect(cursor.words(5)).toBe('Traffic: 5 in');
	});

	it('says two graphs of one name, and keeps the one when the other goes (E.79)', () => {
		const cursor = new PageCursor();
		const gone = cursor.tell('Inbound', () => '1');
		cursor.tell('Inbound', () => '2');
		expect(cursor.words(null)).toBe('Inbound: 1. Inbound: 2');
		gone();
		expect(cursor.words(null)).toBe('Inbound: 2');
	});

	it('finds the nearest point', () => {
		const times = [10, 20, 30];
		expect([0, 14, 16, 25, 99].map((at) => nearest(times, at))).toEqual([0, 0, 1, 1, 2]);
		expect(nearest([], 5)).toBe(-1);
	});

	it("takes a series' own sample near by, and keeps a gap a gap", () => {
		const data = [
			[1, 2, 3, 4],
			[5, undefined, null, undefined]
		] as never;
		expect([0, 1, 2, 3].map((i) => nearestSample({ data }, 1, i))).toEqual([0, 0, 2, 2]);
	});

	it('places a moment in the window, and nowhere outside it', () => {
		expect(placeOf(25, [0, 100])).toBe('25.000%');
		expect([placeOf(101, [0, 100]), placeOf(null, [0, 100])]).toEqual([null, null]);
	});
});

describe('E.79 #2: a line on a time axis that it shares', () => {
	// A chart with one series, and ten pixels from each point to the next.
	const chart = (values: (number | null | undefined)[]) =>
		({ data: [values.map((_v, i) => i), values], valToPos: (at: number) => at * 10 }) as never;
	const none = undefined;
	const gaps = (...values: (number | null | undefined)[]) =>
		ownGaps(chart(values), 1, 0, values.length - 1);

	it('looks as far as it is told to', () => {
		const data = [Array(12).fill(0), [5, ...Array(11).fill(undefined)]] as never;
		expect([nearestSample({ data }, 1, 9), nearestSample({ data }, 1, 9, 12)]).toEqual([9, 0]);
	});

	it('is cut once through an outage, also at the points of the others', () => {
		expect(gaps(3, none, null, none, none, null, none, 3)).toEqual([[0, 70]]);
		expect(gaps(3, null, 3, none, 3, none, null, 3)).toEqual([[0, 20], [40, 70]]); // prettier-ignore
	});

	it('goes on between two of its own values, and ends with them', () => {
		expect(gaps(3, none, none, 3)).toEqual([]);
		expect(gaps(none, null, 3, none, null, none)).toEqual([[0, 20], [20, 50]]); // prettier-ignore
	});

	it('has a dot for a value between two gaps, which no line reaches', () => {
		const lone = chart([3, none, 3, null, none, 3, none, null, 3]);
		expect(loneValues(lone, 1, false)).toEqual([5, 8]);
		expect(loneValues(lone, 1, true)).toBeNull();
	});
});

describe('E.58 #6: steps of colour', () => {
	const points = (values: (number | null)[], from: number) => ({
		resolutions: [],
		points: values.map((value, i) => ({ t: T(from + i * 10), value, flags: [] }))
	});
	// The loss of a poll that has a median is 0; one without was never made.
	const row = (
		values: (number | null)[],
		loss: (number | null)[] = values.map((v) => (v === null ? null : 0)),
		from = 0
	) => ({ median: points(values, from), loss: points(loss, from) }) as unknown as PositionLatency;
	const MS = { base: 'us', display: 'ms', divisor: 1000 };

	it('has no value where nothing was measured, never a low one', () => {
		const cells = delayCells(row([1000, null, 3000]), MS, [0, 30]);
		expect(cells.map((c) => c.value)).toEqual([1, null, 3]);
		expect(shadeScale([cells])).toEqual([1, 3]);
		expect(shadeScale([delayCells(row([null]), MS, [0, 10])])).toBeNull();
	});

	it('tells polls that nobody answered from polls that were never made (invariant 2)', () => {
		const cells = delayCells(row([1000, null, null], [0, 100, null]), MS, [0, 30]);
		expect(cells.map((c) => [c.value, c.unanswered])).toEqual([
			[1, false],
			[null, true],
			[null, false]
		]);
	});

	it('shows no hole where a cell and a poll only start apart, and shows a real one', () => {
		// Six polls from second 7 on, ten seconds apart, in a window that ends 2 s after the last.
		const six = [1000, 1000, 1000, 1000, 1000, 1000];
		const steady = delayCells(row(six, undefined, 7), MS, [0, 59]);
		expect(steady.map((c) => c.value)).toEqual([1, 1, 1, 1, 1, 1]);
		// The same with 40 s after the last poll: it speaks until the next one is overdue.
		const stopped = delayCells(row(six, undefined, 7), MS, [0, 97]);
		expect(stopped.map((c) => c.value)).toEqual([1, 1, 1, 1, 1, null]);
		expect(stopped.some((c) => c.unanswered)).toBe(false);
	});

	it('runs from the lowest to the highest value', () => {
		expect([1, 1.9, 5, 11].map((v) => shadeOf(v, [1, 11]))).toEqual([1, 1, 3, 5]);
		expect(shadeOf(4, [4, 4])).toBe(1);
	});
});

describe('E.58 #10: the quality markers of a page, once', () => {
	const marked = (label: string, kinds: ('gap' | 'over_capacity')[]) =>
		({
			label,
			markers: kinds.map((kind, i) => ({ kind, start: T(i), end: T(i + 1), text: kind }))
		}) as unknown as Series;

	it('joins what all series share, and names the one direction that is alone', () => {
		const traffic = { title: 'Traffic', series: [marked('In', ['gap']), marked('Out', ['gap'])] };
		const use = {
			title: 'Use',
			series: [marked('In', ['gap']), marked('Out', ['gap', 'over_capacity'])]
		};
		expect(sharedBands([traffic, use]).map((b) => [b.kind, b.of])).toEqual([
			['gap', ['Traffic', 'Use']],
			['over_capacity', ['Use: Out']]
		]);
	});

	it('names the series where the page has one graph', () => {
		const delay = { title: 'Delay', series: [marked('Median', ['gap']), marked('Loss', [])] };
		expect(sharedBands([delay]).map((b) => b.of)).toEqual([['Median']]);
	});

	it('writes a measured zero plainly', () => {
		expect([formatValue(0, '%'), formatValue(0.0004, '%')]).toEqual(['0 %', 'under 0.001 %']);
	});
});
