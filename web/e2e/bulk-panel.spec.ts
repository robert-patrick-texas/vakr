/**
 * The panel of a list that changes many rows at once, when the list changes under it (UI-011,
 * UI-014, META-009, META-013, E.55 #16).
 *
 * The panel names each selected row that the list does not show, so nobody changes a row out of
 * sight without a word. "Yes, retire" stands only for the selection it asked about. A change
 * that empties the last page of a list shows the page before it, with what the change did. The
 * devices made here are left retired, and the tags are taken off again.
 *
 * @packageDocumentation
 */
import type { APIRequestContext } from '@playwright/test';
import { make } from './edit-support.ts';
import { adminCsrf, unique } from './kiosk-support.ts';
import { expect, fixtures, moreFilters, settled, signIn, test } from './support.ts';

/**
 * Add a vakr tag to interfaces, or remove it, through the API (to put the seed back).
 *
 * @param request - A request context.
 * @param ids - Interface UUIDs.
 * @param tag - The tag.
 * @param add - Add (true) or remove (false).
 */
async function retag(request: APIRequestContext, ids: string[], tag: string, add: boolean) {
	const csrf = await adminCsrf(request);
	const body = { interfaces: ids, add: add ? [tag] : [], remove: add ? [] : [tag] };
	const answer = await request.post('/api/v1/interfaces/tags', { data: body, headers: csrf });
	expect(answer.status()).toBe(200);
}

test('E.55 #16: the panel names the selected devices that the list does not show', async ({
	page,
	request
}) => {
	const csrf = await adminCsrf(request);
	const name = unique('e2e-panel');
	await make(request, csrf, 'devices', { name, address: '198.51.100.1' });
	await signIn(page);
	const status = page.getByTestId('bulk-devices-status');
	const away = page.getByTestId('selected-away');
	const search = async (text: string) => {
		await page.getByLabel('Search', { exact: true }).fill(text);
		await page.getByRole('button', { name: 'Apply', exact: true }).click();
		await settled(page);
	};
	await page.goto(`/devices?search=${name}-none`);
	await settled(page);
	await expect(page.getByText('No device matches these filters.')).toBeVisible();
	await expect(status).toHaveCount(0); // nothing to act on
	await search(name);
	await page.getByLabel(`Select ${name}`).check();
	await expect(status).toHaveText('1 selected.');
	await expect(away).toHaveCount(0);
	await search(`${name}-none`);
	await expect(page.getByText('No device matches these filters.')).toBeVisible();
	await expect(away).toHaveText(`Selected, not in this list: ${name}.`);
	await page.setViewportSize({ width: 320, height: 900 });
	const root = page.locator('html');
	expect(await root.evaluate((e) => e.scrollWidth - e.clientWidth)).toBe(0); // WCAG 1.4.10
	await page.setViewportSize({ width: 1400, height: 1000 });
	// The question goes with the selection it was asked about.
	await page.getByRole('button', { name: 'Retire 1', exact: true }).click();
	await expect(page.getByRole('button', { name: 'Yes, retire 1 device(s)' })).toBeVisible();
	await page.getByRole('button', { name: 'Clear selection' }).click();
	await expect(page.getByRole('button', { name: /^Yes, retire/ })).toHaveCount(0);
	await expect(page.getByRole('button', { name: 'Retire 0', exact: true })).toBeDisabled();
	await expect(status).toBeFocused();
	await expect(away).toHaveCount(0);
});

test('E.55 #16: a change that empties the last page shows the page before it', async ({
	page,
	request
}) => {
	const csrf = await adminCsrf(request);
	const prefix = unique('e2e-pages');
	const made = await Promise.all(
		Array.from({ length: 26 }, (_, n) =>
			make(request, csrf, 'devices', {
				name: `${prefix}-${String(n).padStart(2, '0')}`,
				address: `198.51.100.${n + 10}`
			})
		)
	);
	await signIn(page);
	await page.goto(`/devices?search=${prefix}&limit=25&sort=name`);
	await settled(page);
	await page.getByLabel('Select all 25 on this page').check();
	await page.getByRole('button', { name: 'Next', exact: true }).click();
	await expect(page.getByText('Page 2: 1 of 26 devices')).toBeVisible();
	// More than 10 names fold, and their count shows.
	const away = page.getByTestId('selected-away');
	await expect(away.locator('summary')).toHaveText('Selected, not in this list: 25');
	await expect(away.locator('p')).toBeHidden();
	await away.locator('summary').click();
	await expect(away.locator('p')).toContainText(`${prefix}-00, ${prefix}-01`);
	await expect(away.locator('p')).toBeVisible();
	await page.getByRole('button', { name: 'Clear selection' }).click();
	await page.getByLabel('Select all 1 on this page').check();
	await page.getByRole('button', { name: 'Retire 1', exact: true }).click();
	await page.getByRole('button', { name: 'Yes, retire 1 device(s)' }).click();
	await expect(page.getByText('Page 1: 25 of 25 devices')).toBeVisible();
	const status = page.getByTestId('bulk-devices-status');
	await expect(status).toHaveText('0 selected. Retired 1 device(s); 0 were retired already.');
	await expect(status).toBeFocused();
	const gone = { data: { devices: made.slice(0, 25).map((d) => d.id) }, headers: csrf };
	expect((await request.post('/api/v1/devices/retire', gone)).status()).toBe(200);
});

