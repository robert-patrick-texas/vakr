/**
 * A chart draws with its current options, not the ones it was built with (UI-010, UI-013).
 *
 * @packageDocumentation
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import type uPlot from 'uplot';
import { referenceHook } from './reference-lines.ts';
import type { Palette } from './palette.ts';
import { bandHook, liveOptions, type ChartOptions } from './uplot-options.ts';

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

	it('looks the words of the legend up too, so that no old time stays beside a value (E.58 #19)', () => {
		const words = (time: string): ChartOptions => ({
			...optionsOf(time, 10, []),
			series: [{}, { label: 'In', value: (_u, v) => `${v}${time}` }]
		});
		let now = words(' at 17:14');
		const value = liveOptions(() => now).series[1]?.value as (...at: unknown[]) => string;
		expect(value({}, 255, 1, 0)).toBe('255 at 17:14');
		now = words('');
		expect(value({}, 260, 1, 0)).toBe('260');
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
		const style = { fontFamily: 'sans-serif', backgroundColor: 'page' };
		vi.stubGlobal('getComputedStyle', () => style);
		const written: [string, unknown][] = [];
		const filled: number[] = [];
		const nothing = () => undefined;
		const ctx = {
			fillStyle: '',
			fillText: (text: string) => written.push([text, ctx.fillStyle]),
			...{ save: nothing, restore: nothing, setLineDash: nothing },
			fillRect: (x: number) => ctx.fillStyle === 'gap' && filled.push(x),
			measureText: (text: string) => ({ width: text.length }),
			...{ beginPath: nothing, moveTo: nothing, lineTo: nothing, stroke: nothing }
		};
		const chart = {
			ctx,
			root: { parentElement: null },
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
		// The small graph of a row has the shade alone (E.59 #18).
		bandHook([{ kind: 'gap', start: 10, end: 20, text: '', series: '' }], palette, false)(chart);
		expect(written).toHaveLength(2);
		expect(filled).toEqual([10, 10]);
	});

	it('names the circuit in the shade where it has the room (E.63 #23)', () => {
		vi.stubGlobal('devicePixelRatio', 1);
		vi.stubGlobal('getComputedStyle', () => ({ fontFamily: 'sans-serif' }));
		const written: string[] = [];
		const ctx = { save() {}, restore() {}, fillRect() {}, measureText: (t: string) => ({ width: t.length }), fillText: (t: string) => written.push(t) }; // prettier-ignore
		const chart = { ctx, bbox: { left: 0, top: 0, width: 100, height: 100 }, valToPos: (v: number) => v } as unknown as uPlot; // prettier-ignore
		const shade = { kind: 'gap' as const, text: '', series: '', says: 'late not measured' };
		const palette = {} as Palette;
		bandHook([{ ...shade, start: 10, end: 90 }, { ...shade, start: 10, end: 30 }], palette)(chart); // prettier-ignore
		expect(written).toEqual(['G', 'late not measured', 'G']);
	});
});
