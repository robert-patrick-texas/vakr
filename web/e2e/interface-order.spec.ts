/**
 * The number that orders a device's interfaces inside their tiers, and the pinned list's places
 * (LIFE-007, LIFE-T03, E.49 #12, #14, #17; WEB-T08).
 *
 * **Order** opens the boxes. An operator types numbers in them, in the Primary and Other tables, and
 * saves them in one step; the rows follow, sticky and WAN circuits still first. A box that is not a whole number
 * from 0 to 1,000,000 is named, and nothing is sent. An admin moves a pinned interface by its
 * Place box in the dashboard editor, and the saved dashboard shows that order.
 *
 * @packageDocumentation
 */
import { newDashboard } from './dashboards-support.ts';
import type { Page } from '@playwright/test';
import { OPERATOR, expect, fixtures, settled, signIn, test } from './support.ts';

/**
 * Open a device's page with the boxes of the order.
 *
 * @param page - The page, signed in.
 * @param id - The device.
 */
async function openOrder(page: Page, id: string | undefined): Promise<void> {
	await page.goto(`/devices/${id}`);
	await settled(page);
	await expect(page.getByLabel(/^Order of /)).toHaveCount(0);
	await page.getByRole('button', { name: 'Order', exact: true }).click();
	await expect(page.getByLabel(/^Order of /).first()).toBeVisible();
}

test('E.49 #14: an operator orders interfaces by number inside their tiers', async ({ page }) => {
	await signIn(page, OPERATOR);
	await openOrder(page, fixtures().devices['core1']);
	const primary = page.locator('table:has(caption:text("Primary interfaces"))');
	const names = primary.locator('tbody tr td:nth-child(2) a');
	await expect(names).toHaveText(['Gi0/0/3', 'Te1/0/1', 'Te1/0/2', 'Gi0/0/4']);
	await expect(primary.getByRole('columnheader', { name: 'Order' })).toBeVisible();
	const status = page.getByTestId('order-status');
	await page.getByLabel('Order of core1 Te1/0/2', { exact: true }).fill('1');
	await page.getByLabel('Order of core1 Te1/0/1', { exact: true }).fill('2');
	await expect(status).toHaveText('2 changed.');

	await page.getByRole('button', { name: 'Show other interfaces' }).click();
	const other = page.locator('table:has(caption:text("Other interfaces"))');
	const box = page.getByLabel('Order of core1 Gi1/0/20', { exact: true });
	await box.fill('2000000');
	await expect(
		page.getByText(/Use a whole number from 0 to 1,000,000:\s+Gi1\/0\/20\./)
	).toBeVisible();
	await expect(page.getByRole('button', { name: 'Save order' })).toBeDisabled();
	await box.fill('5');
	await expect(status).toHaveText('3 changed.');
	await page.getByRole('button', { name: 'Save order' }).click();
	await expect(status).toHaveText('0 changed. Saved 3.');
	await expect(status).toBeFocused(); // the keyboard keeps its place (E.55 #21)
	// Sticky interfaces lead their tier, ordered by number; WAN circuits lead Other.
	await expect(names).toHaveText(['Gi0/0/3', 'Te1/0/2', 'Te1/0/1', 'Gi0/0/4']);
	const rest = other.locator('tbody tr td:nth-child(2) a');
	await expect(rest.nth(2)).toHaveText('Gi1/0/20');
	expect((await rest.allTextContents()).slice(0, 4)).toEqual([
		'Gi0/0/1',
		'Gi0/0/2',
		'Gi1/0/20',
		'Gi1/0/1'
	]);
	await expect(page.getByLabel('Order of core1 Gi1/0/20', { exact: true })).toHaveValue('5');

	await box.fill('6');
	await page.getByRole('button', { name: 'Undo changes' }).click();
	await expect(status).toBeFocused();
	await expect(box).toHaveValue('5');

	for (const name of ['Te1/0/1', 'Te1/0/2', 'Gi1/0/20']) {
		await page.getByLabel(`Order of core1 ${name}`, { exact: true }).fill('');
	}
	await page.getByRole('button', { name: 'Save order' }).click();
	await expect(names).toHaveText(['Gi0/0/3', 'Te1/0/1', 'Te1/0/2', 'Gi0/0/4']);
});

