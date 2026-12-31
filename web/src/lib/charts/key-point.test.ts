/**
 * Pointing at a name in the key: its line gets thick, the others get faint (Appendix E.79; WEB-T09,
 * UI-011).
 *
 * @packageDocumentation
 */
// @vitest-environment jsdom
import type uPlot from 'uplot';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { pointedLine } from './key-point.ts';

describe('a name in the key (E.79)', () => {
	let u: uPlot;
	let rows: HTMLElement[];
	const styles = () => u.series.slice(1).map((s) => [s.width, s.alpha]);
	const CALM = [
		[2, 1],
		[2, 1]
	];
	const send = (row: number, type: string) => rows[row]?.dispatchEvent(new Event(type));

	beforeEach(() => {
		const root = document.createElement('div');
		root.innerHTML =
			'<table class="u-legend"><tr class="u-series"></tr><tr class="u-series"></tr><tr class="u-series"></tr></table>';
		rows = [...root.querySelectorAll<HTMLElement>('.u-series')];
		u = { root, series: [{}, { width: 2 }, { width: 2 }], redraw: vi.fn() } as unknown as uPlot;
		pointedLine(u);
	});

	it('makes its line thick and the others faint, until the pointer leaves', () => {
		send(1, 'pointerenter');
		expect(styles()).toEqual([
			[4, 1],
			[2, 0.25]
		]);
		expect(u.redraw).toHaveBeenCalledWith(false);
		send(1, 'pointerleave');
		expect(styles()).toEqual(CALM);
	});

	it('shows nothing for a line that is off, and for the time', () => {
		if (u.series[2]) u.series[2].show = false;
		send(2, 'pointerenter');
		send(0, 'pointerenter');
		expect(styles()).toEqual(CALM);
	});
});
