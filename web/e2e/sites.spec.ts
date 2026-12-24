/**
 * Site management in the web UI: add, change, retire, and restore a site; move and retire
 * devices from the device list, and give them one state (META-006, META-008, META-009, META-025,
 * DB-003, SEC-006, E.37, E.44).
 *
 * Every write goes to the real API of the `normal` harness. The seeded
 * `Frankfurt` site and `edge-b` are managed by `inventory.toml`, so they are
 * read-only. Each test makes its own sites and devices with unique names and
 * leaves them retired, so the specs after this one see the seed as it was.
 *
 * @packageDocumentation
 */
import type { APIRequestContext, Page } from '@playwright/test';
import { adminCsrf, unique } from './kiosk-support.ts';
import { OPERATOR, expect, fixtures, settled, signIn, test, moreFilters } from './support.ts';

/**
 * Add a device through the API.
 *
 * @param request - A request context, signed in as the admin.
 * @param csrf - Its CSRF header (`adminCsrf`).
 * @param name - Device name.
 * @param address - Poll address.
 * @param site - Site name, if any.
 * @returns The device UUID.
 */
async function addDevice(
	request: APIRequestContext,
	csrf: Record<string, string>,
	name: string,
	address: string,
	site: string | null = null
): Promise<string> {
	const data = { name, address, ...(site ? { site } : {}) };
	const made = await request.post('/api/v1/devices', { data, headers: csrf });
	expect(made.status()).toBe(201);
	return ((await made.json()) as { id: string }).id;
}

/**
 * Show the device list filtered by a search, retired devices included.
 *
 * @param page - The page.
 * @param search - The search text.
 */
async function listDevices(page: Page, search: string): Promise<void> {
	await page.getByLabel('Search', { exact: true }).fill(search);
	await page.getByRole('button', { name: 'Apply' }).click();
	await settled(page);
}

test('META-006, DB-003: an admin adds and changes a site', async ({ page, request }) => {
	const name = unique('e2e-site');
	await signIn(page);
	await page.goto('/sites');
	await page.getByRole('link', { name: 'Add a site' }).click();
	await page.getByLabel('Name', { exact: true }).fill(name);
	await page.getByLabel('Region').selectOption('Americas > Central');
	await page.getByRole('button', { name: 'Add site' }).click();
	await expect(page.getByTestId('place-saved')).toContainText(`Added ${name}`);
	await page.getByRole('link', { name: 'Back to sites' }).click();
	await settled(page);
	await page.getByRole('link', { name: `Edit ${name}` }).click();
	await settled(page);
	await page.getByLabel('Time zone').fill('Mars/Olympus');
	await page.getByRole('button', { name: 'Save changes' }).click();
	await expect(page.getByRole('alert')).toContainText('Correct the marked fields.');
	await expect(page.locator('#site-time_zone-note')).toContainText('IANA');
	await expect(page.getByLabel('Time zone')).toHaveAttribute('aria-invalid', 'true');
	await page.getByLabel('Time zone').fill('Europe/Berlin');
	await page.getByRole('button', { name: 'Save changes' }).click();
	await expect(page.getByTestId('place-saved')).toContainText('time_zone: none -> Europe/Berlin');
	// Someone else saves: the form, still on the old version, must not overwrite them (DB-003).
	const id = new URL(page.url()).pathname.split('/')[2] ?? '';
	const csrf = await adminCsrf(request);
	const stored = await (await request.get(`/api/v1/sites/${id}`)).json();
	const other = { version: stored.version, description: 'changed elsewhere' };
	expect((await request.patch(`/api/v1/sites/${id}`, { data: other, headers: csrf })).ok()).toBe(
		true
	);
	await page.getByLabel('Code').fill('E2E1');
	await page.getByRole('button', { name: 'Save changes' }).click();
	await expect(page.getByRole('alert')).toContainText('Someone changed this site');
	await page.getByRole('button', { name: 'Reload the site' }).click();
	await expect(page.getByLabel('Description')).toHaveValue('changed elsewhere');
	expect((await request.delete(`/api/v1/sites/${id}`, { headers: csrf })).ok()).toBe(true);
});

