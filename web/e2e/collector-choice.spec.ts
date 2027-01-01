/**
 * Which collector polls a device: the box on its page, the ticked rows of the list, and the two
 * filters (MPOS-009, UI-009, UI-011, ADR-042; Appendix E.88).
 *
 * The devices made here are retired at the end.
 *
 * @packageDocumentation
 */
import AxeBuilder from '@axe-core/playwright';
import type { Locator, Page } from '@playwright/test';
import type { DeviceAnswer } from '#lib/api/types.ts';
import { make } from './edit-support.ts';
import { adminCsrf, unique } from './kiosk-support.ts';
import {
	OPERATOR,
	expect,
	fixtures,
	moreFilters,
	openPart,
	rewrite,
	settled,
	signIn,
	test
} from './support.ts';

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

/**
 * Find the row of one collector in the box of a device.
 *
 * @param page - The page of the device.
 * @param position - Such as `west`.
 * @returns The row.
 */
const rowOf = (page: Page, position: string) =>
	page.getByTestId('collector-row').and(page.locator(`[data-position="${position}"]`));

test('MPOS-009: an operator sets one collector on the page of a device, and Off everywhere is refused', async ({
	page,
	request
}) => {
	const csrf = await adminCsrf(request);
	const name = unique('e2e-choice');
	const made = await make(request, csrf, 'devices', { name, address: '198.51.100.31' });
	await signIn(page, OPERATOR);
	await page.goto(`/devices/${made.id}`);
	await settled(page);
	await expect(page.getByTestId('device-collectors')).toContainText('Loads when shown'); // E.88 #8
	const box = await openPart(page, 'Collectors');
	await expect(box.locator('summary')).toContainText('east: On, west: On');
	const west = rowOf(page, 'west');
	await expect(west.getByRole('button', { name: 'Save west' })).toBeDisabled();
	await west.getByLabel('How west polls it').selectOption('Off');
	await west.getByRole('button', { name: 'Save west' }).click();
	const status = page.locator('#device-collectors-status');
	await expect(status).toHaveText('Set west to Off.');
	await expect(status).toBeFocused();
	await expect(box.locator('summary')).toContainText('east: On, west: Off');
	await expect(west).toContainText('since');
	await expect(west.getByRole('cell').first()).not.toContainText('('); // Off has no age (E.86 #4)
	const east = rowOf(page, 'east');
	await east.getByLabel('How east polls it').selectOption('Off');
	await east.getByRole('button', { name: 'Save east' }).click();
	await expect(page.locator('#device-collectors-refused')).toHaveText(
		'Not saved. Off at every collector; use Disabled to stop polling'
	);
	await expect(box.locator('summary')).toContainText('east: On, west: Off');
	await east.getByLabel('How east polls it').selectOption('Ping only');
	await east.getByRole('button', { name: 'Save east' }).click();
	await expect(status).toHaveText('Set east to Ping only.');
	await page.reload();
	await settled(page);
	await openPart(page, 'Collectors');
	await expect(rowOf(page, 'east').getByLabel('How east polls it')).toHaveValue('ping');
	await expect(rowOf(page, 'west').getByLabel('How west polls it')).toHaveValue('off');
	const found = await new AxeBuilder({ page })
		.include('[data-testid="device-collectors"]')
		.withTags(TAGS)
		.analyze();
	expect(found.violations).toEqual([]);
	await page.setViewportSize({ width: 320, height: 900 });
	const root = page.locator('html');
	expect(await root.evaluate((e) => e.scrollWidth - e.clientWidth)).toBe(0); // WCAG 1.4.10
	await request.delete(`/api/v1/devices/${made.id}`, { headers: csrf });
});

test('MPOS-009, META-008: the page of a device of inventory.toml shows the choice and names the file', async ({
	page
}) => {
	await signIn(page);
	await page.goto(`/devices/${fixtures().devices['edge-b']}`);
	await settled(page);
	const box = await openPart(page, 'Collectors');
	await expect(rowOf(page, 'west')).toContainText('On');
	await expect(box.getByRole('combobox', { name: /^How/ })).toHaveCount(0);
	await expect(page.getByTestId('collectors-filed')).toHaveText(
		'inventory.toml decides how each collector polls this device.'
	);
});

