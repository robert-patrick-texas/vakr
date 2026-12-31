/**
 * The pointer on a graph, the box of a range that is being picked, and the range in the address (12.6,
 * UI-010; Appendix E.77).
 *
 * @packageDocumentation
 */
import { expect, type Locator, type Page } from '@playwright/test';

/**
 * What the bar says of the box that is open.
 *
 * @param page - The page.
 * @returns The words; none without a box.
 */
export const words = (page: Page) => page.getByTestId('picked');

/**
 * The plot of a graph.
 *
 * @param page - The page.
 * @param graph - Its kind, such as `traffic`.
 * @returns The first such plot.
 */
export const plotOf = (page: Page, graph: string) =>
	page.locator(`[data-graph="${graph}"] [data-pick]`).first();

/**
 * The plot of the state timeline.
 *
 * @param page - The page.
 * @returns The plot.
 */
export const timeline = (page: Page) => page.locator('.frame [data-pick]');

/**
 * Put the pointer on a graph.
 *
 * @param page - The page.
 * @param plot - The graph's plot.
 * @param share - How far along the time axis, from 0 to 1.
 */
export async function pointAt(page: Page, plot: Locator, share: number): Promise<void> {
	await plot.scrollIntoViewIfNeeded();
	const { x, y, width, height } = (await plot.boundingBox()) ?? { x: 0, y: 0, width: 0, height: 0 };
	await page.mouse.move(x + width * share, y + height / 2, { steps: 4 });
}

/**
 * Click on a graph.
 *
 * @param page - The page.
 * @param plot - The graph's plot.
 * @param share - How far along the time axis, from 0 to 1.
 */
export async function clickAt(page: Page, plot: Locator, share: number): Promise<void> {
	await pointAt(page, plot, share);
	await page.mouse.down();
	await page.mouse.up();
}

/**
 * Where the box stands on every plot of the page.
 *
 * @param page - The page.
 * @returns For each plot the share of its width at both edges, to a hundredth; null for a plot without the box.
 */
export function boxes(page: Page): Promise<(number[] | null)[]> {
	return page.locator('[data-pick]').evaluateAll((plots) =>
		plots.map((plot) => {
			const [all, box] = [plot, plot.querySelector('.picked')].map((e) =>
				e?.getBoundingClientRect()
			);
			if (!all || !box) return null;
			return [box.left, box.right].map(
				(at) => Math.round(((at - all.left) / all.width) * 100) / 100
			);
		})
	);
}

/**
 * The custom range in the page's address.
 *
 * @param page - The page.
 * @returns Its length in minutes, and whether both ends are whole minutes; null for a preset.
 */
export function picked(page: Page): { minutes: number; whole: boolean } | null {
	const params = new URL(page.url()).searchParams;
	const [start, end] = ['start', 'end'].map((name) => Date.parse(params.get(name) ?? ''));
	if (!start || !end) return null;
	return { minutes: (end - start) / 60_000, whole: start % 60_000 === 0 && end % 60_000 === 0 };
}

/**
 * Wait until a graph shows the custom range that the bar says. The graphs of the range before stay on the screen
 * until the new answer is there (`query/keep.ts`), so `settled` does not wait for it.
 *
 * @param page - The page, with a custom range and no open box.
 * @param plot - The graph's plot.
 */
export async function drawn(page: Page, plot: Locator): Promise<void> {
	const custom = page.getByTestId('custom-range');
	await expect(custom).toBeVisible();
	const start = ((await custom.textContent()) ?? '').slice(0, 16);
	await expect(async () => {
		await pointAt(page, plot, 0.5);
		await page.mouse.down();
		// Past the left end the box stops at the start of the window that is drawn.
		await pointAt(page, plot, -0.02);
		const said = (await words(page).textContent({ timeout: 500 })) ?? '';
		await page.keyboard.press('Escape');
		await page.mouse.up();
		expect(said.slice(0, 16)).toBe(start);
	}).toPass();
}