test("E.55 #16: a device's other interfaces go back a page when the last one empties", async ({
	page
}) => {
	await signIn(page);
	await page.goto(`/devices/${fixtures().devices['core1']}`);
	await settled(page);
	await page.getByRole('button', { name: 'Show other interfaces' }).click();
	const pages = page.getByRole('navigation', { name: 'Pages of interfaces' });
	await page.getByLabel('Select core1 Gi0/0/1', { exact: true }).check();
	await pages.getByRole('button', { name: 'Next', exact: true }).click();
	await expect(pages).toContainText('Page 2:');
	await expect(page.getByTestId('selected-away')).toHaveText(
		'Selected, not in this list: Gi0/0/1.'
	);
	await page.getByRole('button', { name: 'Clear selection' }).click();
	await page.getByLabel(/Select all \d+\s+other interfaces shown/).check();
	await page.getByRole('button', { name: /^Apply to \d+$/ }).click();
	await expect(page.getByTestId('tier-status')).toContainText('0 selected. Changed');
	await expect(pages).toContainText('Page 1: 25 of 25 interfaces');
	await expect(page.getByText('No other interface matches.')).toHaveCount(0);
	// Page 2 opens again once it has rows, though its last answer here was empty.
	await page.getByRole('button', { name: 'Show ignored interfaces' }).click();
	await page.getByLabel(/Select all \d+\s+ignored interfaces shown/).check();
	await page.getByLabel('Action', { exact: true }).selectOption({ label: 'Stop ignoring' });
	await page.getByRole('button', { name: /^Apply to \d+$/ }).click();
	await expect(page.getByText('This device has no Ignored interfaces.')).toBeVisible();
	await pages.getByRole('button', { name: 'Next', exact: true }).click();
	await expect(pages).toContainText('Page 2:');
	await settled(page);
	await expect(pages).toContainText('Page 2:');
});

test('META-013: bulk tagging works through the interfaces not yet classified', async ({
	page,
	request
}) => {
	const fx = fixtures();
	const ids = [fx.interfaces['access2/Gi1/0/1'] ?? '', fx.interfaces['access2/Gi1/0/2'] ?? ''];
	await signIn(page);
	await page.goto('/interfaces?unclassified=true&search=access2');
	await settled(page);
	await expect((await moreFilters(page)).getByLabel('Only not yet classified')).toBeChecked();
	await page.getByLabel('Select all 2 on this page').check();
	await expect(page.getByTestId('bulk-status')).toContainText('2 selected');
	// A refused tag names its box and the reason, and takes the focus (E.55 #20, #21).
	const alert = page.getByRole('alert');
	await page.getByLabel('Tags to add').fill('e2e bulk');
	await page.getByRole('button', { name: 'Apply to 2' }).click();
	await expect(alert).toContainText("Not tagged. Tags to add: 'e2e bulk': use 1-64 letters");
	await expect(alert).toBeFocused();
	await page.getByLabel('Tags to add').fill('e2e-bulk');
	await page.getByRole('button', { name: 'Apply to 2' }).click();
	// The change emptied the list, and the panel still says what it did (E.55 #16).
	await expect(page.getByText('No interface matches these filters.')).toBeVisible();
	await expect(page.getByTestId('bulk-status')).toContainText('selected. Tagged 2 interface(s)');
	await expect(page.getByTestId('bulk-status')).toBeFocused();
	await page.goto('/interfaces?search=edge-b');
	await settled(page);
	await page.getByLabel('Select edge-b Gi0/0/0').check();
	await page.getByLabel('Select edge-b Gi0/0/1').check();
	await page.getByLabel('Tags to add').fill('e2e-bulk');
	await page.getByRole('button', { name: 'Apply to 2' }).click();
	await expect(alert).toContainText('inventory.toml');
	await expect(alert).toContainText('Managed by a file: edge-b Gi0/0/1');
	await retag(request, ids, 'e2e-bulk', false);
	await page.goto(`/devices/${fx.devices['access2']}`);
	await settled(page);
	await page.getByRole('button', { name: 'Show other interfaces' }).click();
	await page.getByLabel('Only not yet classified').check();
	await expect(page.getByRole('link', { name: 'Gi1/0/1' })).toBeVisible();
});
