/**
 * No text of a box is lost without a word: by a link, Back, a reload, or another device in a list (UI-011,
 * DB-003, META-007, META-013; Appendix E.62 #24 and #25).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { adminCsrf } from './kiosk-support.ts';
import { OPERATOR, expect, fixtures, settled, signIn, test } from './support.ts';

const change = (page: Page, what: string) =>
	page.getByRole('button', { name: new RegExp(`^Change ${what} of`) });
const commentOf = (page: Page, name: string) =>
	page.getByLabel(`Comment of ${name}`, { exact: true });
const waits = (page: Page) => page.getByTestId('page-waits');
const leave = (page: Page) => page.getByRole('button', { name: 'Leave without saving' });
const list = (page: Page) => page.getByRole('list', { name: 'Devices' });
const device = (page: Page, name: string) =>
	list(page).getByRole('button', { name: new RegExp(name) });

/**
 * Note every change that the page sends, by the end of its path.
 *
 * @param page - The page.
 * @returns The list that fills.
 */
function writes(page: Page): string[] {
	const seen: string[] = [];
	page.on('request', (r) => {
		if (r.method() === 'PATCH')
			seen.push(`${new URL(r.url()).pathname.split('/').at(-1)} ${r.postData()}`);
	});
	return seen;
}

test('E.62 #24, S-2: a link waits for the save, and a refusal keeps the page with the text', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	const id = fixtures().devices['access10'];
	await page.goto(`/devices/${id}`);
	await settled(page);
	let answer = () => {};
	let asked = false;
	await page.route(`**/api/v1/devices/${id}`, async (route) => {
		if (route.request().method() !== 'PATCH') return route.fallback();
		asked = true;
		await new Promise<void>((done) => (answer = done));
		return route.fallback();
	});
	const devices = page.getByRole('link', { name: 'Devices', exact: true });
	const tags = page.getByLabel('Tags of access10', { exact: true });
	await change(page, 'tags').click();
	await tags.fill('x'.repeat(200));
	await devices.click();
	await expect(waits(page)).toHaveText('Saving…');
	await expect(page).toHaveURL(new RegExp(`${id}$`)); // no answer yet, so no other page
	await expect.poll(() => asked).toBe(true);
	answer();
	await expect(waits(page)).toHaveText('This page stays open: the text is not saved.');
	await expect(page.getByTestId('value-refused')).toBeVisible();
	await expect(tags).toHaveValue('x'.repeat(200));
	await expect(tags).toBeFocused();
	await leave(page).click();
	await expect(page).toHaveURL(/\/devices$/);
});

test('E.62 #24, S-2: a save that vakr takes lets the page go, and the list has the note', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	await page.goto(`/devices/${fixtures().devices['access10']}`);
	await settled(page);
	await change(page, 'comment').click();
	await commentOf(page, 'access10').fill('saved on the way');
	await page.getByRole('link', { name: 'Devices', exact: true }).click();
	await expect(page).toHaveURL(/\/devices$/);
	await page.goBack();
	await expect(change(page, 'comment')).toContainText('saved on the way');
	await change(page, 'comment').click();
	await commentOf(page, 'access10').fill('e2e fixture: ok');
	await page.keyboard.press('Enter');
	await expect(page.getByTestId('value-saved')).toBeVisible();
});

test("E.62 #24, #25, S-2: no answer, and somebody else's change, keep the page too", async ({
	page,
	request
}) => {
	await signIn(page, OPERATOR);
	const id = fixtures().devices['access10'];
	const path = `/api/v1/devices/${id}`;
	await page.clock.install();
	await page.goto(`/devices/${id}`);
	await settled(page);
	let silent = true;
	await page.route(`**${path}`, (route) => {
		if (route.request().method() !== 'PATCH') return route.fallback();
		return silent ? new Promise(() => undefined) : route.fallback();
	});
	const devices = page.getByRole('link', { name: 'Devices', exact: true });
	await change(page, 'comment').click();
	await commentOf(page, 'access10').fill('nobody answers');
	await devices.click();
	await expect(waits(page)).toHaveText('Saving…');
	await page.clock.runFor(4100);
	await expect(waits(page)).toHaveText('vakr has not answered yet. The text may not be saved.');
	await expect(page).toHaveURL(new RegExp(`${id}$`));
	await page.getByRole('button', { name: 'Leave now' }).click();
	await expect(page).toHaveURL(/\/devices$/);

	silent = false;
	await page.goto(`/devices/${id}`);
	await settled(page);
	await change(page, 'comment').click();
	await commentOf(page, 'access10').fill('mine');
	const csrf = await adminCsrf(request);
	const { version, comment } = await (await request.get(`${path}/record`)).json();
	const theirs = { version, comment: 'theirs' };
	expect((await request.patch(path, { data: theirs, headers: csrf })).status()).toBe(200);
	await devices.click();
	await expect(page.getByTestId('value-refused')).toContainText('Comment is "theirs" now.');
	await expect(commentOf(page, 'access10')).toHaveValue('mine');
	await leave(page).click();
	await expect(page).toHaveURL(/\/devices$/);
	const back = { version: version + 1, comment };
	expect((await request.patch(path, { data: back, headers: csrf })).status()).toBe(200);
});

