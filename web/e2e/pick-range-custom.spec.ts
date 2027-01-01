/**
 * A range that is picked on a custom page and in its editor (UI-004, UI-010, UI-011, DB-003; Appendix E.77): every kind of
 * graph has it, and nothing that is typed is lost.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { makePage, section } from './pages-support.ts';
import { newDashboard } from './dashboards-support.ts';
import { newToken, setUp, shown } from './kiosk-support.ts';
import { boxes, clickAt, picked, plotOf, pointAt, timeline, words } from './pick-support.ts';
import { expect, fixtures, settled, test } from './support.ts';

test('E.77 #6, #8, UI-004: a custom page has it on graphs, cards, bands and strips', async ({
	page,
	campus
}) => {
	const { interfaces, devices } = campus.fixtures;
	const chosen = { which: 'chosen', interfaces: [interfaces['core1/Gi0/0/1']] };
	const made = await makePage(
		page,
		campus.url,
		[
			section('interface_graphs', 'Traffic', { look: 'traffic', height: 'low', ...chosen }),
			section('pinned_interfaces', 'Cards', { interfaces: chosen.interfaces }),
			section('interface_graphs', 'State', { look: 'state', ...chosen }),
			section('ping_strips', 'Ping'),
			section('bands', 'Bands', { interfaces: chosen.interfaces })
		],
		{ about: 'device' }
	);
	await page.setViewportSize({ width: 1400, height: 2400 });
	await page.goto(`${campus.url}/dashboards/${made.id}?device=${devices['core1']}&range=6h`);
	await settled(page);
	const traffic = plotOf(page, 'traffic');
	await expect(traffic).toBeVisible();
	await expect(page.locator('[data-pick]')).toHaveCount(6); // two strips
	await clickAt(page, traffic, 0.25);
	await pointAt(page, timeline(page), 0.75);
	const drawn = await boxes(page);
	expect(drawn.every((box) => box !== null)).toBe(true);
	await clickAt(page, timeline(page), 0.75);
	await expect.poll(() => picked(page)?.minutes).toBe(180); // the window of a custom page has whole minutes
	await expect(page).toHaveURL(new RegExp(`device=${devices['core1']}`));
	await page.goBack();
	await expect(page).toHaveURL(/range=6h/);
	expect(picked(page)).toBeNull();
});

/**
 * Make a page for any device, with a head and the ping.
 *
 * @param page - The browser's page.
 * @param base - The server.
 * @returns The page's address.
 */
async function pingPage(page: Page, base: string): Promise<string> {
	const parts = [section('head', 'Head'), section('ping_strips', 'Ping')];
	return `${base}/dashboards/${(await makePage(page, base, parts, { about: 'device' })).id}`;
}
const stripOf = (page: Page) => page.locator('[data-track="ping"] [data-pick]').first();

/**
 * Pick the middle half of 6 hours on the ping strip.
 *
 * @param page - The page.
 */
async function pickHalf(page: Page): Promise<void> {
	await settled(page);
	await clickAt(page, stripOf(page), 0.25);
	await clickAt(page, stripOf(page), 0.75);
	await expect.poll(() => picked(page)?.minutes).toBe(180);
}

test('E.77 #6, UI-011: a pick and Back keep the draft of the page editor, and ask nothing', async ({
	page,
	campus
}) => {
	const asked: string[] = [];
	page.on('dialog', async (dialog) => {
		asked.push(dialog.message());
		await dialog.dismiss();
	});
	const at = await pingPage(page, campus.url);
	await page.goto(`${at}/edit?device=${campus.fixtures.devices['core1']}&range=6h`);
	const name = page.getByLabel('Name', { exact: true });
	await name.fill('typed and not saved');
	await pickHalf(page);
	await expect(name).toHaveValue('typed and not saved');
	await page.goBack();
	await expect(page).toHaveURL(/range=6h/);
	await expect(name).toHaveValue('typed and not saved');
	expect(asked).toEqual([]);
});

