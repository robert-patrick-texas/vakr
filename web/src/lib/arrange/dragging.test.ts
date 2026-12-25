/**
 * Where a dragged row stands, and how far the page scrolls (E.62 #15).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { EDGE_PX, placeAt, scrollStep, type RowBox } from './dragging.ts';

/**
 * Stack rows from 100 px down.
 *
 * @param rows - Each row's UUID and height.
 * @returns Their boxes.
 */
function stack(rows: [string, number][]): RowBox[] {
	let top = 100;
	return rows.map(([id, height]) => ({ id, top, bottom: (top += height) }));
}
const IDS = ['a', 'b', 'c', 'd'];
const EVEN = stack(IDS.map((id) => [id, 30]));

describe('placeAt', () => {
	it('puts the row under the pointer', () => {
		expect([90, 101, 115, 129].map((y) => placeAt(EVEN, IDS, 'a', y))).toEqual([0, 0, 0, 0]);
		expect([131, 145, 161, 191].map((y) => placeAt(EVEN, IDS, 'a', y))).toEqual([1, 1, 2, 3]);
		expect([189, 159, 129, 101].map((y) => placeAt(EVEN, IDS, 'd', y))).toEqual([2, 1, 0, 0]);
	});

	it('takes an end for everything past it', () => {
		expect(placeAt(EVEN, IDS, 'b', 5000)).toBe(3);
		expect(placeAt(EVEN, IDS, 'c', -5000)).toBe(0);
	});

	it('never swings between two places where the rows differ in height', () => {
		for (const heights of [
			[20, 60],
			[60, 20]
		] as const)
			for (let y = 90; y < 200; y++) {
				const [a, b] = heights;
				const first = placeAt(
					stack([
						['a', a],
						['b', b]
					]),
					['a', 'b'],
					'a',
					y
				);
				if (first === 0) continue;
				const moved = stack([
					['b', b],
					['a', a]
				]);
				expect(placeAt(moved, ['b', 'a'], 'a', y)).toBe(1);
			}
	});

	it('counts the rows that a search hides, and leaves a row that did not move', () => {
		const some = EVEN.filter((r) => r.id !== 'b');
		expect(placeAt(some, IDS, 'c', 175)).toBe(2);
		expect(placeAt(some, IDS, 'a', 5000)).toBe(3);
		expect(placeAt(some, IDS, 'd', 110)).toBe(0);
	});
});

describe('scrollStep', () => {
	it('scrolls near the edges alone, the faster the nearer', () => {
		expect(scrollStep(300, 640)).toBe(0);
		expect(scrollStep(640 - EDGE_PX, 640)).toBe(0);
		expect(scrollStep(620, 640)).toBeGreaterThan(0);
		expect(scrollStep(700, 640)).toBeGreaterThan(scrollStep(620, 640));
		expect(scrollStep(20, 640)).toBeLessThan(0);
	});
});
