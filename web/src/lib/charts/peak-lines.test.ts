/**
 * The drawing of the peaks: thin lines over the averages, or the fill alone (E.72; WEB-T09, UI-011).
 *
 * @packageDocumentation
 */
import { describe, expect, it, vi } from 'vitest';
import type uPlot from 'uplot';
import type { Series } from '#lib/api/types.ts';
import type { Palette } from './palette.ts';
import { peakBands, peakInk, peakStyle, peakToggle } from './peak-lines.ts';
import { seriesStyle } from './uplot-options.ts';

const PALETTE = { inbound: '#0f7a3d', outbound: '#1f63d6' } as Palette;
const of = (metric: string) => ({ metric, label: metric, position: 'east' }) as unknown as Series;

describe('E.72, WEB-T09: average and peak read apart without colour', () => {
	const palette = PALETTE;
	const both = [of('in_bps'), of('out_bps')];
	const rootOf = (crowded: boolean) =>
		({ root: { classList: { contains: () => crowded } } }) as unknown as uPlot;
	const strokeIn = (style: uPlot.Series, crowded: boolean) =>
		(style.stroke as (u: uPlot) => string)(rootOf(crowded));

	it('has a thin line without a dash over a thick one, and the fill between them', () => {
		const [average, peak] = [
			seriesStyle(both[1] as Series, 1, ['east'], palette, true),
			peakStyle(both[1] as Series, 1, palette)
		];
		expect([average.width, average.dash, average.fill]).toEqual([2, [7, 4], undefined]);
		expect([peak.width, peak.dash, peak.fill]).toEqual([1, undefined, undefined]);
		expect(strokeIn(peak, false)).toBe('rgba(31, 99, 214, 0.9)');
		expect(seriesStyle(both[0] as Series, 0, ['east'], palette, true).fill).toBeUndefined();
		expect(seriesStyle(both[0] as Series, 0, ['east'], palette).fill).toBeDefined();
		expect(peakBands(both, palette).map((b) => b.series)).toEqual([
			[1, 3],
			[2, 4]
		]);
	});

	it('leaves the fill alone, and stronger, where the lines would be a wall', () => {
		const peak = peakStyle(both[1] as Series, 1, palette);
		expect(strokeIn(peak, true)).toBe('transparent');
		const fills = [false, true].map((crowded) => {
			const fill = peakBands(both, palette)[1]?.fill as (u: uPlot) => string;
			return fill(rootOf(crowded));
		});
		expect(fills).toEqual(['rgba(31, 99, 214, 0.14)', 'rgba(31, 99, 214, 0.3)']);
	});

	it('goes with its average when a person switches that off in the key', () => {
		const setSeries = vi.fn();
		const shown = [{}, { show: true }, { show: true }, { show: true }, { show: false }];
		const chart = { series: shown, setSeries } as unknown as uPlot;
		const hook = peakToggle(2);
		hook(chart, 4);
		expect(setSeries.mock.calls).toEqual([[2, { show: false }]]);
		for (const index of [null, 0, 1, 2, 3]) hook(chart, index);
		expect(setSeries).toHaveBeenCalledTimes(1);
	});
});

describe('E.72: how much of the plot the lines of the peaks cover', () => {
	it('counts how much of the drawn width the lines cover, a gap not among them', () => {
		vi.stubGlobal('devicePixelRatio', 2);
		const chart = (peaks: (number | null | undefined)[], width: number) =>
			({
				data: [[], peaks, []],
				series: [{}, {}, {}],
				scales: { y: { min: 0, max: 100 } },
				bbox: { width: width * 2 }
			}) as unknown as uPlot;
		const jumps = Array.from({ length: 101 }, (_, i) => (i % 2) * 50); // 100 jumps of half the height
		expect(peakInk(chart(jumps, 500), 1)).toBeCloseTo(0.1);
		expect(peakInk(chart(jumps, 100), 1)).toBeCloseTo(0.5); // the same answer in a narrow graph
		expect(peakInk(chart([0, undefined, 50, null, 0], 100), 1)).toBeCloseTo(0.005);
		expect(peakInk(chart(jumps, 0), 1)).toBe(0);
		vi.unstubAllGlobals();
	});
});

describe('E.72, WEB-T09, MPOS-008: two collectors in one graph', () => {
	it('has a dash of its own for each collector, outbound as inbound', () => {
		const dashes = ['in_bps', 'out_bps'].flatMap((metric) =>
			['east', 'west'].map((position) =>
				String(seriesStyle({ ...of(metric), position }, 0, ['east', 'west'], PALETTE).dash)
			)
		);
		expect(new Set(dashes).size).toBe(4);
	});
});
