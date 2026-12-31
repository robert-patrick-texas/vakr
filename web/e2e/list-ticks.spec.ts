/**
 * The ticks of a list stay as the person left them: Back inside the list changes none, and the next person who
 * signs in gets none (UI-011, SEC-006, META-009, META-013; Appendix E.81 #7).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { ADMIN, OPERATOR, expect, fixtures, passwordOf, settled, signIn, test } from './support.ts';

const tick = (page: Page, name: string) => page.getByLabel(`Select ${name}`, { exact: true });

test('E.81 #7: Back inside the list changes no tick', async ({ page }) => {
	await signIn(page);
	await page.goto(`/devices?site=${fixtures().sites['Austin']}`);
	await settled(page);
	const boxes = page.locator('tbody').getByRole('checkbox', { name: /^Select/ });
	const one = (await boxes.first().getAttribute('aria-label')) ?? '';
	await boxes.first().check();
	const all = page.getByRole('link', { name: 'Show all devices' });
	await all.click();
	await expect(page).toHaveURL('/devices');
	const status = page.getByTestId('bulk-devices-status');
	await expect(status).toHaveText('1 selected.');
	await page.locator(`tbody input[type="checkbox"]:not([aria-label="${one}"])`).first().check();
	await expect(status).toHaveText('2 selected.');
	await page.goBack();
	await expect(all).toBeVisible();
	await expect(status).toHaveText('2 selected.');
	// A cleared row stays cleared: the next change of the ticked rows must not take it in.
	await all.click();
	await expect(page).toHaveURL('/devices');
	await page.getByRole('button', { name: 'Clear selection' }).click();
	await page.goBack();
	await expect(all).toBeVisible();
	await expect(status).toHaveText('0 selected.');
	// Nor by way of another page: the list that opens anew takes its own ticks once, and no older ones after them.
	await boxes.first().check();
	await all.click();
	await expect(page).toHaveURL('/devices');
	await page.getByRole('button', { name: 'Clear selection' }).click();
	await page.getByRole('link', { name: 'core1', exact: true }).first().click();
	await expect(page).toHaveURL(/\/devices\/[0-9a-f-]{36}/);
	await page.goBack();
	await expect(page).toHaveURL('/devices');
	await page.goBack();
	await expect(all).toBeVisible();
	await expect(page.locator('tbody input[type="checkbox"]:checked')).toHaveCount(0);
});

test('E.81 #7: Back inside the list keeps the panel, with the text typed in it', async ({
	page
}) => {
	await signIn(page);
	await page.goto('/interfaces?search=core1');
	await settled(page);
	await page.getByRole('link', { name: 'Interfaces', exact: true }).first().click();
	await expect(page).toHaveURL('/interfaces');
	await tick(page, 'core1 Gi0/0/1').check();
	await page.getByLabel('Tags to add').fill('uplink');
	await page.goBack();
	await expect(page.getByLabel('Search', { exact: true })).toHaveValue('core1');
	await expect(page.getByLabel('Tags to add')).toHaveValue('uplink');
	await expect(tick(page, 'core1 Gi0/0/1')).toBeChecked();
});

test('E.81 #7: the ticks of one person are not there for the next one who signs in', async ({
	page
}) => {
	await signIn(page, ADMIN);
	await page.goto('/devices');
	await settled(page);
	await tick(page, 'core1').check();
	await page.getByRole('link', { name: 'Graph together', exact: true }).click();
	await expect(page).toHaveURL(/\/devices\/together\?/);
	await page.getByRole('button', { name: 'Sign out' }).click();
	await page.getByLabel('Username').fill(OPERATOR);
	await page.getByLabel('Password').fill(passwordOf(OPERATOR));
	await page.getByRole('button', { name: 'Sign in' }).click();
	await expect(page).toHaveURL(/\/devices\/together\?/);
	await page.goBack();
	await expect(page).toHaveURL('/devices');
	await expect(tick(page, 'core1')).toBeVisible();
	await expect(tick(page, 'core1')).not.toBeChecked();
	await expect(page.getByRole('heading', { name: 'Change selected devices' })).toHaveCount(0);
});