test('META-009, E.37: a site that holds devices is not retired; retire and restore', async ({
	page,
	request
}) => {
	const name = unique('e2e-site');
	const device = unique('e2e-at-site');
	const csrf = await adminCsrf(request);
	const made = await request.post('/api/v1/sites', { data: { name }, headers: csrf });
	const id = ((await made.json()) as { id: string }).id;
	const held = await addDevice(request, csrf, device, '192.0.2.240', name);
	await signIn(page);
	await page.goto(`/sites/${id}/edit`);
	await settled(page);
	await expect(page.getByTestId('site-holds')).toContainText('1 device(s) name this site');
	await expect(page.getByRole('button', { name: 'Retire site' })).toHaveCount(0);
	await page.getByRole('link', { name: 'Show these devices' }).click();
	await settled(page);
	await page.getByLabel(`Select ${device}`).check();
	await page.getByLabel('Move to site').selectOption('No site');
	await page.getByRole('button', { name: 'Move 1' }).click();
	await expect(page.getByTestId('bulk-devices-status')).toContainText('Moved 1 device(s)');
	await page.goto(`/sites/${id}/edit`);
	await settled(page);
	await page.getByRole('button', { name: 'Retire site' }).click();
	await page.getByRole('button', { name: `Yes, retire ${name}` }).click();
	await expect(page).toHaveURL(/\/sites$/);
	await settled(page);
	await expect(page.getByRole('row', { name: new RegExp(name) })).toHaveCount(0);
	await page.getByLabel('Show retired sites').check();
	await expect(page.getByRole('row', { name: new RegExp(name) })).toContainText('Retired');
	await page.getByRole('link', { name: `Edit ${name}` }).click();
	await settled(page);
	await page.getByRole('button', { name: 'Restore site' }).click();
	await expect(page.getByRole('button', { name: 'Retire site' })).toBeVisible();
	// Leave the site and the device retired for the specs that follow.
	expect((await request.delete(`/api/v1/sites/${id}`, { headers: csrf })).ok()).toBe(true);
	const gone = { data: { devices: [held] }, headers: csrf };
	expect((await request.post('/api/v1/devices/retire', gone)).status()).toBe(200);
});

test('E.37, META-008: bulk moves and retirements are all or nothing', async ({ page, request }) => {
	const prefix = unique('e2e-bulk');
	const csrf = await adminCsrf(request);
	await addDevice(request, csrf, `${prefix}-a`, '192.0.2.241');
	await addDevice(request, csrf, `${prefix}-b`, '192.0.2.242');
	await signIn(page);
	await page.goto('/devices');
	await settled(page);
	await listDevices(page, prefix);
	await page.getByLabel('Select all 2 on this page').check();
	await page.getByLabel('Move to site').selectOption('Austin');
	await page.getByRole('button', { name: 'Move 2' }).click();
	const status = page.getByTestId('bulk-devices-status');
	await expect(status).toContainText('Moved 2 device(s)');
	await expect(page.getByRole('row', { name: new RegExp(`${prefix}-a`) })).toContainText('Austin');
	// A device inventory.toml manages refuses the whole change; nothing moves.
	await page.getByLabel(`Select ${prefix}-a`).check();
	await listDevices(page, `${prefix}-none`); // an empty list keeps the selection (E.55 #16)
	await expect(page.getByText('No device matches these filters.')).toBeVisible();
	await expect(status).toContainText('1 selected');
	await listDevices(page, 'edge-b');
	await page.getByLabel('Select edge-b').check();
	await expect(status).toContainText('2 selected');
	await page.getByLabel('Move to site').selectOption('No site');
	await page.getByRole('button', { name: 'Move 2' }).click();
	const alert = page.getByRole('alert');
	await expect(alert).toContainText('inventory.toml');
	await expect(alert).toContainText('edge-b: Managed by inventory.toml');
	await page.getByRole('button', { name: 'Clear selection' }).click();
	await listDevices(page, prefix);
	await expect(page.getByRole('row', { name: new RegExp(`${prefix}-a`) })).toContainText('Austin');
	await page.getByLabel('Select all 2 on this page').check();
	await page.getByRole('button', { name: 'Retire 2' }).click();
	await page.getByRole('button', { name: 'Yes, retire 2 device(s)' }).click();
	// The change emptied the list, and the panel still says what it did (E.55 #16).
	await expect(page.getByText('No device matches these filters.')).toBeVisible();
	await expect(status).toContainText('0 selected. Retired 2 device(s)');
	await expect(status).toBeFocused();
});

