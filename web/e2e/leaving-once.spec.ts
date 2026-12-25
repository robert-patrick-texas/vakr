/**
 * One way to ask before a page is left (UI-011, DB-003, STATE-005; Appendix E.63 #30): a form asks, a box
 * that is changed in place saves, and a page with both asks once.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { makePage, section, sectionOf } from './pages-support.ts';
import { expect, settled, test } from './support.ts';

const LEAVE = 'Leave this page? What you typed is not saved.';
const comment = (page: Page) => page.getByRole('button', { name: /^Change comment of/ });
const box = (page: Page, name: string) => page.getByLabel(`Comment of ${name}`, { exact: true });

/**
 * Note the questions of the page and the changes that it sends.
 *
 * @param page - The page.
 * @returns Both, and how to answer the next question; at first with "stay".
 */
function watch(page: Page): { asked: string[]; sent: string[]; leave: boolean } {
	const state = { asked: [] as string[], sent: [] as string[], leave: false };
	page.on('dialog', async (dialog) => {
		state.asked.push(dialog.message());
		await (state.leave ? dialog.accept() : dialog.dismiss());
	});
	page.on('request', (r) => {
		if (['PATCH', 'PUT', 'POST'].includes(r.method())) state.sent.push(r.postData() ?? '');
	});
	return state;
}

/**
 * Open a page for any device, with the head of one.
 *
 * @param page - The browser's page.
 * @param base - The server.
 * @param device - The device's UUID.
 */
async function openHead(page: Page, base: string, device: string | undefined): Promise<void> {
	const made = await makePage(page, base, [section('head', 'Head')], { about: 'device' });
	await page.goto(`${base}/dashboards/${made.id}?device=${device}`);
	await settled(page);
}

test('UI-011, E.63 #30: a chosen state and an open box beside it ask one question', async ({
	page,
	campus
}) => {
	const { devices } = campus.fixtures;
	await openHead(page, campus.url, devices['hou-acc-10']);
	const seen = watch(page);
	const head = sectionOf(page, 'Head');
	await head.getByRole('button', { name: 'Set state' }).click();
	await head.locator('select').first().selectOption('maintenance');
	await comment(page).click();
	await box(page, 'hou-acc-10').fill('typed beside a state');
	const next = page.getByRole('link', { name: 'Next device, hou-acc-11' });
	await next.click();
	await expect.poll(() => seen.asked).toEqual([LEAVE]);
	await expect(page.locator('.device-header h3')).toHaveText('hou-acc-10');
	await expect(head.locator('select').first()).toHaveValue('maintenance');
	seen.leave = true;
	await next.click();
	await expect(page.locator('.device-header h3')).toHaveText('hou-acc-11');
	expect(seen.asked).toEqual([LEAVE, LEAVE]);
	await expect(page.getByTestId('page-waits')).toHaveCount(0);
	// The box saved as the pointer left it (E.62 #23). The state goes without a save.
	expect(seen.sent).toHaveLength(1);
	expect(seen.sent[0]).toContain('typed beside a state');
	await page.getByRole('link', { name: 'Previous device, hou-acc-10' }).click();
	await expect(head.locator('select')).toHaveCount(0);
	await comment(page).click();
	await box(page, 'hou-acc-10').fill('');
	await page.keyboard.press('Enter');
	await expect(page.getByTestId('value-saved')).toBeVisible();
});

test('E.62 #24, E.63 #30: the next device of a custom page waits for the box, and its save', async ({
	page,
	campus
}) => {
	const { devices } = campus.fixtures;
	await openHead(page, campus.url, devices['hou-acc-12']);
	const seen = watch(page);
	await comment(page).click();
	await box(page, 'hou-acc-12').fill('saved on the way');
	const next = page.getByRole('link', { name: 'Next device, hou-acc-13' });
	await next.click();
	await expect(page.locator('.device-header h3')).toHaveText('hou-acc-13');
	await expect(next).toHaveCount(0);
	expect([seen.asked, seen.sent.length]).toEqual([[], 1]);
	await page.getByRole('link', { name: 'Previous device, hou-acc-12' }).click();
	await expect(comment(page)).toContainText('saved on the way');
	await comment(page).click();
	await box(page, 'hou-acc-12').fill('');
	await page.keyboard.press('Enter');
	await expect(page.getByTestId('value-saved')).toBeVisible();
});

test('STATE-005, E.63 #30: another range keeps a chosen state, and a link asks for it', async ({
	page,
	campus
}) => {
	const { devices } = campus.fixtures;
	await openHead(page, campus.url, devices['hou-acc-14']);
	const seen = watch(page);
	const head = sectionOf(page, 'Head');
	await head.getByRole('button', { name: 'Set state' }).click();
	await head.locator('select').first().selectOption('maintenance');
	await page.getByRole('button', { name: '1h', exact: true }).click();
	await expect(page).toHaveURL(/range=1h/);
	await expect(head.locator('select').first()).toHaveValue('maintenance');
	expect(seen.asked).toEqual([]);
	await page.getByRole('link', { name: 'Devices', exact: true }).click();
	await expect.poll(() => seen.asked).toEqual([LEAVE]);
	seen.leave = true;
	await page.getByRole('link', { name: 'Devices', exact: true }).click();
	await expect(page).toHaveURL(/\/devices$/);
});
