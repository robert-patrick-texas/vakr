/**
 * A device's interfaces: the check boxes, the sections and the ifIndex column (UI-017, META-011,
 * E.45 #18 to #22; WEB-T03, WEB-T09).
 *
 * An admin ticks interfaces, ignores them, finds them in the Ignored section, and takes them
 * back; an interface with a circuit is refused by name. An operator sees the ifIndex column and
 * no check boxes.
 *
 * @packageDocumentation
 */
import { OPERATOR, expect, fixtures, settled, signIn, test } from './support.ts';

test('E.45 #20: an admin ignores interfaces and takes them back', async ({ page }) => {
	await signIn(page);
	await page.goto(`/devices/${fixtures().devices['core1']}`);
	await settled(page);
	for (const name of ['Primary interfaces', 'Other interfaces', 'Ignored interfaces']) {
		await expect(page.getByRole('heading', { level: 3, name })).toBeVisible();
	}
	const status = page.getByTestId('tier-status');
	await page.getByLabel('Select all 4 primary interfaces shown').check();
	await expect(status).toHaveText('4 selected.');
	await page.getByRole('button', { name: 'Clear selection' }).click();
	await expect(status).toHaveText('0 selected.');
	await expect(status).toBeFocused(); // the keyboard keeps its place (E.55 #21)

	await page.getByRole('button', { name: 'Show other interfaces' }).click();
	await page.getByLabel('Select core1 Gi1/0/1', { exact: true }).check();
	await page.getByLabel('Select core1 Gi1/0/2', { exact: true }).check();
	await expect(status).toHaveText('2 selected.');
	await page.getByLabel('Action', { exact: true }).selectOption({ label: 'Ignore' });
	await page.getByRole('button', { name: 'Apply to 2' }).click();
	// The selection clears, and the two sentences keep their space (E.50).
	await expect(status).toHaveText('0 selected. Changed 2; 0 already so.');
	await expect(status).toBeFocused();
	const other = page.locator('table:has(caption:text("Other interfaces"))');
	await expect(other.getByRole('link', { name: 'Gi1/0/1', exact: true })).toHaveCount(0);

	await page.getByRole('button', { name: 'Show ignored interfaces' }).click();
	const ignored = page.locator('table:has(caption:text("Ignored interfaces"))');
	await expect(ignored.locator('tbody tr td:nth-child(3) a')).toHaveText(['Gi1/0/1', 'Gi1/0/2']);
	await expect(ignored.locator('tbody tr td:nth-child(3) .tag')).toHaveText(['Ignored', 'Ignored']);

	await page.getByLabel('Select core1 Gi0/0/1', { exact: true }).check();
	await page.getByRole('button', { name: 'Apply to 1' }).click();
	const refused = page.getByRole('alert').filter({ hasText: 'Not changed.' });
	await expect(refused).toContainText("carries a circuit, so it can't be ignored");
	await expect(refused).toContainText('Refused: Gi0/0/1.');
	await expect(refused).toBeFocused();
	await page.getByRole('button', { name: 'Clear selection' }).click();

	await page.getByLabel('Select all 2 ignored interfaces shown').check();
	await page.getByLabel('Action', { exact: true }).selectOption({ label: 'Stop ignoring' });
	await page.getByRole('button', { name: 'Apply to 2' }).click();
	await expect(page.getByText('This device has no Ignored interfaces.')).toBeVisible();
	await expect(other.getByRole('link', { name: 'Gi1/0/1', exact: true })).toHaveCount(1);
});

test('E.45 #22: ifIndex shows for everyone; check boxes for admins only', async ({ page }) => {
	await signIn(page, OPERATOR);
	await page.goto(`/devices/${fixtures().devices['core1']}`);
	await settled(page);
	const primary = page.locator('table:has(caption:text("Primary interfaces"))');
	await expect(primary.getByRole('columnheader', { name: 'ifIndex' })).toBeVisible();
	// An operator's rows start with the Order box (E.49 #14).
	await expect(primary.locator('tbody tr td:nth-child(3)')).toHaveText(['3', '101', '102', '4']);
	await expect(primary.getByRole('checkbox')).toHaveCount(0);
	await expect(page.getByTestId('tier-status')).toHaveCount(0);
});