test('E.44, META-025: Set state gives the selected devices one state', async ({
	page,
	request
}) => {
	const prefix = unique('e2e-state');
	const csrf = await adminCsrf(request);
	await addDevice(request, csrf, `${prefix}-a`, '192.0.2.243');
	await addDevice(request, csrf, `${prefix}-b`, '192.0.2.244');
	await signIn(page);
	await page.goto('/devices');
	await settled(page);
	await listDevices(page, prefix);
	await page.getByLabel('Select all 2 on this page').check();
	const choices = page.getByLabel('Set state').locator('option:not([disabled])');
	await expect(choices).toHaveText(['Active', 'Maintenance', 'Ping', 'Disabled']);
	await page.getByLabel('Set state').selectOption('Ping');
	await page.getByRole('button', { name: 'Set 2' }).click();
	const status = page.getByTestId('bulk-devices-status');
	await expect(status).toContainText('Set 2 device(s) to Ping; 0 had it already.');
	await expect(page.getByRole('row', { name: new RegExp(`${prefix}-a`) })).toContainText('Ping');
	await (await moreFilters(page)).getByLabel('Admin state').selectOption('ping');
	await settled(page);
	await expect(page.getByRole('row', { name: new RegExp(`${prefix}-b`) })).toBeVisible();
	await page.getByLabel('Select all 2 on this page').check();
	await page.getByLabel('Set state').selectOption('Active');
	await page.getByRole('button', { name: 'Set 2' }).click();
	await expect(page.getByText('No device matches these filters.')).toBeVisible();
	await expect(status).toContainText('Set 2 device(s) to Active'); // on an empty list (E.55 #16)
	// Leave the devices retired for the specs that follow.
	await page.getByLabel('Admin state').selectOption('');
	await settled(page);
	await page.getByLabel('Select all 2 on this page').check();
	await page.getByRole('button', { name: 'Retire 2' }).click();
	await page.getByRole('button', { name: 'Yes, retire 2 device(s)' }).click();
	await expect(status).toContainText('Retired 2 device(s)');
});

test('META-026, SEC-006: an operator sets a state on the list and on the page, and nothing else', async ({
	page,
	request
}) => {
	const prefix = unique('e2e-op-state');
	const csrf = await adminCsrf(request);
	const id = await addDevice(request, csrf, `${prefix}-a`, '192.0.2.233');
	await signIn(page, OPERATOR);
	await page.goto('/devices');
	await settled(page);
	await listDevices(page, prefix);
	await page.getByLabel('Select all 1 on this page').check();
	await expect(page.getByLabel('Move to site')).toHaveCount(0);
	await expect(page.getByRole('button', { name: 'Retire 1' })).toHaveCount(0);
	await page.getByLabel('Set state').selectOption('Maintenance');
	await page.getByRole('button', { name: 'Set 1' }).click();
	const status = page.getByTestId('bulk-devices-status');
	await expect(status).toContainText('Set 1 device(s) to Maintenance; 0 had it already.');
	await page.goto(`/devices/${id}`);
	await settled(page);
	await expect(page.getByTestId('state-in-force')).toHaveText('Maintenance');
	await expect(page.getByRole('link', { name: 'Edit device' })).toHaveCount(0);
	await page.getByLabel('vakr state').selectOption('Active');
	await page.getByRole('button', { name: 'Set state' }).click();
	await expect(page.getByRole('status').filter({ hasText: 'Set to Active.' })).toBeVisible();
	await expect(page.getByTestId('state-in-force')).toHaveText('Active');
	// Leave the device retired for the specs that follow.
	const gone = await request.delete(`/api/v1/devices/${id}`, { headers: csrf });
	expect(gone.ok()).toBe(true);
});

