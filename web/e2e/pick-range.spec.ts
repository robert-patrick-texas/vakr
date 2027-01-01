/**
 * A range that is picked on a graph of an interface or a device (UI-002, UI-003, UI-010, UI-011, UI-017, 12.6;
 * Appendix E.77): on the graphs, the state timeline and the ping strips, with the browser's Back.
 *
 * @packageDocumentation
 */
import { boxes, clickAt, drawn, picked, plotOf, pointAt, timeline, words } from './pick-support.ts';
import { expect, fixtures, settled, signIn, test } from './support.ts';

const INTERFACE = () => `/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}`;

test('E.77 #1, #2, #6, #7: two clicks on a graph set the range of all graphs, and Back undoes it', async ({
	page
}) => {
	await signIn(page);
	await page.goto(`${INTERFACE()}?range=6h&view=three`);
	await settled(page);
	const traffic = plotOf(page, 'traffic');
	await clickAt(page, traffic, 0.25);
	await expect(words(page)).toHaveText(/^\d{4}-\d\d-\d\d \d\d:\d\d to the next click$/);
	await pointAt(page, traffic, 0.5);
	await expect(words(page)).toHaveText(
		/ \d\d:\d\d to ((\d{4}-)?\d\d-\d\d )?\d\d:\d\d, 1 h (29|30|31) min$/
	);
	// Traffic, use, errors, drops, packets and the states: one box, at one place.
	const shown = await boxes(page);
	expect(shown).toHaveLength(6);
	expect(new Set(shown.map(String))).toEqual(new Set(['0.25,0.5']));
	expect(picked(page)).toBeNull();
	// The second click is on another graph of the page.
	await clickAt(page, plotOf(page, 'packets'), 0.75);
	await expect(page).toHaveURL(/start=.*end=.*view=three/);
	await expect(words(page)).toHaveCount(0);
	expect(await boxes(page)).toEqual(shown.map(() => null));
	const range = picked(page);
	expect(range?.whole).toBe(true);
	expect(Math.abs((range?.minutes ?? 0) - 180)).toBeLessThanOrEqual(1);
	const custom = page.getByTestId('custom-range');
	await expect(custom).toHaveText(
		/ \d\d:\d\d to ((\d{4}-)?\d\d-\d\d )?\d\d:\d\d, (3 h( 1 min)?|2 h 59 min)$/
	);
	await expect(page.getByRole('button', { name: 'Custom…' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	// The new window is that of a graph like any other: a person drills in again, and comes back step by step.
	await drawn(page, traffic);
	await clickAt(page, traffic, 0.1);
	await clickAt(page, traffic, 0.6);
	await expect.poll(() => Math.round((picked(page)?.minutes ?? 0) / 10)).toBe(9);
	await page.goBack();
	await expect.poll(() => picked(page)).toEqual(range);
	await page.goBack();
	await expect(page).toHaveURL(/range=6h&view=three$/);
	await expect(custom).toHaveCount(0);
	await expect(page.getByRole('button', { name: '6h', exact: true })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
});

test('E.77 #1, #3, UI-002: a drag on the state timeline from right to left sets the range', async ({
	page
}) => {
	await signIn(page);
	await page.goto(`${INTERFACE()}?range=24h&view=three`);
	await settled(page);
	await pointAt(page, timeline(page), 0.75);
	await page.mouse.down();
	await pointAt(page, timeline(page), 0.5);
	expect(new Set((await boxes(page)).map(String))).toEqual(new Set(['0.5,0.75']));
	expect(picked(page)).toBeNull();
	await page.mouse.up();
	await expect.poll(() => Math.abs((picked(page)?.minutes ?? 0) - 360)).toBeLessThanOrEqual(3);
	await expect(page.getByTestId('announcer')).toHaveText(/^Range \d{4}-.*, (6 h|5 h)/);
	await page.goBack();
	await expect(page).toHaveURL(/range=24h/);
});

test('E.77 #4, #5, #9, UI-016: Escape, Cancel, a short box and other buttons change nothing', async ({
	page
}) => {
	await signIn(page);
	await page.goto(`${INTERFACE()}?range=6h&view=three`);
	await settled(page);
	const [traffic, address] = [plotOf(page, 'traffic'), page.url()];
	const moment = page.getByTestId('moment');
	await clickAt(page, traffic, 0.2);
	await pointAt(page, traffic, 0.6);
	await page.keyboard.press('Escape');
	await expect(words(page)).toHaveCount(0);
	await expect(moment).toBeVisible();
	// Escape in the middle of a drag: letting go sets nothing.
	await page.mouse.down();
	await pointAt(page, traffic, 0.8);
	await page.keyboard.press('Escape');
	await page.mouse.up();
	await expect(words(page)).toHaveCount(0);
	await clickAt(page, traffic, 0.2);
	await page.getByRole('button', { name: 'Cancel', exact: true }).click();
	await expect(words(page)).toHaveCount(0);
	const slider = page.getByRole('slider', { name: 'Read values point by point' });
	await expect(slider).toBeFocused();
	await clickAt(page, traffic, 0.2);
	await page.getByRole('button', { name: 'Cancel', exact: true }).focus();
	await page.keyboard.press('Escape');
	await expect(words(page)).toHaveCount(0);
	await expect(slider).toBeFocused();
	// The right button opens the browser's menu for the picture, and no box.
	await pointAt(page, traffic, 0.4);
	await page.mouse.click(300, 1, { button: 'right' });
	await traffic.dispatchEvent('pointerdown', { button: 2, pointerType: 'mouse' });
	await expect(words(page)).toHaveCount(0);
	await clickAt(page, traffic, 0.5);
	await clickAt(page, traffic, 0.5);
	await expect(page.getByTestId('time-bar').getByRole('alert')).toHaveText(
		'Too short: a range is at least 1 minute.'
	);
	expect(page.url()).toBe(address);
	// A preset ends a box, and the sentence with it.
	await clickAt(page, traffic, 0.5);
	await expect(page.getByTestId('time-bar').getByRole('alert')).toHaveCount(0);
	await page.getByRole('button', { name: '1h', exact: true }).click();
	await expect(words(page)).toHaveCount(0);
	await expect(page).toHaveURL(/range=1h/);
});

test('E.77 #10, UI-013: a refresh moves the graphs and leaves the box at its times', async ({
	page
}) => {
	let ahead = 0;
	await page.route(/\/api\/v1\/interfaces\/[^/]+\/history\/traffic/, async (route) => {
		const response = await route.fetch();
		const json = (await response.json()) as { window: { start: string; end: string } };
		for (const end of ['start', 'end'] as const)
			json.window[end] = new Date(Date.parse(json.window[end]) + ahead).toISOString();
		await route.fulfill({ response, json });
	});
	await signIn(page);
	await page.clock.install();
	await page.goto(`${INTERFACE()}?range=6h&view=three`);
	await settled(page);
	const traffic = plotOf(page, 'traffic');
	await clickAt(page, traffic, 0.5);
	await pointAt(page, traffic, 0.75);
	const said = (await words(page).textContent()) ?? '';
	expect((await boxes(page))[0]).toEqual([0.5, 0.75]);
	ahead = 90 * 60_000; // a quarter of the window
	await page.clock.runFor('05:01');
	await expect.poll(async () => (await boxes(page))[0]).toEqual([0.25, 0.5]);
	await expect(words(page)).toHaveText(said);
});

test('E.77 #6: a pick of the whole custom range again changes nothing, and adds no entry to the history', async ({
	page
}) => {
	await signIn(page);
	await page.goto(`${INTERFACE()}?range=6h&view=three`);
	await settled(page);
	const traffic = plotOf(page, 'traffic');
	await clickAt(page, traffic, 0.25);
	await clickAt(page, traffic, 0.75);
	await expect.poll(() => picked(page)).not.toBeNull();
	await drawn(page, traffic);
	const now = () => page.evaluate(() => [location.href, history.length]);
	const before = await now();
	await clickAt(page, traffic, 0);
	await clickAt(page, traffic, 0.9999);
	await expect(words(page)).toHaveCount(0);
	await expect(page.getByTestId('time-bar').getByRole('alert')).toHaveCount(0);
	expect(await now()).toEqual(before);
});

test('E.77 #6, #8, UI-003, UI-017: a device page has it on the ping and the delay, and keeps its list', async ({
	page
}) => {
	await signIn(page);
	await page.goto('/devices?sort=name');
	await settled(page);
	await page.getByRole('link', { name: 'core1', exact: true }).click();
	const steps = page.getByRole('navigation', { name: 'The list you came from' });
	await expect(steps).toBeVisible();
	await settled(page);
	const [place, address] = [(await steps.textContent()) ?? '', page.url()];
	await clickAt(page, page.locator('[data-track="ping"] [data-pick]').first(), 0.25);
	const delay = plotOf(page, 'delay');
	await pointAt(page, delay, 0.75);
	const shown = await boxes(page);
	expect(shown.length).toBeGreaterThan(1);
	expect(new Set(shown.map(String))).toEqual(new Set(['0.25,0.75']));
	await clickAt(page, delay, 0.75);
	await expect.poll(() => Math.abs((picked(page)?.minutes ?? 0) - 720)).toBeLessThanOrEqual(3); // of 24 hours
	// The page is still the one that the list opened, also after a reload.
	await page.reload();
	await settled(page);
	await expect(steps).toHaveText(place);
	await page.goBack();
	await expect(page).toHaveURL(address);
	await expect(steps).toHaveText(place);
	await page.goBack();
	await expect(page).toHaveURL(/\/devices\?sort=name$/);
	// The steps of colour have the box too.
	await page.goForward();
	await settled(page);
	await page.getByRole('button', { name: 'Colour' }).click();
	await clickAt(page, page.locator('[data-track="shades"] [data-pick]').first(), 0.5);
	await expect(words(page)).toBeVisible();
	// Another drawing, as another view, keeps the box; the page of another device does not.
	await page.getByRole('button', { name: 'Line', exact: true }).click();
	await expect(words(page)).toBeVisible();
	await steps.getByRole('link', { name: /Next/ }).click();
	await settled(page);
	await expect(words(page)).toHaveCount(0);
});
