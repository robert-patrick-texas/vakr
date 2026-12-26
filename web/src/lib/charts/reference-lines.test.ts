/**
 * The level lines stay readable however close they are (12.6, E.41 #16, E.72).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import { labelBaselines } from './reference-lines.ts';

const SIZE = 11;
const BOTTOM = 200;

describe('12.6, E.41 #16: labels of the capacity lines', () => {
	it('puts a single label above its line', () => {
		const [baseline = 0] = labelBaselines([50], BOTTOM, SIZE);
		expect(baseline).toBeLessThan(50);
	});

	it('puts the lower line’s label under it, in either order', () => {
		const [upper = 0, lower = 0] = labelBaselines([50, 52], BOTTOM, SIZE);
		expect(upper).toBeLessThan(50);
		expect(lower - SIZE).toBeGreaterThanOrEqual(52);
		expect(labelBaselines([52, 50], BOTTOM, SIZE)).toEqual([lower, upper]);
	});

	it('never prints one of four labels over another, close or on each other, nor outside the plot', () => {
		const steps = [...Array(11).keys()].map((n) => n * 20);
		for (const a of [...steps, 1, 198, 199])
			for (const b of [...steps, 2, 197])
				for (const c of [a, a + 1, 100, BOTTOM])
					for (const d of [a, b, 99, BOTTOM]) {
						const labels = labelBaselines([a, b, c, d], BOTTOM, SIZE);
						const sorted = labels.toSorted((x, y) => x - y);
						const near = sorted.slice(1).map((y, i) => y - (sorted[i] ?? 0));
						expect(Math.min(...near), `${a}, ${b}, ${c}, ${d}`).toBeGreaterThanOrEqual(SIZE);
						expect(sorted.at(-1), `${a}, ${b}, ${c}, ${d}`).toBeLessThanOrEqual(BOTTOM);
					}
	});

	it('keeps the labels in the order of their lines', () => {
		const labels = labelBaselines([90, 20, 91, 60], BOTTOM, SIZE);
		expect(labels.map((_, i) => i).sort((a, b) => (labels[a] ?? 0) - (labels[b] ?? 0))).toEqual([
			1, 3, 0, 2
		]);
	});

	it('never prints one label over the other, nor below the plot', () => {
		for (let a = 0; a <= BOTTOM; a++) {
			for (let b = 0; b <= BOTTOM; b++) {
				const [x = 0, y = 0] = labelBaselines([a, b], BOTTOM, SIZE);
				expect(Math.abs(x - y), `${a}, ${b}`).toBeGreaterThanOrEqual(SIZE);
				expect(Math.max(x, y), `${a}, ${b}`).toBeLessThanOrEqual(BOTTOM);
			}
		}
	});
});
