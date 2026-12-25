/**
 * A page for any device never shows one device's data, typed text or open box under another's name (UI-015,
 * MPOS-008, STATE-005; Appendix E.63 #2, #8, #14).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { makePage, section, sectionOf, watchGraphs } from './pages-support.ts';
import { expect, settled, test } from './support.ts';

/**
 * Hold some answers of the API for a while.
 *
 * @param page - The page.
 * @param path - Which ones.
 * @param ms - How long.
 */
async function hold(page: Page, path: string, ms: number): Promise<void> {
	await page.route(path, async (route) => {
		await new Promise((done) => setTimeout(done, ms));
		await route.continue().catch(() => undefined);
	});
}

test('UI-015, E.63 #8: the ping of the device before never stands under the new name', async ({
	page,
	campus
}) => {
	const { devices } = campus.fixtures;
	const made = await makePage(
		page,
		campus.url,
		[section('ping_graph', 'Ping'), section('key_figures', 'Figures')],
		{ about: 'device' }
	);
	await page.goto(`${campus.url}/dashboards/${made.id}?device=${devices['hou-rtr-01']}`);
	const ping = sectionOf(page, 'Ping');
	await expect(ping.locator('canvas').first()).toBeVisible();
	await hold(page, '**/history/reachability*', 2_500);
	await page.getByRole('link', { name: 'Next device, hou-rtr-02' }).click();
	await expect(
		page.getByRole('navigation', { name: 'Device of this page' }).locator('b')
	).toHaveText('hou-rtr-02');
	await expect(ping.locator('[data-state="loading"]')).toBeVisible();
	await expect(ping.locator('canvas')).toHaveCount(0);
	await expect(ping.locator('canvas').first()).toBeVisible();
	await expect(ping.locator('.u-legend').first()).toContainText(/Delay:?\s*2\d\d/);
	// The page's own answer is held as well: the values go, and the way to the next device stays.
	await hold(page, `**/dashboards/${made.id}/view*`, 1_500);
	await page.getByRole('link', { name: /^Next device, / }).click();
	await expect(page.getByTestId('no-device-yet')).toHaveText('Loading the device…');
	await expect(page.locator('[data-section]')).toHaveCount(0);
	await expect(page.getByRole('link', { name: /^Next/ })).toBeFocused();
	await expect(page.getByTestId('no-device-yet')).toHaveCount(0);
});

test('STATE-005, E.63 #8: a state chosen for one device does not go to the next one', async ({
	page,
	campus
}) => {
	const { devices } = campus.fixtures;
	const made = await makePage(page, campus.url, [section('head', 'Head')], { about: 'device' });
	const open = (name: string) =>
		page.goto(`${campus.url}/dashboards/${made.id}?device=${devices[name]}`);
	// Both answers are in the browser, so nothing is taken away on the way between them.
	await open('hou-rtr-01');
	await page.getByRole('link', { name: 'Next device, hou-rtr-02' }).click();
	await expect(page.locator('.device-header h3')).toHaveText('hou-rtr-02');
	const head = sectionOf(page, 'Head');
	await head.getByRole('button', { name: 'Set state' }).click();
	await head.locator('select').first().selectOption('disabled');
	await expect(head.getByRole('button', { name: 'Save state' })).toBeVisible();
	// Nothing is saved by leaving, so the page asks first.
	page.once('dialog', (dialog) => void dialog.accept());
	await page.getByRole('link', { name: 'Previous device, hou-rtr-01' }).click();
	await expect(page.locator('.device-header h3')).toHaveText('hou-rtr-01');
	await expect(head.getByRole('button', { name: 'Save state' })).toBeHidden();
	await expect(head.getByRole('button', { name: 'Set state' })).toHaveAttribute(
		'aria-expanded',
		'false'
	);
	await expect(head.locator('select')).toHaveCount(0);
});

test('E.63 #2, #3: every section waits until it is near the window, and a reader’s choice stays', async ({
	page,
	campus
}) => {
	test.slow();
	const looks = 'radar usual delay_loss map bars columns dots strips'.split(' ');
	const many = Array.from({ length: 24 }, (_, n) =>
		section('devices', `Plot ${n}`, { look: looks[n % looks.length], height: 'low' })
	);
	const made = await makePage(page, campus.url, many);
	const seen = watchGraphs(page);
	await page.setViewportSize({ width: 1351, height: 640 });
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	const first = sectionOf(page, 'Plot 0');
	await expect(first.locator('[data-mark]').first()).toBeVisible();
	await settled(page);
	expect(seen.asked.length).toBeLessThanOrEqual(4);
	await expect(page.locator('[data-section] [data-plot]')).not.toHaveCount(24);
	await first.getByRole('button', { name: 'West' }).click();
	await expect(first.getByRole('button', { name: 'West' })).toHaveAttribute('aria-pressed', 'true');
	for (const n of [6, 12, 18, 23]) {
		await sectionOf(page, `Plot ${n}`).scrollIntoViewIfNeeded();
		await settled(page);
	}
	await expect(first.locator('[data-plot]')).toHaveCount(0); // far away: it asks nothing any more
	expect(seen.most).toBeLessThanOrEqual(4);
	await page.evaluate(() => window.scrollTo(0, 0));
	await expect(first.locator('[data-mark]').first()).toBeVisible();
	await expect(first.getByRole('button', { name: 'West' })).toHaveAttribute('aria-pressed', 'true');
});
