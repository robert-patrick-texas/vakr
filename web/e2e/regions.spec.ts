/**
 * Regions (META-014, META-015, E.41): the tree on the Sites page; adding, moving, retiring and
 * restoring one; what a file manages and what operators see; and two sites of one name told
 * apart.
 *
 * The seed: `Americas` holds `Depot`, which has no code, and `Central`, which holds
 * `Dallas DC1` and the empty `North`. `inventory.toml` manages `Europe`, which holds
 * `Frankfurt`. `Austin` is in no region.
 *
 * @packageDocumentation
 */
import type { APIRequestContext, Page } from '@playwright/test';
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

/**
 * The first cell of each row of the tree, as a screen reader gets it.
 *
 * @param page - The page.
 * @returns The places, in order.
 */
async function places(page: Page): Promise<string[]> {
	const cells = await page.locator('#sites-h ~ * tbody th, #sites-h ~ * * tbody th').all();
	const texts = await Promise.all(cells.map((c) => c.textContent()));
	return texts.map((t) => (t ?? '').replace(/\s+/g, ' ').trim());
}

test('META-014, META-015: the Sites page shows the sites under their regions', async ({ page }) => {
	await signIn(page);
	await page.goto('/sites');
	await settled(page);
	expect([...new Set(await places(page))]).toEqual([
		'Region Americas',
		'Depot (Americas)',
		'Region Americas > Central',
		'Dallas DC1 (Americas > Central)',
		'Region Americas > Central > North (empty)',
		'Region Europe',
		'Frankfurt (Europe)',
		'No region',
		'Austin'
	]);
	// Each step of the tree stands further in, and the sites without a region start again.
	const left = async (name: string) =>
		Number.parseFloat(
			await page
				.locator('tbody th', { hasText: name })
				.first()
				.evaluate((e) => getComputedStyle(e).paddingLeft)
		);
	expect(await left('Depot')).toBeGreaterThan(await left('Region Europe'));
	expect(await left('Dallas DC1')).toBeGreaterThan(await left('Depot'));
	expect(await left('Austin')).toBe(await left('Frankfurt'));
	await expect(page.getByTestId('sites-without-code')).toHaveText('1 site(s) have no code.');
	await expect(page.getByRole('row', { name: /Depot/ })).toContainText('No code');
	await page.getByRole('link', { name: 'Devices: region Americas', exact: true }).click();
	await settled(page);
	await expect(page.getByTestId('browsing')).toContainText('region Americas');
	await expect(page.getByRole('link', { name: 'core1', exact: true })).toBeVisible();
});

test('META-014: without regions, the Sites page is a plain list of sites', async ({ page }) => {
	await signIn(page);
	const empty = { items: [], page: { limit: 500, next_cursor: null, total: 0 } };
	await page.route('**/api/v1/regions?**', (route) => route.fulfill({ json: empty }));
	await page.route('**/api/v1/sites?**', async (route) => {
		const answer = await route.fetch();
		const body = await answer.json();
		body.items.forEach((s: { region: null }) => (s.region = null));
		await route.fulfill({ response: answer, json: body });
	});
	await page.goto('/sites');
	await settled(page);
	expect(await places(page)).toEqual(['Austin', 'Dallas DC1', 'Depot', 'Frankfurt']);
	await expect(page.getByRole('columnheader', { name: 'Site', exact: true })).toBeVisible();
	const first = page.locator('tbody th').first();
	expect(await first.evaluate((e) => getComputedStyle(e).getPropertyValue('--depth'))).toBe('0');
});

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
	await expect(page.getByRole('alert')).toContainText('correct the fields');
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
		'Europe'
	]);
	await expect(page.getByTestId('region-holds')).toContainText('1 site(s) and 1 region(s)');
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
	await expect(page.getByRole('alert')).toContainText('still holds 1 site(s) and 0 region(s)');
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
	await expect(page.locator('#region-parent-note')).toContainText('Managed by inventory.toml');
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
	await expect(page.getByTestId('bulk-devices-status')).toContainText('Moved 1 device(s)');
	await page.goto(`/devices/${device}`);
	await settled(page);
	await expect(page.locator('.header-facts')).toContainText('Dallas DC1 (Americas > Central)');
	// Put the seed back.
	const back = { data: { devices: [device], site: fx.sites['Austin'] }, headers: csrf };
	expect((await request.post('/api/v1/devices/move', back)).status()).toBe(200);
	await retire(request, csrf, `sites/${twin}`);
	await retire(request, csrf, `regions/${region}`);
});