test('E.62 #24, S-2: Back asks and saves nothing by itself, and a reload asks in the browser', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	const sent = writes(page);
	const asked: string[] = [];
	page.on('dialog', (dialog) => {
		asked.push(dialog.type());
		void dialog.dismiss();
	});
	const id = fixtures().devices['access10'];
	await page.goto('/devices?sort=name');
	await settled(page);
	await page.getByRole('link', { name: 'access10', exact: true }).click();
	await expect(page).toHaveURL(new RegExp(`${id}$`));
	await change(page, 'comment').click();
	await commentOf(page, 'access10').pressSequentially('half a sent');
	await page.evaluate(() => history.back());
	await expect(waits(page)).toHaveText('This page stays open: the text is not saved.');
	await expect(page).toHaveURL(new RegExp(`${id}$`));
	await expect(commentOf(page, 'access10')).toHaveValue('half a sent');
	await page.evaluate(() => location.reload());
	await expect.poll(() => asked).toEqual(['beforeunload']);
	await expect(commentOf(page, 'access10')).toHaveValue('half a sent');
	expect(sent).toEqual([]);
	await leave(page).focus(); // by the keyboard: the way out of the box to its button is no leaving
	await page.keyboard.press('Enter');
	await expect(page).toHaveURL(/\/devices\?sort=name$/);
	await settled(page);
	expect(sent).toEqual([]); // a box that is taken away never saves
	// A box whose text is as it was asks nothing.
	await page.goForward();
	await change(page, 'comment').click();
	await page.evaluate(() => history.back());
	await expect(page).toHaveURL(/\/devices\?sort=name$/);
	expect(asked).toEqual(['beforeunload']);
});

test('E.62 #24, S-2: another choice in the list of a site waits for the box, in both views', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	const { sites, devices } = fixtures();
	const tags = page.getByLabel('Tags of branch9', { exact: true });
	const site = (query: string) => `/sites/${sites['Austin']}?device=${devices['branch9']}${query}`;
	const open = async (query: string) => {
		await page.goto(site(query));
		await settled(page);
		await change(page, 'tags').click();
		await tags.fill('x'.repeat(200));
	};
	const stays = async () => {
		await expect(waits(page)).toHaveText('This page stays open: the text is not saved.');
		await expect(tags).toHaveValue('x'.repeat(200));
	};
	await open('');
	await device(page, 'access2').click();
	await stays();
	await expect(page.locator('[data-glance]')).toHaveAttribute('data-glance', 'branch9');
	await page.getByRole('group', { name: 'View' }).getByRole('button', { name: 'Rows' }).click();
	await stays();
	await leave(page).click(); // the newest choice is the one taken
	await expect(page.getByTestId('device-rows')).toBeVisible();
	await expect(tags).toHaveCount(0);

	await open('&view=rows');
	await page.getByRole('button', { name: 'branch9' }).first().click(); // it would close its own row
	await stays();
	await page.getByLabel('Find a device here').fill('access');
	await stays();
	await page.keyboard.press('Escape');
	await expect(waits(page)).toHaveCount(0);
	await expect(page.locator('[data-glance="branch9"]')).toBeVisible();
});

test('E.62 #25, S-9: an Undo that is refused shows the value of the other person', async ({
	page,
	request
}) => {
	await signIn(page, OPERATOR);
	const id = fixtures().devices['access10'];
	const path = `/api/v1/devices/${id}`;
	await page.goto(`/devices/${id}`);
	await settled(page);
	await change(page, 'comment').click();
	await commentOf(page, 'access10').fill('mine');
	await page.keyboard.press('Enter');
	const said = page.getByTestId('value-saved');
	await expect(said).toContainText('Comment saved.');
	const csrf = await adminCsrf(request);
	const { version } = await (await request.get(`${path}/record`)).json();
	const theirs = { version, comment: 'theirs' };
	expect((await request.patch(path, { data: theirs, headers: csrf })).status()).toBe(200);
	await said.getByRole('button', { name: 'Undo' }).click();
	await expect(said).toContainText('Not undone. Somebody else changed this record since.');
	await expect(change(page, 'comment')).toContainText('theirs');
	const back = { version: version + 1, comment: 'e2e fixture: ok' };
	expect((await request.patch(path, { data: back, headers: csrf })).status()).toBe(200);
});
