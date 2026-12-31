/**
 * The colours of vakr's graphs: read from the theme, and given to a line by what it measures
 * (UI-018, 12.6; Appendix E.70).
 *
 * A canvas cannot name a CSS variable, so its colours are read here, again after each change of
 * the theme. Every graph takes its colours from `readPalette()` or `themeColor()`.
 *
 * @example
 * ```ts
 * const stroke = seriesColor('in_errors', 0, readPalette()); // a dark red
 * ```
 *
 * @packageDocumentation
 */
import { createSubscriber } from 'svelte/reactivity';

/** Colours read from the theme that the page shows (Appendix E.70). */
export interface Palette {
	/** Traffic, packets and use. */
	inbound: string;
	outbound: string;
	errorsIn: string;
	errorsOut: string;
	/** Dropped packets. Their graph is never that of the errors: orange is close to amber. */
	dropsIn: string;
	dropsOut: string;
	other: string[];
	/** The delay of each collector, in the order of the answer (E.58 #14). */
	delay: string[];
	/** Lost probes. */
	loss: string;
	/** Steps of lost probes, from none to most. */
	lossSteps: string[];
	muted: string;
	/** Words that may stand on a marker's band, where `muted` is too faint. */
	words: string;
	grid: string;
	band: string;
	gap: string;
	smoke: string;
}

/**
 * The four colours that tell the circuits of a stack apart, and the devices of a group (E.63 #23,
 * E.79), from the first to the fourth.
 */
export const BAND_COLOURS = ['--series-3', '--series-4', '--series-6', '--series-5'];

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
		errorsIn: themeColor('--series-error-in'),
		errorsOut: themeColor('--series-error-out'),
		dropsIn: themeColor('--series-drop-in'),
		dropsOut: themeColor('--series-drop-out'),
		other: [themeColor('--series-3'), themeColor('--series-4')],
		delay: ['--series-latency-1', '--series-latency-2', '--series-4', '--series-3'].map(themeColor),
		loss: themeColor('--edge-error'),
		lossSteps: [1, 2, 3, 4].map((step) => themeColor(`--loss-scale-${step}`)),
		muted: themeColor('--ink-muted'),
		words: themeColor('--ink-secondary'),
		grid: themeColor('--chart-grid'),
		band: themeColor('--band'),
		gap: themeColor('--band-gap'),
		smoke: themeColor('--smoke')
	};
}

/**
 * The colour of one series: what it measures and its direction decide it (Appendix E.70).
 *
 * @param metric - Such as `in_bps`, `out_errors` or `in_discards`.
 * @param index - The series' index in the answer, for one without a direction.
 * @param palette - Colours.
 * @returns The colour.
 */
export function seriesColor(metric: string, index: number, palette: Palette): string {
	const inbound = metric.startsWith('in_');
	if (!inbound && !metric.startsWith('out_'))
		return palette.other[index % palette.other.length] ?? palette.muted;
	if (metric.endsWith('_errors')) return inbound ? palette.errorsIn : palette.errorsOut;
	if (metric.endsWith('_discards')) return inbound ? palette.dropsIn : palette.dropsOut;
	return inbound ? palette.inbound : palette.outbound;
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
