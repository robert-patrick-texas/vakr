/**
 * Regions (META-014, META-015, E.41): adding, moving, retiring and
 * restoring one; what a file manages and what operators see; and two sites of one name told
 * apart.
 *
 * `regions-tree.spec.ts` tells which regions the seed has.
 *
 * @packageDocumentation
 */
import type { APIRequestContext } from '@playwright/test';
import { adminCsrf, unique } from './kiosk-support.ts';
import { OPERATOR, expect, fixtures, settled, signIn, test } from './support.ts';

/**
 * Add a region or a site through the API.
 *
 * @param request - A request context signed in as the admin.
 * @param csrf - Its CSRF header.
 * @param kind - `regions` or `sites`.
 * @param data - The body.
 * @returns The new record's UUID.
 */
async function add(
	request: APIRequestContext,
	csrf: Record<string, string>,
	kind: 'regions' | 'sites',
	data: Record<string, string>
): Promise<string> {
	const made = await request.post(`/api/v1/${kind}`, { data, headers: csrf });
	expect(made.status(), await made.text()).toBe(201);
	return ((await made.json()) as { id: string }).id;
}

/**
 * Retire a region or a site, so later tests don't see it.
 *
 * @param request - A request context signed in as the admin.
 * @param csrf - Its CSRF header.
 * @param path - Such as `sites/<uuid>`.
 */
async function retire(
	request: APIRequestContext,
	csrf: Record<string, string>,
	path: string
): Promise<void> {
	expect((await request.delete(`/api/v1/${path}`, { headers: csrf })).status()).toBe(200);
}

test('META-014, META-009: an admin adds, moves, retires and restores a region', async ({
	page
}) => {
	const name = unique('e2e-region');
	await signIn(page);
	await page.goto('/sites');
	await settled(page);
	await page.getByRole('link', { name: 'Add a region' }).click();
	await settled(page);
	await page.getByLabel('Name', { exact: true }).fill('CENTRAL');
	await page.getByLabel('Parent').selectOption('Americas');
	await page.getByRole('button', { name: 'Add region' }).click();
	await expect(page.getByRole('alert')).toContainText('Correct the marked fields.');
	await expect(page.getByRole('alert')).toBeFocused();
	await expect(page.getByLabel('Name', { exact: true })).toHaveAttribute('aria-invalid', 'true');
	await page.getByLabel('Name', { exact: true }).fill(name);
	await page.getByRole('button', { name: 'Add region' }).click();
	await expect(page.getByTestId('place-saved')).toContainText(`Added ${name}`);
	await page.getByRole('link', { name: 'Back to sites' }).click();
	await settled(page);
	await page.getByRole('link', { name: `Edit region Americas > ${name}` }).click();
	await settled(page);
	// The stored parent is chosen; then the region moves to the top.
	await expect(page.getByLabel('Parent').locator('option:checked')).toHaveText('Americas');
	await page.getByLabel('Parent').selectOption('None');
	await page.getByRole('button', { name: 'Save changes' }).click();
	await expect(page.getByTestId('place-saved')).toContainText('parent: Americas -> none');
	await page.getByRole('button', { name: 'Retire region' }).click();
	await page.getByRole('button', { name: `Yes, retire ${name}` }).click();
	await expect(page).toHaveURL(/\/sites$/);
	await settled(page);
	await expect(page.getByRole('row', { name: new RegExp(name) })).toHaveCount(0);
	await page.getByLabel('Show retired sites and regions').check();
	await expect(page.getByRole('row', { name: new RegExp(name) })).toContainText('Retired');
	await page.getByRole('link', { name: `Edit region ${name}` }).click();
	await settled(page);
	await page.getByRole('button', { name: 'Restore region' }).click();
	await page.getByRole('button', { name: 'Retire region' }).click();
	await page.getByRole('button', { name: `Yes, retire ${name}` }).click();
	await expect(page).toHaveURL(/\/sites$/);
});

test('META-014, E.41 #7, #8: no region goes inside itself, and one in use is not retired', async ({
	page,
	request
}) => {
	const fx = fixtures();
	await signIn(page);
	await page.goto(`/sites/regions/${fx.regions['Central']}/edit`);
	await settled(page);
	await expect(page.getByLabel('Parent').locator('option')).toHaveText([
		'None',
		'Americas',
		'Europe',
		'North America',
		'North America > United States',
		'North America > United States > Midwest',
		'North America > United States > Midwest > Illinois'
	]);
	await expect(page.getByTestId('region-holds')).toContainText('1 site and 1 region');
	await expect(page.getByRole('button', { name: 'Retire region' })).toHaveCount(0);
	// A site put in it after the page opened: the API refuses, in words.
	await page.goto(`/sites/regions/${fx.regions['North']}/edit`);
	await settled(page);
	const csrf = await adminCsrf(request);
	const site = await add(request, csrf, 'sites', {
		name: unique('e2e-late'),
		region: fx.regions['North'] ?? ''
	});
	await page.getByRole('button', { name: 'Retire region' }).click();
	await page.getByRole('button', { name: 'Yes, retire North' }).click();
	await expect(page.getByRole('alert')).toContainText('still holds 1 site and 0 regions');
	await retire(request, csrf, `sites/${site}`);
});

