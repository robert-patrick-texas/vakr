/**
 * A chart draws with its current options, not the ones it was built with (UI-010, UI-013).
 *
 * @packageDocumentation
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import type uPlot from 'uplot';
import type { Series } from '#lib/api/types.ts';
import { referenceHook } from './reference-lines.ts';
import {
	bandHook,
	liveOptions,
	seriesStyle,
	type ChartOptions,
	type Palette
} from './uplot-options.ts';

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

describe('E.57, WEB-T09: errors and dropped packets in one graph', () => {
	it('differ by colour and fill, and each pair by its dash', () => {
		const palette = { inbound: '#111111', outbound: '#222222', other: ['#333333', '#444444'] };
		const unit = { base: 'err/s', display: 'err/s', divisor: 1 };
		const styles = ['in_errors', 'out_errors', 'in_discards', 'out_discards'].map((metric, i) =>
			seriesStyle(
				{ metric, label: metric, position: 'east' } as Series,
				i,
				['east'],
				palette as Palette,
				unit
			)
		);
		expect(styles.map((s) => s.stroke)).toEqual(['#111111', '#222222', '#333333', '#444444']);
		expect(styles.map((s) => s.dash)).toEqual([[], [7, 4], [], [7, 4]]);
		expect(styles.map((s) => s.fill !== undefined)).toEqual([true, false, false, false]);
	});
});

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

describe('UI-011, UI-018: words on a canvas', () => {
	afterEach(() => vi.unstubAllGlobals());

	it('take the colour that reads on a marker band, never a mark or a series colour', () => {
		vi.stubGlobal('devicePixelRatio', 1);
		vi.stubGlobal('getComputedStyle', () => ({ fontFamily: 'sans-serif' }));
		const written: [string, unknown][] = [];
		const nothing = () => undefined;
		const ctx = {
			fillStyle: '',
			fillText: (text: string) => written.push([text, ctx.fillStyle]),
			...{ save: nothing, restore: nothing, fillRect: nothing, setLineDash: nothing },
			...{ beginPath: nothing, moveTo: nothing, lineTo: nothing, stroke: nothing }
		};
		const chart = {
			ctx,
			bbox: { left: 0, top: 0, width: 100, height: 100 },
			valToPos: (value: number) => value
		} as unknown as uPlot;
		const names = ['inbound', 'outbound', 'muted', 'words', 'grid', 'band', 'gap', 'smoke'];
		const palette = Object.fromEntries(names.map((name) => [name, name])) as unknown as Palette;
		bandHook([{ kind: 'gap', start: 10, end: 20, text: '', series: '' }], palette)(chart);
		referenceHook([{ kind: 'capacity_in', value: 50, label: 'Inbound capacity' }], palette)(chart);
		expect(written).toEqual([
			['G', 'words'],
			['Inbound capacity', 'words']
		]);
	});
});
