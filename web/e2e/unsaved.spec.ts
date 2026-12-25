/**
 * Typed text is not lost without a word (UI-011, DB-003; Appendix E.58 #18): a closed box keeps
 * its form, and a page with unsaved text asks before it is left.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { change, make } from './edit-support.ts';
import { adminCsrf } from './kiosk-support.ts';
import { OPERATOR, expect, fixtures, openForm, settled, signIn, test } from './support.ts';

const LEAVE = 'Leave this page? What you typed is not saved.';

/**
 * Answer the page's questions, and note them.
 *
 * @param page - The page.
 * @returns The questions so far, and how to answer the next ones; at first with "stay".
 */
function answers(page: Page): { asked: string[]; leave: boolean } {
	const state = { asked: [] as string[], leave: false };
	page.on('dialog', async (dialog) => {
		state.asked.push(dialog.type() === 'beforeunload' ? 'the browser' : dialog.message());
		await (state.leave ? dialog.accept() : dialog.dismiss());
	});
	return state;
}

test('E.58 #18: an interface keeps what was typed while its boxes open and close', async ({
	page,
	request
}) => {
	await signIn(page);
	const id = fixtures().interfaces['access2/Gi1/0/1'];
	await page.goto(`/interfaces/${id}`);
	await settled(page);
	await openForm(page);
	const comment = page.getByLabel('Comment', { exact: true });
	const edit = page.getByRole('button', { name: 'Edit', exact: true });
	const pin = page.getByRole('button', { name: 'Pin to a dashboard' });
	await comment.fill('typed and not saved');
	await edit.click();
	await expect(comment).toBeHidden();
	await edit.click();
	await expect(comment).toHaveValue('typed and not saved');
	await pin.click();
	await expect(comment).toBeHidden();
	await expect(page.getByRole('heading', { name: 'Pin to dashboard' })).toBeVisible();
	await edit.click();
	await expect(comment).toHaveValue('typed and not saved');
	// Someone else saves, so the save is refused; the text survives that and another close.
	const csrf = await adminCsrf(request);
	const path = `interfaces/${id}/annotation`;
	const { version } = await (await request.get(`/api/v1/${path}`)).json();
	await change(request, csrf, path, { version, tags: ['e2e-unsaved'] });
	await page.getByRole('button', { name: 'Save annotation' }).click();
	await expect(page.getByRole('alert')).toContainText('Someone changed this interface');
	await edit.click();
	await edit.click();
	await expect(comment).toHaveValue('typed and not saved');
	await change(request, csrf, path, { version: version + 1, tags: [] });
});

test('E.58 #18: an interface with unsaved text asks before it is left, and only then', async ({
	page
}) => {
	await signIn(page);
	const said = answers(page);
	await page.goto(`/interfaces/${fixtures().interfaces['access2/Gi1/0/2']}`);
	await settled(page);
	await openForm(page);
	const comment = page.getByLabel('Comment', { exact: true });
	const devices = page.getByRole('link', { name: 'Devices', exact: true });
	await comment.pressSequentially('typed');
	// Another range or view keeps the page, and the form with it.
	await page.getByRole('button', { name: '6h', exact: true }).click();
	await expect(page).toHaveURL(/range=6h/);
	await page.getByRole('button', { name: 'One graph' }).click();
	await expect(comment).toHaveValue('typed');
	expect(said.asked).toEqual([]);
	await devices.click();
	await expect.poll(() => said.asked).toEqual([LEAVE]);
	await expect(comment).toHaveValue('typed'); // the answer was to stay
	await page.evaluate(() => location.reload());
	await expect.poll(() => said.asked).toEqual([LEAVE, 'the browser']);
	await expect(comment).toHaveValue('typed');
	said.leave = true;
	await devices.click();
	await expect(page).toHaveURL(/\/devices$/);
	expect(said.asked).toEqual([LEAVE, 'the browser', LEAVE]);
});

