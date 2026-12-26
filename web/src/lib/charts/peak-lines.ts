/**
 * The drawing of the peaks over the averages of a graph (10.6, 12.6, WEB-T09; Appendix E.72).
 *
 * A thin line without a dash has the peak of each step, and a light fill reaches from the average up
 * to it. Where the traffic is bursty and the window long, that line goes up and down in nearly every
 * step. Drawn on a few pixels it is a wall, which hides the averages and the peaks of the other direction.
 * Then the fill alone shows the peaks, a little stronger.
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';
import type { Series } from '#lib/api/types.ts';
import { seriesColor, withAlpha, type Palette } from './palette.ts';

/** Opacity of a peak's line. A lighter one falls under 3 to 1 on a light theme (WCAG 1.4.11, E.72). */
export const PEAK_ALPHA = 0.9;
/** Opacity of the fill beside the line, and without it. */
const [BAND, BAND_ALONE] = [0.14, 0.3];
/** The share of the plot that the lines of the peaks may cover. */
export const MOST_INK = 1 / 3;
/** Marks a chart that has the fill alone, for the samples in its key. */
const CROWDED = 'u-crowded';

/**
 * Say how much of the plot the lines of the peaks cover: how far they go up and down on each pixel
 * of the width, against the height.
 *
 * @param u - The chart, with a scale.
 * @param count - How many of its first series are peaks.
 * @returns Such as 0.05 for some bursts in a day.
 */
export function peakInk(
	u: Pick<uPlot, 'data' | 'series' | 'scales' | 'bbox'>,
	count: number
): number {
	const { min, max } = u.scales['y'] ?? {};
	const width = u.bbox.width / devicePixelRatio;
	if (min == null || max == null || max <= min || width <= 0) return 0;
	let way = 0;
	for (let i = 1; i <= count; i += 1) {
		if (u.series[i]?.show === false) continue;
		let before: number | null = null;
		for (const value of u.data[i] ?? []) {
			if (value === undefined) continue;
			if (value !== null && before !== null) way += Math.abs(value - before);
			before = value;
		}
	}
	return way / (max - min) / width;
}

/**
 * Style the line of the peaks. The key's entry of the average speaks for it.
 *
 * @param s - The API series that the peaks belong to.
 * @param index - Its index in the answer.
 * @param palette - Colours.
 * @returns The uPlot series options.
 */
export function peakStyle(s: Series, index: number, palette: Palette): uPlot.Series {
	const stroke = withAlpha(seriesColor(s.metric, index, palette), PEAK_ALPHA);
	return {
		label: `${s.label} peak`,
		class: 'u-quiet',
		// Looked up at each drawing: a window that changes its size changes the answer.
		stroke: (u) => (isCrowded(u) ? 'transparent' : stroke),
		width: 1,
		spanGaps: false
	};
}

/**
 * Tell whether a chart shows the peaks by the fill alone.
 *
 * @param u - The chart.
 * @returns What `crowdHook` found for this drawing.
 */
function isCrowded(u: uPlot): boolean {
	return u.root.classList.contains(CROWDED);
}

/**
 * Decide before each drawing whether the lines of the peaks have the room.
 *
 * @param count - How many series the answer has.
 * @returns A `drawClear` hook.
 */
export function crowdHook(count: number): (u: uPlot) => void {
	return (u) => void u.root.classList.toggle(CROWDED, peakInk(u, count) > MOST_INK);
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
	return series.map((s, i) => {
		const colour = seriesColor(s.metric, i, palette);
		return {
			series: [i + 1, series.length + i + 1],
			fill: (u: uPlot) => withAlpha(colour, isCrowded(u) ? BAND_ALONE : BAND)
		};
	});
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