test('E.62 #24, E.77 #6: Back with half a sentence stays and sends nothing, after a pick and after a search', async ({
	page,
	campus
}) => {
	const { devices } = campus.fixtures;
	const sent: string[] = [];
	page.on('request', (r) => {
		if (!['GET', 'HEAD'].includes(r.method())) sent.push(r.postData() ?? r.method());
	});
	const comment = page.getByLabel('Comment of core1', { exact: true });
	/** Type half a sentence, press Back, and find everything as it was. */
	const halfAndBack = async () => {
		await settled(page);
		await page.getByRole('button', { name: /^Change comment of/ }).click();
		await comment.fill('half a sen');
		const [here, before] = [page.url(), sent.length];
		await page.evaluate(() => history.back());
		await expect(page.getByTestId('page-waits')).toHaveText(
			'This page stays open: the text is not saved.'
		);
		await expect(page).toHaveURL(here);
		await expect(comment).toHaveValue('half a sen');
		expect(sent.slice(before)).toEqual([]);
	};
	const at = await pingPage(page, campus.url);
	await page.goto(`${at}?device=${devices['core1']}&range=6h`);
	await pickHalf(page);
	await halfAndBack();
	const before = sent.length;
	await page.getByRole('button', { name: 'Leave without saving' }).click();
	await expect(page).toHaveURL(/range=6h/);
	await expect(comment).toHaveCount(0); // the page is the same one, and the text is given up
	await expect(page.getByRole('button', { name: /^Change comment of/ })).toBeFocused();
	expect(sent.slice(before)).toEqual([]);
	// The same device at another range, by a search: the browser would take the keyboard out of the box.
	await page.goto(`${campus.url}/devices/${devices['core1']}?range=6h`);
	await settled(page);
	await page.getByRole('searchbox').first().fill('core1');
	await page.keyboard.press('Enter');
	await expect(page).toHaveURL(new RegExp(`/devices/${devices['core1']}$`));
	await halfAndBack();
	await comment.press('Escape');
});

test('E.77 #4, E.63 #8: another device or another page closes the box, also one that was read before', async ({
	page,
	campus
}) => {
	const at = [await pingPage(page, campus.url), await pingPage(page, campus.url)];
	const query = `?device=${campus.fixtures.devices['hou-acc-10']}&range=6h`;
	const open = async () => {
		await settled(page);
		await clickAt(page, stripOf(page), 0.25);
		await pointAt(page, stripOf(page), 0.6);
		await expect(words(page)).toBeVisible();
	};
	const next = page.getByRole('link', { name: 'Next device, hou-acc-11' });
	await page.goto(`${at[0]}${query}`);
	await next.click();
	// The first device's page is settled too: without this the way back could leave it.
	await expect(page.locator('.device-header h3')).toHaveText('hou-acc-11');
	await settled(page);
	await page.goBack(); // both devices are read now
	await open();
	await next.click();
	await expect(page.locator('.device-header h3')).toHaveText('hou-acc-11');
	await expect(words(page)).toHaveCount(0);
	expect((await boxes(page)).every((box) => box === null)).toBe(true);
	// In the editor, whose bar stays while the preview reads the other device.
	await page.goto(`${at[0]}/edit${query}`);
	await open();
	await next.click();
	await expect(page.getByRole('link', { name: 'Next device, hou-acc-12' })).toBeVisible();
	await expect(words(page)).toHaveCount(0);
	// From one page to another that is read already, on the browser's own way.
	await page.goto(`${at[0]}${query}`);
	await settled(page);
	await page.evaluate((to) => {
		const link = Object.assign(document.createElement('a'), { href: to, textContent: 'Other' });
		document.querySelector('main')?.prepend(link);
	}, `${at[1]}${query}`);
	await page.getByRole('link', { name: 'Other', exact: true }).click();
	await expect(page).toHaveURL(`${at[1]}${query}`);
	await settled(page);
	await page.goBack();
	await expect(page).toHaveURL(`${at[0]}${query}`);
	await open();
	await page.goForward();
	await expect(page).toHaveURL(`${at[1]}${query}`);
	await expect(words(page)).toHaveCount(0);
});

test('E.77 #8, UI-013: on a wall display a click on a graph opens no box', async ({
	page,
	request
}) => {
	const interfaces = [fixtures().interfaces['core1/Gi0/0/1']];
	const { id } = await newDashboard(request, [
		section('interface_graphs', 'Traffic', { which: 'chosen', interfaces })
	]);
	const { token } = await newToken(request);
	await setUp(page, token);
	await page.goto(`/kiosk/dashboard/${id}`);
	await shown(page);
	const traffic = plotOf(page, 'traffic');
	await clickAt(page, traffic, 0.25);
	await pointAt(page, traffic, 0.75);
	expect(await boxes(page)).toEqual([null]);
	await expect(traffic).not.toHaveCSS('cursor', 'crosshair');
	await clickAt(page, traffic, 0.75);
	await expect(page).toHaveURL(new RegExp(`/kiosk/dashboard/${id}$`));
});
