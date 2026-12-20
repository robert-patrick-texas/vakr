/**
 * The Keywords page: try, add, change and remove a keyword, which counts at once (META-012, E.48;
 * WEB-T03).
 *
 * An admin tries a description before saving, adds a contains keyword that ignores interfaces,
 * sees how many it matches, narrows it with Match case, and removes it. The packaged keywords show
 * read-only. An operator is told the page is for admins.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { OPERATOR, expect, fixtures, settled, signIn, test } from './support.ts';

/**
 * The device page's Ignored list names the keyword that ignores each row (E.48 #30).
 *
 * @param page - An admin's page; it ends back on the Keywords page.
 */
async function deviceSaysWhy(page: Page): Promise<void> {
	await page.goto(`/devices/${fixtures().devices['core1']}`);
	await settled(page);
	await page.getByRole('button', { name: 'Show ignored interfaces' }).click();
	const ignored = page.locator('table:has(caption:text("Ignored interfaces"))');
	await expect(ignored.locator('tbody tr', { hasText: 'Gi1/0/20' })).toContainText(
		'by keyword port 2'
	);
	await page.goto('/admin/keywords');
	await settled(page);
}

test('E.48: an admin tries, adds, narrows and removes a keyword', async ({ page }) => {
	await signIn(page);
	await page.goto('/admin');
	await page.getByRole('link', { name: 'Keywords' }).click();
	await settled(page);
	await expect(page.getByRole('heading', { level: 1, name: 'Keywords' })).toBeVisible();
	const table = page.locator('table:has(caption:text("Keywords in the order they apply"))');
	await expect(table.locator('tbody tr th')).toHaveText(['ISP', 'WAN', 'UPLINK']);
	await expect(table.getByText('Read-only')).toHaveCount(3);

	await page.getByLabel('Text', { exact: true }).fill('port 2');
	await page.getByLabel('Contains').check();
	await expect(page.getByTestId('keyword-problem')).toHaveText(
		'Set a tier, a tag or the WAN page.'
	);
	await page.getByLabel('Tier').selectOption({ label: 'Ignored' });
	await page.getByLabel('Try a description').fill('ACCESS PORT 21');
	await page.getByRole('button', { name: 'Try' }).click();
	await expect(page.getByTestId('keyword-tried')).toHaveText('Matches: port 2.');
	await page.getByRole('button', { name: 'Add', exact: true }).click();
	// The seed stores no keyword values, so the first change writes the packaged ones too.
	await expect(page.getByTestId('keyword-outcome')).toHaveText(
		/^Added port 2\. Interfaces changed: \d+\.$/
	);
	const row = table.locator('tbody tr', { hasText: 'port 2' });
	await expect(row.locator('td').nth(3)).toHaveText('6'); // access port 2, and 20 to 24
	await expect(row.locator('td').nth(2)).toHaveText('This page');
	await deviceSaysWhy(page);

	await row.getByRole('button', { name: 'Change' }).click();
	await page.getByLabel('Text', { exact: true }).fill('PORT 2');
	await page.getByLabel('Match case').check();
	await page.getByRole('button', { name: 'Save' }).click();
	await expect(page.getByTestId('keyword-outcome')).toHaveText(
		'Saved PORT 2. Interfaces changed: 6.'
	);
	const narrowed = table.locator('tbody tr', { hasText: 'PORT 2' });
	await expect(narrowed.locator('td').nth(3)).toHaveText('0');
	await narrowed.getByRole('button', { name: 'Remove' }).click();
	await narrowed.getByRole('button', { name: 'Yes, remove' }).click();
	await expect(page.getByTestId('keyword-outcome')).toHaveText(
		'Removed PORT 2. Interfaces changed: 0.'
	);
	await expect(table.locator('tbody tr th')).toHaveText(['ISP', 'WAN', 'UPLINK']);
});

test('E.48: the Keywords page is for admins', async ({ page }) => {
	await signIn(page, OPERATOR);
	await page.goto('/admin/keywords');
	await expect(page.getByRole('alert')).toContainText('This page is for admins.');
});