test('MPOS-009, UI-009: the ticked rows take one choice, and the filters find them', async ({
	page,
	request
}) => {
	const csrf = await adminCsrf(request);
	const prefix = unique('e2e-pair');
	const made = await Promise.all(
		['a', 'b'].map((end, n) =>
			make(request, csrf, 'devices', { name: `${prefix}-${end}`, address: `198.51.100.${n + 41}` })
		)
	);
	const first = { devices: [made[0]?.id], collector: 'east', mode: 'off' };
	const set = await request.post('/api/v1/devices/collector', { data: first, headers: csrf });
	expect(set.status(), await set.text()).toBe(200);
	await signIn(page, OPERATOR);
	await page.goto(`/devices?search=${prefix}&sort=name`);
	await settled(page);
	await page.getByLabel('Select all 2 on this page').check();
	const choose = async (mode: string) => {
		await page.getByTestId('bulk-collector').selectOption('west');
		await page.getByLabel('Set the collector to').selectOption(mode);
		await page.getByTestId('bulk-collector-set').click();
	};
	await choose('Off');
	const refused = page.locator('#bulk-devices-refused');
	await expect(refused).toContainText(
		`${prefix}-a: Off at every collector; use Disabled to stop polling`
	);
	// It stands beside the buttons, and the answers of a check, which can be 200 rows, below it.
	const top = async (part: Locator) => (await part.boundingBox())?.y ?? 0;
	expect(await top(refused)).toBeLessThan(await top(page.getByTestId('check-panel')));
	await choose('Ping only');
	await expect(page.getByTestId('bulk-devices-status')).toHaveText(
		'0 selected. Set west to Ping only for 2 devices; 0 had it already.'
	);
	await moreFilters(page);
	await page.getByLabel('Not On everywhere').check();
	await expect(page).toHaveURL(/not_on_everywhere=true/);
	await settled(page);
	await expect(page.getByLabel(new RegExp(`^Select ${prefix}`))).toHaveCount(2);
	await page.goto('/devices?reached_by_one=true');
	await settled(page);
	await moreFilters(page);
	await expect(page.getByLabel('Reached by one collector only')).toBeChecked();
	await expect(page.getByLabel(new RegExp(`^Select ${prefix}`))).toHaveCount(0); // nobody polled it
	for (const { id } of made) await request.delete(`/api/v1/devices/${id}`, { headers: csrf });
});

test('MPOS-009, WCAG 1.4.10: on a phone the choice stands beside a long state', async ({
	page
}) => {
	const { devices } = fixtures();
	await rewrite(page, new RegExp(`/devices/${devices['core1']}$`), (json: DeviceAnswer) => {
		for (const p of json.row?.positions ?? []) p.status.label = 'Unknown — collector unavailable';
	});
	await signIn(page, OPERATOR);
	await page.setViewportSize({ width: 420, height: 900 });
	await page.goto(`/devices/${devices['core1']}`);
	await settled(page);
	await openPart(page, 'Collectors');
	const west = rowOf(page, 'west');
	await expect(west).toContainText('collector unavailable');
	const choice = west.getByLabel('How west polls it');
	await choice.scrollIntoViewIfNeeded({ timeout: 5000 });
	const box = await choice.boundingBox();
	expect((box?.x ?? 999) + (box?.width ?? 0)).toBeLessThanOrEqual(420);
	expect(await page.locator('.table-wrap').filter({ has: west }).evaluate((e) => e.scrollLeft)).toBe(0); // prettier-ignore
});

test('MPOS-009: a node with one collector shows nothing of a choice', async ({ page }) => {
	await rewrite(page, /\/api\/v1\/collectors$/, (json: { items: unknown[] }) => {
		json.items.length = 1;
	});
	await signIn(page, OPERATOR);
	await page.goto('/devices');
	await settled(page);
	await page.getByLabel('Select core1').check();
	const panel = page.getByRole('region', { name: 'Change selected devices' });
	await expect(panel).toContainText('Ping polls ICMP alone.');
	await expect(panel).not.toContainText('ollector');
	await expect(panel.getByLabel('Check from')).toHaveCount(0);
	await expect(page.getByTestId('bulk-collector')).toHaveCount(0);
	await moreFilters(page);
	for (const filter of ['Reached by one collector only', 'Not On everywhere'])
		await expect(page.getByLabel(filter)).toHaveCount(0);
});
