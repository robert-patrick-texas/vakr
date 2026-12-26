/**
 * uPlot options for vakr's time-series graphs (12.6, UI-010; ADR-035 decisions 8, 10, 11).
 *
 * - The time axis and cursor use the display zone the API names
 *   (`uPlot.tzDate`), never the browser's zone silently.
 * - Inbound and outbound differ by line style as well as colour: inbound is
 *   a solid line over a light fill, outbound a dashed line without fill,
 *   so the two read apart in grayscale (12.6, WEB-T09).
 * - In a long window a thin line without a dash has the peak of each step, over the average, and the
 *   light fill reaches from one to the other for both directions (10.6, E.72).
 * - `null` values are gaps: `spanGaps` is off, so a line never crosses
 *   missing data and never drops to zero (WEB-T04).
 * - Quality markers are drawn as hatched or tinted bands with a letter
 *   (G gap, B baseline, R restart, D discontinuity, P partial, C collector,
 *   O over capacity) under the series; the page lists them in text too.
 *
 * Only `src/lib/charts/` imports uPlot (ADR-035 #10).
 *
 * @packageDocumentation
 */
import uPlot from 'uplot';
import type { Series } from '#lib/api/types.ts';
import type { Band } from './series.ts';
import { formatInstant } from '#lib/format/time.ts';
import { seriesColor, withAlpha, type Palette } from './palette.ts';

/** The letter drawn on each kind of marker band. */
export const MARKER_LETTER: Record<Band['kind'], string> = {
	gap: 'G',
	baseline: 'B',
	restart: 'R',
	discontinuity: 'D',
	partial: 'P',
	collector: 'C',
	over_capacity: 'O'
};

/** Dash patterns per position, so two collectors' lines differ without colour. */
export const POSITION_DASH: number[][] = [[], [2, 3], [10, 3, 2, 3]];

/** Opacity of a peak's line. A lighter one falls under 3 to 1 on a light theme (WCAG 1.4.11, E.72). */
export const PEAK_ALPHA = 0.9;

/** A chart's options; the canvas gives the width. */
export type ChartOptions = Omit<uPlot.Options, 'width'>;

/**
 * Options that look the draw hooks, the scale ranges and the legend's words up at each draw.
 *
 * uPlot keeps the options it is built with, and a refresh only swaps the
 * data. Without this, an open page would go on drawing the first answer's
 * quality markers, capacity lines, scale, and the time of its newest value.
 *
 * @param current - Returns the options as they are now.
 * @returns The options to build the chart with.
 */
export function liveOptions(current: () => ChartOptions): ChartOptions {
	const built = current();
	const scales = Object.entries(built.scales ?? {}).map(([key, scale]) => {
		if (typeof scale.range !== 'function') return [key, scale] as const;
		const range: uPlot.Range.Function = (...at) =>
			(current().scales?.[key]?.range as uPlot.Range.Function)(...at);
		return [key, { ...scale, range }] as const;
	});
	const series = built.series.map((s, i) => {
		if (typeof s.value !== 'function') return s;
		const value: uPlot.Series.Value = (...at) => {
			const now = current().series[i]?.value;
			return typeof now === 'function' ? now(...at) : '—';
		};
		return { ...s, value };
	});
	return {
		...built,
		series,
		scales: Object.fromEntries(scales),
		hooks: {
			...built.hooks,
			drawClear: [(u) => current().hooks?.drawClear?.forEach((draw) => draw?.(u))],
			draw: [(u) => current().hooks?.draw?.forEach((draw) => draw?.(u))]
		}
	};
}

/**
 * Identify a chart's series and colours, so a refresh with the same ones only swaps its data.
 *
 * @param o - Options.
 * @returns Labels, dash patterns, scales, colours, and the room of the axes joined.
 */
export function layoutOf(o: ChartOptions): string {
	return JSON.stringify([
		o.series.map((s) => [s.label, s.dash, s.scale, s.stroke]),
		o.axes?.map((a) => [a.stroke, a.grid?.stroke, typeof a.size === 'number' ? a.size : null])
	]);
}

/**
 * Style one series: direction decides solid or dashed, position decides the dash rhythm.
 *
 * @param s - The API series.
 * @param index - Its index in the answer.
 * @param positions - Position names in order of first appearance.
 * @param palette - Colours.
 * @param peaks - The graph draws the peaks too, so the fill stands between the two lines.
 * @returns The uPlot series options; the chart adds the words of the legend.
 */
export function seriesStyle(
	s: Series,
	index: number,
	positions: string[],
	palette: Palette,
	peaks = false
): uPlot.Series {
	const inbound = s.metric.startsWith('in_');
	const outbound = s.metric.startsWith('out_');
	// Dropped packets have no fill, so they never read as errors (E.57).
	const drops = s.metric.endsWith('_discards');
	const dash = outbound ? [7, 4] : (POSITION_DASH[positions.indexOf(s.position)] ?? []);
	const stroke = seriesColor(s.metric, index, palette);
	return {
		label: s.label,
		stroke,
		width: 2,
		dash,
		fill: inbound && !drops && !peaks ? withAlpha(stroke, 0.12) : undefined,
		spanGaps: false
	};
}

