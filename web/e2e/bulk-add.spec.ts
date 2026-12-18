/**
 * Bulk add in the web UI: a paste from a spreadsheet, a check that names each line's problem,
 * an add of every device, and the page's accessibility (META-010, E.45, WEB-T08, UI-011).
 *
 * Every write goes to the real API of the `normal` harness, whose `core1` is
 * already a device. Names are unique to the run, so the specs after this one see
 * the seed and nothing else is named the same.
 *
 * @packageDocumentation
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { unique } from './kiosk-support.ts';
import { expect, settled, signIn, test } from './support.ts';

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

/**
 * Open the page with the switch on "Several devices".
 *
 * @param page - The page.
 */
async function several(page: Page): Promise<void> {
	await page.goto('/devices/new');
	await settled(page);
	await page.getByLabel('Several devices').check();
	await expect(page.getByRole('heading', { level: 1 })).toHaveText('Add devices');
}

test('META-010, E.45: an admin pastes, checks and adds several devices', async ({ page }) => {
	const [a, b] = [unique('e2e-bulk-a'), unique('e2e-bulk-b')];
	await signIn(page);
	await several(page);
	const box = page.getByLabel('Devices', { exact: true });
	await box.fill(
		`Name\tPoll address\n${a}\t192.0.2.241\ncore1\t192.0.2.242\n\n${b}\t192.0.2.243\nlone\n`
	);
	await page.getByLabel('Site', { exact: true }).selectOption('Austin');
	await page.getByLabel('Tags', { exact: true }).fill('lab, e2e');
	await page.getByRole('button', { name: 'Check' }).click();
	const checked = page.getByTestId('bulk-checked');
	await expect(checked).toContainText('2 problems');
	await expect(checked).toBeFocused(); // the problems are read out first
	const rows = page.getByRole('table').getByRole('row');
	await expect(rows.filter({ hasText: 'core1' })).toContainText('Problem: already in use');
	await expect(rows.filter({ hasText: 'lone' })).toContainText('Problem: No address.');
	await expect(rows.filter({ hasText: a })).toContainText('Ready');
	await expect(page.getByRole('button', { name: /^Add \d+ devices$/ })).toHaveCount(0);
	await box.fill(`${a}, 192.0.2.241\n"${b}", "192.0.2.243"`);
	await expect(checked).toContainText('changed since the check');
	await page.getByRole('button', { name: 'Check' }).click();
	await expect(checked).toContainText('2 ready to add');
	await page.getByRole('button', { name: 'Add 2 devices' }).click();
	const done = page.getByTestId('bulk-added');
	await expect(done).toContainText('Added 2 devices');
	await expect(done).toBeFocused();
	await expect(done).toContainText('Warning:'); // no SNMP credential (E.37)
	await done.getByRole('link', { name: b }).click();
	await expect(page.getByRole('heading', { level: 1 })).toHaveText(b);
	await page.goto(`/devices?search=${a}`);
	await expect(page.getByRole('link', { name: a })).toBeVisible();
});

test('WEB-T08, UI-011: the bulk add page passes axe in both themes and fits 320 px', async ({
	page
}) => {
	await signIn(page);
	const found: string[] = [];
	for (const scheme of ['light', 'dark'] as const) {
		await page.emulateMedia({ colorScheme: scheme, reducedMotion: 'reduce' });
		await several(page);
		const scan = async (name: string) => {
			const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
			found.push(
				...result.violations.map((v) => `${scheme} ${name} ${v.id}: ${v.nodes[0]?.target}`)
			);
		};
		await scan('blank');
		await page.getByLabel('Devices', { exact: true }).fill('core1 192.0.2.242\nlone');
		await page.getByLabel('Poll interval').fill('1s');
		await page.getByRole('button', { name: 'Check' }).click();
		await expect(page.getByTestId('bulk-checked')).toContainText('problems');
		await expect(page.locator('#dev-interval-note')).toContainText('Problem:');
		await scan('checked');
	}
	expect(found).toEqual([]);
	await page.setViewportSize({ width: 320, height: 900 });
	await several(page);
	for (const field of await page
		.locator('form.inventory-form :is(input, select, textarea)')
		.all()) {
		const shown = await field.boundingBox();
		expect(shown && shown.x + shown.width, `${await field.getAttribute('id')}`).toBeLessThanOrEqual(
			320
		);
	}
});