test('E.59 #15: Order opens the boxes, and closed it keeps what was typed and says so', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	await openOrder(page, fixtures().devices['core1']);
	const box = page.getByLabel('Order of core1 Te1/0/2', { exact: true });
	await box.fill('1');
	const toggle = page.getByRole('button', { name: /^Order( |$)/ });
	await toggle.click();
	await expect(box).toHaveCount(0);
	await expect(page.getByTestId('order-status')).toBeHidden();
	await expect(toggle).toHaveText(/^\s*Order \(1 not saved\)\s*$/);
	await expect(toggle).toHaveAttribute('aria-expanded', 'false');
	await toggle.press('Enter');
	await expect(box).toHaveValue('1');
	await page.getByRole('button', { name: 'Undo changes' }).click();
	await expect(box).toHaveValue('');
});

test('E.56 #18, E.59 #14: two people at two browsers cannot undo each other in the order', async ({
	page,
	browser,
	baseURL
}) => {
	const fx = fixtures();
	const id = (name: string) => fx.interfaces[`core1/${name}`] ?? '';
	const order = `/api/v1/devices/${fx.devices['core1']}/interfaces/order`;
	const box = (at: Page, name: string) => at.getByLabel(`Order of core1 ${name}`, { exact: true });
	const save = (at: Page) => at.getByRole('button', { name: 'Save order' }).click();
	const colleague = await browser.newPage({ baseURL });
	await signIn(page, OPERATOR);
	await signIn(colleague);
	await openOrder(page, fx.devices['core1']);
	await openOrder(colleague, fx.devices['core1']);
	await box(page, 'Te1/0/1').fill('2');
	// The colleague orders two interfaces: one with a number typed here, and one without.
	await box(colleague, 'Te1/0/1').fill('9');
	await box(colleague, 'Te1/0/2').fill('1');
	await save(colleague);
	await expect(colleague.getByTestId('order-status')).toHaveText('0 changed. Saved 2.');
	const answered = page.waitForResponse((a) => new URL(a.url()).pathname === order);
	await save(page);
	const answer = await answered;
	expect(answer.status()).toBe(409);
	const body = answer.request().postDataJSON() as { interfaces: object; seen: object };
	expect(body.interfaces).toEqual({ [id('Te1/0/1')]: 2 });
	expect(body.seen).toEqual(
		Object.fromEntries(['Gi0/0/3', 'Te1/0/1', 'Te1/0/2', 'Gi0/0/4'].map((n) => [id(n), null]))
	);
	const refused = page.getByRole('alert').filter({ hasText: 'Not saved.' });
	await expect(refused).toContainText('Somebody else changed the order since you began.');
	await expect(refused).toContainText(/Refused: Te1\/0\/[12], Te1\/0\/[12]\./);
	await expect(refused).toBeFocused();
	// Nothing of theirs is lost: the page shows it, beside what was typed here.
	await expect(box(page, 'Te1/0/2')).toHaveValue('1');
	await expect(box(page, 'Te1/0/1')).toHaveValue('2');
	// With both in sight, a second Save is a choice.
	await save(page);
	await expect(page.getByTestId('order-status')).toHaveText('0 changed. Saved 1.');
	await expect(refused).toHaveCount(0);
	const names = page.locator(
		'table:has(caption:text("Primary interfaces")) tbody tr td:nth-child(2) a'
	);
	await expect(names).toHaveText(['Gi0/0/3', 'Te1/0/2', 'Te1/0/1', 'Gi0/0/4']);
	for (const name of ['Te1/0/1', 'Te1/0/2']) await box(page, name).fill('');
	await save(page);
	await expect(names).toHaveText(['Gi0/0/3', 'Te1/0/1', 'Te1/0/2', 'Gi0/0/4']);
	await colleague.close();
});

test('E.49 #17: an admin moves a pinned interface by its place', async ({ page, request }) => {
	const made = await newDashboard(request); // pins core1 Gi0/0/1, then Gi0/0/2
	await signIn(page);
	await page.goto(`/dashboards/${made.id}/edit`);
	await settled(page);
	const second = page.getByLabel(/^Place of .*Gi0\/0\/2$/);
	await expect(second).toHaveValue('2');
	await second.fill('1');
	await second.press('Enter');
	await expect(page.getByLabel(/^Place of .*Gi0\/0\/2$/)).toHaveValue('1');
	await expect(page.getByLabel(/^Place of .*Gi0\/0\/1$/)).toHaveValue('2');
	await page.getByRole('button', { name: 'Save' }).click();
	await expect(page).toHaveURL(new RegExp(`/dashboards/${made.id}$`));
	const rows = page.locator('[data-widget="pinned_interfaces"] tbody tr');
	await expect(rows).toHaveCount(2);
	await expect(rows.first()).toContainText('Gi0/0/2');
	await expect(rows.nth(1)).toContainText('Gi0/0/1');
});