test('E.58 #18: text that was changed back or saved asks nothing', async ({ page, request }) => {
	const csrf = await adminCsrf(request);
	const device = await make(request, csrf, 'devices', { address: '192.0.2.234' });
	await signIn(page);
	const said = answers(page);
	const back = page.getByRole('link', { name: '← Back to the device' });
	const comment = page.getByLabel('Comment', { exact: true });
	const open = async () => {
		await page.goto(`/devices/${device.id}/edit`);
		await settled(page);
	};
	await open();
	await comment.fill('typed');
	await back.click();
	await expect.poll(() => said.asked).toEqual([LEAVE]);
	await expect(page).toHaveURL(/\/edit$/);
	await comment.fill('');
	await back.click();
	await expect(page).toHaveURL(new RegExp(`/devices/${device.id}$`));
	await open();
	await comment.fill('saved');
	await page.getByRole('button', { name: 'Save changes' }).click();
	await expect(page.getByTestId('device-saved')).toContainText('comment changed');
	await back.click();
	await expect(page).toHaveURL(new RegExp(`/devices/${device.id}$`));
	// A retirement takes the page to the device by itself: the text has nothing to go to.
	await open();
	await comment.fill('typed again');
	await page.getByRole('button', { name: 'Retire device' }).click();
	await page.getByRole('button', { name: /^Yes, retire/ }).click();
	await expect(page).toHaveURL(new RegExp(`/devices/${device.id}$`));
	expect(said.asked).toEqual([LEAVE]);
});

test('E.58 #18, E.59 #14: numbers typed under Order ask before the page is left', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	const said = answers(page);
	const path = `/devices/${fixtures().devices['core1']}`;
	await page.goto(path);
	await settled(page);
	const devices = page.getByRole('link', { name: 'Devices', exact: true });
	const order = page.getByRole('button', { name: /^Order( |$)/ });
	const box = page.getByLabel('Order of core1 Te1/0/2', { exact: true });
	await order.click();
	await box.fill('7');
	// Another range keeps the page and its numbers; closing the boxes does not save them.
	await page.getByRole('button', { name: '6h', exact: true }).click();
	await expect(page).toHaveURL(/range=6h/);
	await order.click();
	await expect(order).toHaveText(/Order \(1 not saved\)/);
	expect(said.asked).toEqual([]);
	await devices.click();
	await expect.poll(() => said.asked).toEqual([LEAVE]);
	await order.click();
	await expect(box).toHaveValue('7'); // the answer was to stay
	await page.evaluate(() => location.reload());
	await expect.poll(() => said.asked).toEqual([LEAVE, 'the browser']);
	// Typed back to what it was: nothing would be lost, so nothing is asked.
	await box.fill('');
	await devices.click();
	await expect(page).toHaveURL(/\/devices$/);
	expect(said.asked).toEqual([LEAVE, 'the browser']);
});

test('E.58 #18, E.59 #14: a number that is not valid asks too, and a saved order does not', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	const said = answers(page);
	const path = `/devices/${fixtures().devices['core1']}`;
	const devices = page.getByRole('link', { name: 'Devices', exact: true });
	const order = page.getByRole('button', { name: /^Order( |$)/ });
	const box = page.getByLabel('Order of core1 Te1/0/2', { exact: true });
	await page.goto(path);
	await settled(page);
	await order.click();
	await box.fill('seven');
	said.leave = true;
	await devices.click();
	await expect(page).toHaveURL(/\/devices$/);
	expect(said.asked).toEqual([LEAVE]);
	await page.goto(path);
	await settled(page);
	await order.click();
	await box.fill('7');
	await page.getByRole('button', { name: 'Save order' }).click();
	await expect(page.getByTestId('order-status')).toHaveText('0 changed. Saved 1.');
	await box.fill('');
	await page.getByRole('button', { name: 'Save order' }).click();
	await expect(page.getByTestId('order-status')).toHaveText('0 changed. Saved 1.');
	await devices.click();
	await expect(page).toHaveURL(/\/devices$/);
	expect(said.asked).toEqual([LEAVE]);
});

test('E.59 #14: numbers that a person left do not follow to the page of another device', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	const said = answers(page);
	const devices = page.getByRole('link', { name: 'Devices', exact: true });
	const order = page.getByRole('button', { name: /^Order( |$)/ });
	const open = async (name: string) => {
		await devices.click();
		await page.getByRole('link', { name, exact: true }).click();
		await expect(page.getByRole('heading', { level: 1 })).toContainText(name);
		await settled(page);
	};
	await page.goto('/devices');
	await open('dist1');
	await open('core1');
	await order.click();
	await page.getByLabel('Order of core1 Te1/0/2', { exact: true }).fill('7');
	await order.click();
	await expect(order).toHaveText(/Order \(1 not saved\)/);
	// Two steps back in one go: from one device straight to the other, which is still in memory.
	said.leave = true;
	await page.evaluate(() => history.go(-2));
	await expect(page.getByRole('heading', { level: 1 })).toContainText('dist1');
	expect(said.asked).toEqual([LEAVE]);
	await expect(order).toHaveText('Order');
});
