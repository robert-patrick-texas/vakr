/**
 * The page of combined interfaces does not move while another range loads (UI-004, UI-013; Appendix E.80 #1).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { combinedPage, holding, knownTraffic } from './combined-support.ts';
import { expect, settled, test } from './support.ts';

/**
 * Watch the place of the table under the graphs, with every answer held back.
 *
 * @param page - The page, before it asks.
 * @returns Chooses another range, and expects the table to stay; it takes the number of canvases.
 */
async function roomOf(page: Page) {
	const hold = await holding(page, /\/history\/(traffic|errors|packets|volume)/);
	const volume = page.getByTestId('volume');
	const top = async () => (await volume.boundingBox())?.y ?? NaN;
	const graphs = page.locator('[data-graph] canvas');
	return async (many: number, range: string) => {
		await expect(graphs).toHaveCount(many);
		await settled(page);
		const before = await top();
		hold.on = true;
		await page.getByRole('button', { name: range, exact: true }).click();
		await expect(page.getByText(/^Loading (traffic|errors)…$/).first()).toBeVisible();
		await expect(volume.locator('caption')).toContainText('loading…');
		// The room is in whole pixels.
		expect(Math.abs((await top()) - before)).toBeLessThan(1);
		hold.on = false;
		await expect(graphs).toHaveCount(many);
	};
}

test('UI-004, E.80 #1: the graphs keep their room while another range loads, in each drawing', async ({
	page,
	campus
}) => {
	await knownTraffic(page, campus, { down: null, oneWay: 1 });
	const keepsRoom = await roomOf(page);
	const traffic = await combinedPage(page, campus, { look: 'traffic' });
	await page.goto(`${campus.url}/dashboards/${traffic.id}?range=1h`);
	await keepsRoom(1, '6h');
	await page.getByRole('button', { name: 'Stacked' }).click();
	await keepsRoom(2, '24h');
	await page.getByRole('button', { name: 'Each alone' }).click();
	await keepsRoom(4, '7d');
	// A line above the graphs goes with the old range, and leaves its room.
	const errors = await combinedPage(page, campus, { look: 'errors' });
	await page.goto(`${campus.url}/dashboards/${errors.id}?range=1h`);
	await expect(page.getByText(/^No count of drops in one direction/)).toBeVisible();
	await keepsRoom(2, '6h');
});

test('UI-013, E.80 #1: the figures and the lines keep their room too, when a circuit is down and an answer came late', async ({
	page,
	campus
}) => {
	await knownTraffic(page, campus, { down: 2, oneWay: 1 });
	const late = await holding(page, /\/history\/packets/);
	late.on = true;
	const keepsRoom = await roomOf(page);
	const made = await combinedPage(page, campus);
	await page.setViewportSize({ width: 1024, height: 900 });
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	// The line stands before the last answer is there.
	await expect(page.getByText(/^No count of drops in one direction/)).toBeVisible();
	await expect(page.getByTestId('sum-figures')).toContainText('at least 700 Mbit/s (3 of 4)');
	late.on = false;
	await keepsRoom(5, '6h');
});
