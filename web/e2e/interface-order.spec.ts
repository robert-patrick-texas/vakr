/**
 * The place of a pinned interface in the dashboard editor (E.49 #17). `arrange.spec.ts` has the order
 * of a device's own interfaces (LIFE-007, E.62 #15).
 *
 * An admin moves a pinned interface by its Place box, and the saved dashboard shows that order.
 *
 * @packageDocumentation
 */
import { newDashboard } from './dashboards-support.ts';
import { expect, settled, signIn, test } from './support.ts';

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
