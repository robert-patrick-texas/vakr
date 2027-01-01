/**
 * Helpers of the tests of the delay of a group: what they change in the answers, its key and its lines
 * (Appendix E.79).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { sectionOf } from './pages-support.ts';
import { rewrite } from './support.ts';

/** The route that reads the pings of several devices. */
export const REACHABILITY = /\/devices\/history\/reachability$/;

/** What the tests change in the answer about several devices. */
export interface Pings {
	devices: {
		device: string;
		available: boolean;
		reason: string | null;
		positions: { position: string; median: Points; loss: Points; probes: unknown[] }[];
	}[];
}
interface Points {
	points: { value: number | null }[];
	interval_seconds: number;
}

/**
 * Choose devices by their names.
 *
 * @param texts - Names or patterns.
 * @returns The terms of a selection.
 */
export const named = (...texts: string[]) => ({
	devices: texts.map((text) => ({ by: 'pattern', text, without: false }))
});

/**
 * Give each device a delay of its own: in the seed nearly all have the same.
 *
 * @param page - The page, before it asks.
 * @param factors - How many times slower a device is than the seed has it, by its name.
 */
export async function spread(page: Page, factors: Record<string, number>): Promise<void> {
	await rewrite(page, REACHABILITY, (json: Pings) => {
		for (const { device, positions } of json.devices)
			for (const p of positions.flatMap((one) => one.median.points))
				if (p.value !== null) p.value *= factors[device] ?? 1;
	});
}

/**
 * The names in the key of a section, with the words after each.
 *
 * @param page - The page.
 * @param title - The section's title.
 * @returns The entries.
 */
export const keyOf = (page: Page, title: string) =>
	sectionOf(page, title).locator('.u-legend .u-series:not(.u-quiet)');

/** A number on a line: its place on the canvas and the size of its letters, in CSS pixels. */
export interface Written {
	x: number;
	y: number;
	size: number;
}

/**
 * Keep the numbers that the page writes on the lines of its graphs, for `numbersOn`.
 *
 * @param page - The page, before it opens.
 */
export async function keepNumbers(page: Page): Promise<void> {
	await page.addInitScript(() => {
		const write = CanvasRenderingContext2D.prototype.fillText;
		CanvasRenderingContext2D.prototype.fillText = function (text, x, y) {
			// The axes write numbers too, and no bold ones.
			const size = /^600 ([\d.]+)px/.exec(this.font)?.[1];
			const { dataset } = this.canvas;
			const known = JSON.parse(dataset['numbers'] ?? '{}') as Record<string, Written>;
			const [left, top, letters] = [x, y, Number(size)].map((v) => v / devicePixelRatio);
			if (size) dataset['numbers'] = JSON.stringify({ ...known, [text]: { x: left, y: top, size: letters } }); // prettier-ignore
			write.call(this, text, x, y);
		};
	});
}

/**
 * The numbers on the lines of a group.
 *
 * @param page - The page, after `keepNumbers`.
 * @param title - The section's title.
 * @returns Each number with its place.
 */
export async function numbersOn(page: Page, title: string): Promise<Record<string, Written>> {
	const canvas = sectionOf(page, title).locator('[data-graph="group-delay"] canvas');
	return JSON.parse((await canvas.getAttribute('data-numbers')) ?? '{}') as Record<string, Written>;
}

/**
 * Count the pixels of a graph that have the pure colour of a line.
 *
 * @param page - The page.
 * @param place - The line's place in the key, from 0.
 * @param part - Where on the time axis to look, as shares of the window.
 * @returns How many there are.
 */
export async function inkOf(
	page: Page,
	place: number,
	part: readonly [number, number] = [0, 1]
): Promise<number> {
	const graph = page.locator('[data-graph="group-delay"] .canvas').first();
	return graph.evaluate(
		(host, { k, from, to }) => {
			const canvas = host.querySelector('canvas');
			const ctx = canvas?.getContext('2d');
			const plot = host.querySelector('.u-over')?.getBoundingClientRect();
			const stroke = host.querySelectorAll('.sample-line')[k]?.getAttribute('stroke') ?? '';
			if (!canvas || !ctx || !plot) return -1;
			const wanted = [1, 3, 5].map((at) => parseInt(stroke.slice(at, at + 2), 16));
			const box = canvas.getBoundingClientRect();
			const x = (share: number) =>
				Math.round(((plot.left - box.left + share * plot.width) / box.width) * canvas.width);
			const { data } = ctx.getImageData(x(from), 0, x(to) - x(from), canvas.height);
			let found = 0;
			for (let i = 0; i < data.length; i += 4)
				if (wanted.every((v, c) => Math.abs(v - (data[i + c] ?? 0)) < 3)) found += 1;
			return found;
		},
		{ k: place, from: part[0], to: part[1] }
	);
}
