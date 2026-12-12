/**
 * Two capacity lines stay readable however close they are (12.6, E.41 #16).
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
