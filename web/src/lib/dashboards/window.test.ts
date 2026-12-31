/**
 * The window of a custom page (E.63 #6, #7).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type { GraphRange } from '#lib/state/range.ts';
import { isCounted, isLong, pageWindow, rangeName, sliderStops, spanOf } from './window.ts';

const AT = '2026-12-24T10:00:42Z';

describe('pageWindow (E.63 #7)', () => {
	it('ends on a whole minute, whatever the second of the answer', () => {
		const day = pageWindow({ preset: '24h' }, AT);
		expect(day).toEqual({ start: '2026-12-23T10:00:00.000Z', end: '2026-12-24T10:00:00.000Z' });
		expect(pageWindow({ preset: '24h' }, '2026-12-24T10:00:59.900Z')).toEqual(day);
	});

	it('keeps a custom range as it is', () => {
		const custom = { start: '2026-12-01T00:00:00Z', end: '2026-12-02T00:00:00Z' };
		expect(pageWindow({ preset: null, ...custom }, AT)).toEqual(custom);
	});

	it('knows the length of each preset, and which routes end before it', () => {
		expect([spanOf('1h'), spanOf('400d')]).toEqual([3_600_000, 34_560_000_000]);
		expect(isLong(pageWindow({ preset: '7d' }, AT))).toBe(false);
		expect(isLong(pageWindow({ preset: '30d' }, AT))).toBe(true);
		expect(isCounted(pageWindow({ preset: '90d' }, AT))).toBe(true);
		expect(isCounted(pageWindow({ preset: '400d' }, AT))).toBe(false);
	});
});

describe('rangeName (E.79)', () => {
	it('stays while the window of a preset moves on, and changes with the range', () => {
		const [now, later] = ['2026-12-24T10:00:42Z', '2026-12-24T10:05:42Z'];
		const name = (range: GraphRange, at: string) =>
			rangeName({ window: pageWindow(range, at), preset: range.preset });
		expect(name({ preset: '1h' }, now)).toBe(name({ preset: '1h' }, later));
		const names = [
			name({ preset: '1h' }, now),
			name({ preset: '6h' }, now),
			name({ preset: null, start: now, end: later }, now)
		];
		expect(new Set(names).size).toBe(3);
	});
});

describe('sliderStops (E.63 #6)', () => {
	it('goes in even steps to the end of the window, at most 288 of them', () => {
		for (const [preset, step] of [['1h', 60], ['24h', 300], ['7d', 2100]] as const) {
			const window = pageWindow({ preset }, AT);
			const stops = sliderStops(window);
			expect(stops.at(-1)).toBe(Date.parse(window.end) / 1000);
			expect((stops[1] ?? 0) - (stops[0] ?? 0)).toBe(step);
			expect(stops[0]).toBeGreaterThanOrEqual(Date.parse(window.start) / 1000);
			expect(stops.length).toBeLessThanOrEqual(289);
		} // prettier-ignore
	});
});