/**
 * Style the line of the peaks: thin and never dashed, so it reads apart from the average without
 * colour. The key's entry of the average speaks for it.
 *
 * @param s - The API series that the peaks belong to.
 * @param index - Its index in the answer.
 * @param palette - Colours.
 * @returns The uPlot series options.
 */
export function peakStyle(s: Series, index: number, palette: Palette): uPlot.Series {
	return {
		label: `${s.label} peak`,
		class: 'u-quiet',
		stroke: withAlpha(seriesColor(s.metric, index, palette), PEAK_ALPHA),
		width: 1,
		spanGaps: false
	};
}

/**
 * The light fill between each average and its peak.
 *
 * @param series - The API series. All their peaks come first in the chart, so that each average is
 * drawn over them.
 * @param palette - Colours.
 * @returns uPlot bands.
 */
export function peakBands(series: readonly Series[], palette: Palette): uPlot.Band[] {
	return series.map((s, i) => ({
		series: [i + 1, series.length + i + 1],
		fill: withAlpha(seriesColor(s.metric, i, palette), 0.14)
	}));
}

/**
 * Switch the peaks of a series off and on with its average, which has the one entry in the key.
 *
 * @param count - How many series the answer has.
 * @returns A `setSeries` hook.
 */
export function peakToggle(count: number): (u: uPlot, index: number | null) => void {
	return (u, index) => {
		if (index === null || index <= count) return;
		const show = u.series[index]?.show ?? true;
		if (u.series[index - count]?.show !== show) u.setSeries(index - count, { show });
	};
}

/**
 * Build the draw hook that paints marker bands under the series.
 *
 * @param bands - Marker stretches.
 * @param palette - Colours.
 * @param letters - Draw the letter of each band's kind. The small graph of a row has no room for
 *   it: letters of bands that stand close cover each other and the line (E.59 #18).
 * @returns A `drawClear` hook.
 */
export function bandHook(bands: Band[], palette: Palette, letters = true): (u: uPlot) => void {
	return (u: uPlot) => {
		const ctx = u.ctx;
		const { top, height } = u.bbox;
		ctx.save();
		ctx.font = `${Math.round(11 * devicePixelRatio)}px ${getComputedStyle(u.root).fontFamily}`;
		// A redraw finds the axes' own alignment here.
		ctx.textAlign = 'left';
		ctx.textBaseline = 'alphabetic';
		for (const band of bands) {
			const x0 = u.valToPos(band.start, 'x', true);
			const x1 = u.valToPos(band.end, 'x', true);
			if (!Number.isFinite(x0) || !Number.isFinite(x1) || x1 <= x0) continue;
			ctx.fillStyle = band.kind === 'gap' ? palette.gap : palette.band;
			ctx.fillRect(x0, top, Math.max(x1 - x0, 1), height);
			if (!letters) continue;
			ctx.fillStyle = palette.words;
			ctx.fillText(
				MARKER_LETTER[band.kind],
				x0 + 2 * devicePixelRatio,
				top + 12 * devicePixelRatio
			);
			const room = x1 - x0 - 18 * devicePixelRatio;
			if (band.says && ctx.measureText(band.says).width <= room)
				ctx.fillText(band.says, x0 + 14 * devicePixelRatio, top + 12 * devicePixelRatio);
		}
		ctx.restore();
	};
}

/**
 * Tick labels in the display zone, 24-hour: `HH:MM`, with the date where the day changes.
 *
 * @param zone - The display zone.
 * @returns uPlot's `values` function for the time axis.
 */
export function timeTicks(zone: string): uPlot.Axis.DynamicValues {
	return (_u, splits, _ax, _space, incr) => {
		let day = '';
		return splits.map((s) => {
			const text = formatInstant(new Date(s * 1000), zone);
			if (incr >= 86400) return text.slice(0, 10);
			const date = text.slice(5, 10);
			const label = date === day ? text.slice(11, 16) : `${date} ${text.slice(11, 16)}`;
			day = date;
			return label;
		});
	};
}

/**
 * The time axis: 24-hour ticks in the display zone.
 *
 * @param palette - Colours.
 * @param zone - The display zone.
 * @returns The x axis.
 */
export function timeAxis(palette: Palette, zone = 'UTC'): uPlot.Axis {
	return {
		size: 28,
		stroke: palette.muted,
		grid: { stroke: palette.grid, width: 1 },
		ticks: { show: false },
		values: timeTicks(zone),
		space: 80
	};
}

/**
 * Convert Unix seconds to a `Date` whose fields read as wall time in `zone`.
 *
 * @param zone - The display zone.
 * @returns The converter uPlot calls for axes and the cursor.
 */
export function zonedDate(zone: string): (ts: number) => Date {
	return (ts: number) => uPlot.tzDate(new Date(ts * 1000), zone);
}
