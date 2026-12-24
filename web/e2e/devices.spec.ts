/**
 * The device list: default order, filters, browsing, and sorting (WEB-T01, UI-005, UI-009, 12.3).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { expect, fixtures, moreFilters, settled, signIn, test } from './support.ts';

/**
 * The cells of one column, top to bottom, found by its header (an admin also has "Select").
 *
 * @param page - The device list.
 * @param header - The column's header, such as `Name`.
 * @returns The cells' text.
 */
async function column(page: Page, header: string): Promise<string[]> {
	await settled(page);
	const headers = await page.locator('table thead th').allTextContents();
	const at = headers.findIndex((h) => h.trim().startsWith(header)) + 1;
	return page.locator(`table tbody tr td:nth-child(${at})`).allTextContents();
}

/**
 * The device names of the table, top to bottom. The poll address stands under each.
 *
 * @param page - The device list.
 * @returns Names.
 */
async function names(page: Page): Promise<string[]> {
	return (await column(page, 'Name')).map((n) => n.trim().split(/\s+/)[0] ?? '');
}

test.beforeEach(async ({ page }) => {
	await signIn(page);
});

test('WEB-T01: Attention first, then Active, then Offline/Retired', async ({ page }) => {
	await page.goto('/devices');
	expect(await names(page)).toEqual([
		'branch3',
		'branch9',
		'branch7',
		'access2',
		'access10',
		'core1',
		'dist1',
		'edge-a',
		'edge-b',
		'lab-sw'
	]);
	await expect(page.getByText('Attention: 3')).toBeVisible();
	const first = page.locator('table tbody tr').first();
	await expect(first.locator('[data-status="red"]')).toHaveText(/Down/);
});

test('WEB-T01: retired devices come last when included', async ({ page }) => {
	await page.goto('/devices?include_retired=true');
	const list = await names(page);
	expect(list.at(-1)).toBe('old-rtr');
	expect(list.indexOf('lab-sw')).toBeLessThan(list.indexOf('old-rtr'));
});

test('12.3: bucket and freshness filters live in the URL', async ({ page }) => {
	await page.goto('/devices');
	await settled(page);
	await page.getByRole('checkbox', { name: 'Attention' }).check();
	await expect(page).toHaveURL(/bucket=attention/);
	expect(await names(page)).toEqual(['branch3', 'branch9', 'branch7']);
	await page.goto('/devices?freshness=stale');
	expect(await names(page)).toEqual(['branch9']);
});

test('UI-009: browsing by site names the grouping and lists only its devices', async ({ page }) => {
	const fx = fixtures();
	await page.goto(`/devices?site=${fx.sites['Dallas DC1']}`);
	await expect(page.getByTestId('browsing')).toContainText('site Dallas DC1');
	const rows = page.locator('table tbody tr');
	await expect(rows.first()).toBeVisible();
	for (const site of await column(page, 'Site')) {
		expect(site.trim()).toMatch(/^Dallas DC1\s+Americas > Central$/);
	}
});

test('12.8: a sortable header states its order and announces a change', async ({ page }) => {
	await page.goto('/devices');
	await settled(page);
	const state = page.getByRole('columnheader', { name: /State/ });
	const name = page.getByRole('columnheader', { name: /Name/ });
	await expect(state).toHaveAttribute('aria-sort', 'ascending');
	await expect(name).toHaveAttribute('aria-sort', 'none');
	await name.getByRole('button').focus();
	await page.keyboard.press('Enter');
	await expect(page).toHaveURL(/sort=name/);
	await expect(name).toHaveAttribute('aria-sort', 'ascending');
	await expect(page.getByTestId('announcer')).toHaveText('Sorted by Name, A to Z');
	expect((await names(page)).slice(0, 3)).toEqual(['access2', 'access10', 'branch3']);
});

test('META-016: the address that hirdir links to opens the device with that key', async ({
	page
}) => {
	await page.goto('/devices?hid=0193A8E2-6c1f-7a10-8b2c-3d4e5f001001');
	await expect(page).toHaveURL(new RegExp(`/devices/${fixtures().devices['dist1']}$`));
	await expect(page.getByRole('heading', { level: 1 })).toContainText('dist1');
	await expect(page.getByTestId('organization')).toHaveText('Example Ops');
	await page.goto('/devices?hid=0193a8e2-6c1f-7a10-8b2c-3d4e5f009999');
	await expect(page.getByText('No device matches these filters.')).toBeVisible();
	await expect(page.getByTestId('browsing')).toContainText('hirdir key 0193a8e2');
});

test('META-016: the list filters by the operator that runs a device', async ({ page }) => {
	await page.goto('/devices');
	await settled(page);
	const more = await moreFilters(page);
	await expect(page.getByTestId('more-filters')).toHaveText(/^More filters\s*▾$/);
	await more.getByLabel('Operator').selectOption('Example Ops');
	await expect(page.getByTestId('more-filters')).toContainText('More filters (1)');
	await expect(page.getByTestId('browsing')).toContainText('operator Example Ops');
	expect(await names(page)).toEqual(['dist1']);
});