test('META-008, SEC-006: a file’s region is read-only, and operators change none', async ({
	page
}) => {
	const id = fixtures().regions['Europe'];
	await signIn(page);
	await page.goto(`/sites/regions/${id}/edit`);
	await settled(page);
	await expect(page.getByTestId('managed-by-file')).toContainText('inventory.toml');
	await expect(page.getByLabel('Name', { exact: true })).toBeDisabled();
	await expect(page.locator('#region-parent-note')).toHaveText('Managed by inventory.toml.');
	await expect(page.locator('.inventory-form .problem')).toHaveCount(0);
	await expect(page.getByRole('button', { name: 'Save changes' })).toHaveCount(0);
	await page.context().clearCookies();
	await signIn(page, OPERATOR);
	await page.goto('/sites');
	await settled(page);
	await expect(page.getByRole('row', { name: /Region Europe/ })).toBeVisible();
	await expect(page.getByRole('link', { name: /^(Edit|Add a) / })).toHaveCount(0);
	await page.goto('/sites/regions/new');
	await expect(page.getByText('Only an admin can add regions.')).toBeVisible();
	await page.goto(`/sites/regions/${id}/edit`);
	await expect(page.getByText('Only an admin can change regions.')).toBeVisible();
});

test('META-015: a shared name is saved with a warning, and a taken code is refused', async ({
	page,
	request
}) => {
	await signIn(page);
	await page.goto('/sites/new');
	await settled(page);
	await page.getByLabel('Name', { exact: true }).fill('Austin');
	await page.getByLabel('Region').selectOption('Americas');
	await page.getByLabel('Code').fill('dal1');
	await page.getByRole('button', { name: 'Add site' }).click();
	await expect(page.locator('#site-code-note')).toContainText('Problem:');
	await expect(page.locator('#site-code-note')).toContainText('Dallas DC1');
	await page.getByLabel('Code').fill('');
	const made = page.waitForResponse((r) => r.request().method() === 'POST' && r.ok());
	await page.getByRole('button', { name: 'Add site' }).click();
	const { id } = (await (await made).json()) as { id: string };
	await expect(page.getByTestId('place-saved')).toContainText('Added Austin');
	await expect(page.getByTestId('place-saved')).toContainText('Warning:');
	await retire(request, await adminCsrf(request), `sites/${id}`);
});

test('E.73 #5: a search marks the site that is retired, and says how many it found', async ({
	page,
	request
}) => {
	const csrf = await adminCsrf(request);
	const name = unique('e2e-search');
	await add(request, csrf, 'sites', { name: `${name} open` });
	const closed = await add(request, csrf, 'sites', { name: `${name} closed` });
	await retire(request, csrf, `sites/${closed}`);
	await signIn(page);
	await page.goto(`/search?q=${name}`);
	await settled(page);
	await expect(page.getByRole('main')).toContainText('2 sites.');
	const hits = page.locator('ul.hits li');
	await expect(hits.filter({ hasText: `${name} closed` })).toContainText('Retired');
	await expect(hits.filter({ hasText: `${name} open` })).not.toContainText('Retired');
	// The one hit opens its page, which says it too (E.62 #22).
	await page.goto(`/search?q=${encodeURIComponent(`${name} closed`)}`);
	await expect(page).toHaveURL(new RegExp(`/sites/${closed}`));
	await expect(page.getByRole('main')).toContainText('Retired');
});

test('META-015, E.41 #5: two sites of one name are told apart, and a device goes to the right one', async ({
	page,
	request
}) => {
	const fx = fixtures();
	const csrf = await adminCsrf(request);
	const region = await add(request, csrf, 'regions', { name: unique('e2e-twin') });
	const twin = await add(request, csrf, 'sites', { name: 'Dallas DC1', region });
	const path = (await (await request.get(`/api/v1/regions/${region}`)).json()).path as string;
	await signIn(page);
	await page.goto('/sites');
	await settled(page);
	for (const label of ['Dallas DC1 (Americas > Central)', `Dallas DC1 (${path})`]) {
		await expect(page.getByRole('link', { name: `Edit ${label}`, exact: true })).toBeVisible();
	}
	await page.goto('/search?q=Dallas');
	await settled(page);
	for (const at of ['Americas > Central', path]) {
		await expect(page.getByRole('link', { name: `Dallas DC1 (${at})`, exact: true })).toBeVisible();
	}
	// One at a time on its form, and back in bulk: the list says which Dallas it is.
	const device = fx.devices['access2'];
	await page.goto(`/devices/${device}/edit`);
	await settled(page);
	await expect(page.getByLabel('Site', { exact: true })).toHaveValue(fx.sites['Austin'] ?? '');
	await page.getByLabel('Site', { exact: true }).selectOption(`Dallas DC1 (${path})`);
	await page.getByRole('button', { name: 'Save changes' }).click();
	await page.goto(`/devices?site=${twin}`);
	await settled(page);
	await expect(page.getByTestId('browsing')).toContainText(`site Dallas DC1 (${path})`);
	const row = page.getByRole('row', { name: /access2/ });
	await expect(row).toContainText(path);
	await page.getByLabel('Select access2').check();
	await page.getByLabel('Move to site').selectOption('Dallas DC1 (Americas > Central)');
	await page.getByRole('button', { name: 'Move 1' }).click();
	await expect(page.getByTestId('bulk-devices-status')).toContainText('Moved 1 device');
	await page.goto(`/devices/${device}`);
	await settled(page);
	await expect(page.getByRole('navigation', { name: 'Place' }).getByRole('listitem')).toHaveText([
		'Americas > Central',
		'Dallas DC1',
		'access2'
	]);
	// Put the seed back.
	const back = { data: { devices: [device], site: fx.sites['Austin'] }, headers: csrf };
	expect((await request.post('/api/v1/devices/move', back)).status()).toBe(200);
	await retire(request, csrf, `sites/${twin}`);
	await retire(request, csrf, `regions/${region}`);
});
