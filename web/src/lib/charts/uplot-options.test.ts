/**
 * A chart draws with its current options, not the ones it was built with (UI-010, UI-013).
 *
 * @packageDocumentation
 */
import { describe, expect, it } from 'vitest';
import type uPlot from 'uplot';
import { liveOptions, type ChartOptions } from './uplot-options.ts';

/**
 * Options that note which answer drew, with a scale that reaches `top`.
 *
 * @param answer - The answer's name.
 * @param top - The scale's upper end.
 * @param drawn - Receives the name at each draw.
 * @returns The options.
 */
function optionsOf(answer: string, top: number, drawn: string[]): ChartOptions {
	return {
		height: 100,
		series: [{}],
		scales: { x: { time: true }, y: { range: () => [0, top] }, loss: { range: [0, 100] } },
		hooks: { drawClear: [() => drawn.push(`${answer} bands`)], draw: [() => drawn.push(answer)] }
	};
}

describe('UI-010, UI-013: a refresh swaps the data, and the options with it', () => {
	it('looks the hooks and the ranges up at each draw', () => {
		const drawn: string[] = [];
		const chart = {} as uPlot;
		let now = optionsOf('first', 10, drawn);
		const built = liveOptions(() => now);
		const draw = () => {
			built.hooks?.drawClear?.forEach((hook) => hook?.(chart));
			built.hooks?.draw?.forEach((hook) => hook?.(chart));
			return (built.scales?.['y']?.range as uPlot.Range.Function)(chart, 0, 1, 'y');
		};
		expect(draw()).toEqual([0, 10]);
		now = optionsOf('second', 50, drawn);
		expect(draw()).toEqual([0, 50]);
		expect(drawn).toEqual(['first bands', 'first', 'second bands', 'second']);
	});

	it('leaves a fixed range and the rest as they are', () => {
		const built = liveOptions(() => optionsOf('only', 10, []));
		expect(built.scales?.['loss']).toEqual({ range: [0, 100] });
		expect(built.scales?.['x']).toEqual({ time: true });
		expect(built.height).toBe(100);
	});
});