test('E.37: a retired site keeps its name where something refers to it', async ({
	page,
	request
}) => {
	const name = unique('e2e-old-site');
	const csrf = await adminCsrf(request);
	const made = await request.post('/api/v1/sites', { data: { name }, headers: csrf });
	const id = ((await made.json()) as { id: string }).id;
	expect((await request.delete(`/api/v1/sites/${id}`, { headers: csrf })).ok()).toBe(true);
	const widgets = [{ kind: 'device_selection', title: 'Old site', criteria: { site_id: id } }];
	const data = { name: unique('e2e-board'), widgets };
	const board = await request.post('/api/v1/dashboards', { data, headers: csrf });
	expect(board.status()).toBe(201);
	const boardId = ((await board.json()) as { id: string }).id;
	const site = page.getByRole('combobox', { name: 'Site', exact: true });
	await signIn(page);
	await page.goto(`/devices?site=${id}`); // the Devices link of a retired site on /sites
	await settled(page);
	await expect(page.getByTestId('browsing')).toContainText(`site ${name} (retired)`);
	await expect(site).toHaveValue(id);
	await page.goto(`/dashboards/${boardId}/edit`);
	await settled(page);
	await expect(site).toHaveValue(id);
	await expect(site.locator('option:checked')).toHaveText(`${name} (retired)`);
	// Only where an admin chooses a site for a device is a retired site not offered.
	await page.goto('/devices/new');
	await settled(page);
	await expect(site.locator('option', { hasText: name })).toHaveCount(0);
	const gone = await request.delete(`/api/v1/dashboards/${boardId}`, { headers: csrf });
	expect(gone.ok()).toBe(true);
});

test('META-008: a site inventory.toml manages is read-only', async ({ page }) => {
	await signIn(page);
	await page.goto(`/sites/${fixtures().sites['Frankfurt']}/edit`);
	await settled(page);
	await expect(page.getByTestId('managed-by-file')).toContainText('inventory.toml');
	await expect(page.getByLabel('Region')).toBeDisabled();
	await expect(page.locator('#site-region-note')).toHaveText('Managed by inventory.toml.');
	await expect(page.locator('.inventory-form .problem')).toHaveCount(0);
	await expect(page.getByRole('button', { name: 'Save changes' })).toHaveCount(0);
	await expect(page.getByTestId('site-holds')).toContainText('name this site');
});

test('SEC-006: operators see sites, and devices with Set state alone', async ({ page }) => {
	await signIn(page, OPERATOR);
	await page.goto('/sites');
	await settled(page);
	await expect(page.getByRole('row', { name: /Austin/ })).toBeVisible();
	await expect(page.getByRole('link', { name: 'Add a site' })).toHaveCount(0);
	await expect(page.getByRole('link', { name: /^Edit / })).toHaveCount(0);
	await page.goto('/devices');
	await settled(page);
	await page.getByLabel('Select core1').check(); // a state is open to operators (ADR-040)
	await expect(page.getByRole('heading', { name: 'Change selected devices' })).toBeVisible();
	await expect(page.getByLabel('Set state')).toBeVisible();
	await expect(page.getByLabel('Move to site')).toHaveCount(0);
	await expect(page.getByRole('button', { name: /^Retire/ })).toHaveCount(0);
	await page.goto('/sites/new');
	await expect(page.getByText('Only an admin can add sites.')).toBeVisible();
});
