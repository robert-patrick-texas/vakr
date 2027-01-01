/**
 * The numbers on the lines of a group: each on its own line, and none on another number (Appendix E.79 #13;
 * UI-011, 12.6).
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { numberHook, numberSpots, type Spot } from './line-numbers.ts';
import type { Palette } from './palette.ts';

const PLOT = { left: 0, width: 800 };
/**
 * A level line with a point every 10 pixels.
 *
 * @param y - Its height.
 * @param to - Where it ends.
 * @returns Its points.
 */
const level = (y: number, to = 800): Spot[] =>
	Array.from({ length: to / 10 + 1 }, (_, i) => ({ x: i * 10, y }));

describe('where the numbers stand', () => {
	it('puts them one after the other across the graph, each on its line', () => {
		const spots = numberSpots([10, 11, 12, 13].map((y) => level(y)), PLOT, 12); // prettier-ignore
		expect(spots).toEqual([100, 300, 500, 700].map((x, k) => ({ x, y: 10 + k })));
	});

	it('moves a number along its line where another one stands already', () => {
		// The second line has points near the first number alone.
		const [first, second] = numberSpots([level(10), level(12, 200)], PLOT, 12);
		expect(first).toEqual({ x: 200, y: 10 });
		expect(second?.y).toBe(12);
		expect(200 - (second?.x ?? 200)).toBeGreaterThanOrEqual(18);
	});

	it('keeps a number on a line of one point, and gives none to a line without any', () => {
		expect(numberSpots([level(10), [{ x: 200, y: 10 }], []], PLOT, 12)).toEqual([
			{ x: 130, y: 10 },
			{ x: 200, y: 10 },
			null
		]);
	});
});

describe('the numbers as they are drawn', () => {
	const written: [string, number, number, number][] = [];
	const ctx = {
		globalAlpha: 1,
		measureText: () => ({ width: 7 }),
		fillText: (text: string, x: number, y: number) => written.push([text, x, y, ctx.globalAlpha]),
		...Object.fromEntries(['save', 'restore', 'fillRect'].map((name) => [name, () => undefined]))
	};
	const chart = (series: Partial<uPlot.Series>[]) =>
		({
			...{ ctx, series, bbox: { left: 0, top: 0, width: 100, height: 100 } },
			root: { querySelector: () => null, parentElement: null },
			data: [[0, 25, 50, 75, 100], [1, 1, 1, 1, 1], [5, 5, null, undefined, null]],
			valToPos: (value: number) => value
		}) as unknown as uPlot; // prettier-ignore
	const draw = (series: Partial<uPlot.Series>[], count = 2) =>
		numberHook(
			[{ series: 1, number: 3 }, { series: 2, number: 7 }].slice(0, count),
			{ words: 'black' } as Palette
		)(chart(series)); // prettier-ignore

	beforeEach(() => {
		written.length = 0;
		vi.stubGlobal('devicePixelRatio', 1);
		vi.stubGlobal('getComputedStyle', () => ({ fontSize: '10px', backgroundColor: 'white' }));
	});
	afterEach(() => vi.unstubAllGlobals());

	it('stands on a measured point, also where the line has stopped', () => {
		draw([{}, {}, {}]);
		expect(written).toEqual([
			['3', 25, 1 + 10 / 16, 1],
			['7', 0, 5 + 10 / 16, 1]
		]);
	});

	it('goes with its line: faint with a faint one, and none for one that is off', () => {
		draw([{}, { alpha: 0.25 }, { show: false }]);
		expect(written).toEqual([['3', 25, 1 + 10 / 16, 0.25]]);
	});

	it('leaves a single line without a number', () => {
		draw([{}, {}], 1);
		expect(written).toEqual([]);
	});
});
