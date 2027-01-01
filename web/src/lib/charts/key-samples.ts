/**
 * A short sample of each line in a graph's key, so that nobody has to tell the lines by their colour
 * (12.6, UI-011, WEB-T09; Appendix E.72).
 *
 * The chart library draws a coloured square for each series. Here a small picture takes its place: the
 * line with its own dash, and where the graph has peaks, the thin line over it and the light fill
 * between the two. It takes the room of the square. Styles are attributes, which the
 * content security policy allows.
 *
 * @packageDocumentation
 */
import type uPlot from 'uplot';

/** One line of a graph. */
export interface LineSample {
	/** Its index in the chart. */
	series: number;
	stroke: string;
	dash: readonly number[];
	/** The colour of its peaks, where the graph has them. */
	peak: string | null;
	/** The number that stands on the line too (`line-numbers.ts`). */
	number?: number;
}

const SVG = 'http://www.w3.org/2000/svg';
const [WIDTH, HEIGHT] = [15, 12];

/**
 * Make an element of a picture.
 *
 * @param name - Such as `line`.
 * @param attributes - Its attributes.
 * @returns The element.
 */
function shape(name: string, attributes: Record<string, string | number>): SVGElement {
	const made = document.createElementNS(SVG, name);
	for (const [key, value] of Object.entries(attributes)) made.setAttribute(key, String(value));
	return made;
}

/**
 * Draw the sample of one line.
 *
 * @param line - The line.
 * @returns The picture. The words beside it name the series, so a screen reader passes it over.
 */
export function drawSample(line: LineSample): SVGElement {
	const y = line.peak ? 10 : 6;
	const box = shape('svg', { width: WIDTH, height: HEIGHT, 'aria-hidden': 'true' });
	const across = { x1: 0, x2: WIDTH };
	if (line.peak)
		box.append(
			shape('rect', { class: 'sample-band', y: 2, width: WIDTH, height: 8, fill: line.stroke }),
			shape('line', { class: 'sample-peak', ...across, y1: 2, y2: 2, stroke: line.peak })
		);
	box.append(
		shape('line', {
			class: 'sample-line',
			...across,
			y1: y,
			y2: y,
			stroke: line.stroke,
			'stroke-width': 2,
			'stroke-dasharray': line.dash.join(' ') || 'none'
		})
	);
	return box;
}

/**
 * Put the samples into the key when the chart is made.
 *
 * @param lines - The lines that the key names.
 * @returns An `init` hook. A chart without a key has no place for them.
 */
export function sampleHook(lines: readonly LineSample[]): (u: uPlot) => void {
	return (u) => {
		const rows = u.root.querySelectorAll('.u-legend .u-series');
		for (const line of lines) {
			const marker = rows[line.series]?.querySelector('.u-marker');
			marker?.replaceChildren(drawSample(line));
			if (line.number === undefined) continue;
			const number = document.createElement('span');
			number.className = 'line-number';
			number.textContent = `${line.number} `; // the space parts it from the name when it is read aloud
			marker?.before(number);
		}
	};
}
