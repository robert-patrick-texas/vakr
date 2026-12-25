/**
 * uPlot options for vakr's time-series graphs (12.6, UI-010; ADR-035 decisions 8, 10, 11).
 *
 * - The time axis and cursor use the display zone the API names
 *   (`uPlot.tzDate`), never the browser's zone silently.
 * - Inbound and outbound differ by line style as well as colour: inbound is
 *   a solid line over a light fill, outbound a dashed line without fill,
 *   so the two read apart in grayscale (12.6, WEB-T09).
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
import { createSubscriber } from 'svelte/reactivity';
import uPlot from 'uplot';
import type { Series } from '#lib/api/types.ts';
import type { Band } from './series.ts';
import { formatInstant } from '#lib/format/time.ts';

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

/** A chart's options; the canvas gives the width. */
export type ChartOptions = Omit<uPlot.Options, 'width'>;

/** Colours read from the theme that the page shows. */
export interface Palette {
	inbound: string;
	outbound: string;
	other: string[];
	/** The delay of each collector, in the order of the answer (E.58 #14). */
	delay: string[];
	/** Lost probes. */
	loss: string;
	muted: string;
	/** Words that may stand on a marker's band, where `muted` is too faint. */
	words: string;
	grid: string;
	band: string;
	gap: string;
	smoke: string;
}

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

const followTheme = createSubscriber((update) => {
	addEventListener('themechange', update);
	return () => removeEventListener('themechange', update);
});

/**
 * Read a theme's colour for a canvas, which cannot name a CSS variable itself.
 *
 * An effect or a `$derived` that calls this runs again when the page changes its theme, and
 * stops listening when its component goes.
 *
 * @param name - The variable, such as `--ink-good`.
 * @returns Its value now.
 */
export function themeColor(name: string): string {
	followTheme();
	return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

/**
 * Read the chart colours; they follow the theme as `themeColor` does.
 *
 * @returns The palette.
 */
export function readPalette(): Palette {
	return {
		inbound: themeColor('--series-in'),
		outbound: themeColor('--series-out'),
		other: [themeColor('--series-3'), themeColor('--series-4')],
		delay: ['--series-4', '--series-3', '--series-5', '--series-6'].map(themeColor),
		loss: themeColor('--edge-error'),
		muted: themeColor('--ink-muted'),
		words: themeColor('--ink-secondary'),
		grid: themeColor('--chart-grid'),
		band: themeColor('--band'),
		gap: themeColor('--band-gap'),
		smoke: themeColor('--smoke')
	};
}

/**
 * Style one series: direction decides solid or dashed, position decides the dash rhythm.
 * Dropped packets have the two other series colours, so they never read as errors (E.57).
 *
 * @param s - The API series.
 * @param index - Its index in the answer.
 * @param positions - Position names in order of first appearance.
 * @param palette - Colours.
 * @returns The uPlot series options; the chart adds the words of the legend.
 */
export function seriesStyle(
	s: Series,
	index: number,
	positions: string[],
	palette: Palette
): uPlot.Series {
	const inbound = s.metric.startsWith('in_');
	const outbound = s.metric.startsWith('out_');
	// Dropped packets share the errors graph, so they take colours of their own and no fill.
	const drops = s.metric.endsWith('_discards');
	const dash = outbound ? [7, 4] : (POSITION_DASH[positions.indexOf(s.position)] ?? []);
	const other = palette.other[drops && outbound ? 1 : drops ? 0 : index % palette.other.length];
	const stroke =
		drops || !(inbound || outbound)
			? (other ?? palette.muted)
			: inbound
				? palette.inbound
				: palette.outbound;
	return {
		label: s.label,
		stroke,
		width: 2,
		dash,
		fill: inbound && !drops ? withAlpha(stroke, 0.12) : undefined,
		spanGaps: false
	};
}

/**
 * Make a translucent version of a colour for fills.
 *
 * @param color - `#rrggbb` or any CSS colour.
 * @param alpha - Opacity, 0 to 1.
 * @returns An `rgba()` colour, or the colour unchanged when it is not `#rrggbb`.
 */
export function withAlpha(color: string, alpha: number): string {
	const m = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(color);
	if (!m) return color;
	const [r, g, b] = [m[1], m[2], m[3]].map((h) => parseInt(h ?? '0', 16));
	return `rgba(${r}, ${g}, ${b}, ${alpha})`;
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
