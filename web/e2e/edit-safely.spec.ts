/**
 * Editing while someone else does: a form keeps what the admin typed, a stale save or retirement
 * offers Reload, and the keyboard keeps its place (DB-003, UI-011, META-009, META-014).
 *
 * @packageDocumentation
 */
import type { APIRequestContext, Page } from '@playwright/test';
import { adminCsrf, unique } from './kiosk-support.ts';
import { expect, settled, signIn, test } from './support.ts';

/** Each form: the API's word, the page, the field changed, its label, and what a new record needs. */
const FORMS = [
	['regions', '/sites/regions', 'description', 'Description', {}],
	['sites', '/sites', 'description', 'Description', {}],
	['devices', '/devices', 'comment', 'Comment', { address: '192.0.2.231' }],
	['dashboards', '/dashboards', 'description', 'Description', { widgets: [] }]
] as const;

/** A record made for one test. */
interface Made {
	id: string;
	name: string;
	version: number;
}

/**
 * Add a record through the API.
 *
 * @param request - A request context signed in as the admin.
 * @param csrf - Its CSRF header.
 * @param kind - Such as `regions`.
 * @param data - What it needs besides a name.
 * @returns The record.
 */
async function make(
	request: APIRequestContext,
	csrf: Record<string, string>,
	kind: string,
	data: object = {}
): Promise<Made> {
	const body = { data: { name: unique('e2e-edit'), ...data }, headers: csrf };
	const made = await request.post(`/api/v1/${kind}`, body);
	expect(made.status(), await made.text()).toBe(201);
	return (await made.json()) as Made;
}

/**
 * Change a record as someone else would, in another tab.
 *
 * @param request - A request context signed in as the admin.
 * @param csrf - Its CSRF header.
 * @param path - Such as `regions/<uuid>`.
 * @param data - The version and the change.
 */
async function change(
	request: APIRequestContext,
	csrf: Record<string, string>,
	path: string,
	data: object
): Promise<void> {
	const answer = await request.patch(`/api/v1/${path}`, { data, headers: csrf });
	expect(answer.status(), await answer.text()).toBe(200);
}

/**
 * Leave the tab for a while and come back to it.
 *
 * @param page - The page, with a fake clock.
 */
async function comeBack(page: Page): Promise<void> {
	await page.clock.fastForward('00:15');
	await page.evaluate(() => window.dispatchEvent(new Event('visibilitychange')));
	await page.clock.runFor('00:01');
}

for (const [kind, at, field, label, needs] of FORMS) {
	test(`DB-003: the form of ${kind} keeps typed text, and a stale save offers Reload`, async ({
		page,
		request
	}) => {
		const csrf = await adminCsrf(request);
		const record = await make(request, csrf, kind, needs);
		await page.clock.install();
		await signIn(page);
		await page.goto(`${at}/${record.id}/edit`);
		await settled(page);
		const input = page.getByLabel(label, { exact: true });
		await input.fill('typed here');
		await change(request, csrf, `${kind}/${record.id}`, {
			version: record.version,
			[field]: 'changed elsewhere'
		});
		await comeBack(page);
		await expect(input).toHaveValue('typed here');
		await page.getByRole('button', { name: /^Save/ }).click();
		await expect(page.getByText(/Someone changed this/).first()).toBeVisible();
		await expect(input).toHaveValue('typed here');
		await page.getByRole('button', { name: /^Reload/ }).click();
		await expect(input).toHaveValue('changed elsewhere');
		const gone = await request.delete(`/api/v1/${kind}/${record.id}`, { headers: csrf });
		expect(gone.ok()).toBe(true);
	});
}

test('DB-003, META-009: a stale retirement of a region offers Reload, and then works', async ({
	page,
	request
}) => {
	const csrf = await adminCsrf(request);
	const region = await make(request, csrf, 'regions');
	await signIn(page);
	await page.goto(`/sites/regions/${region.id}/edit`);
	await settled(page);
	await change(request, csrf, `regions/${region.id}`, { version: region.version, code: 'NEW' });
	await page.getByRole('button', { name: 'Retire region' }).click();
	await page.getByRole('button', { name: `Yes, retire ${region.name}` }).click();
	await expect(page.getByRole('alert')).toContainText('Someone changed this region');
	await expect(page.getByRole('alert')).toBeFocused();
	await page.getByRole('button', { name: 'Reload the region' }).click();
	await expect(page.getByTestId('place-saved')).toContainText('This is the newest version');
	await expect(page.getByTestId('place-saved')).toBeFocused();
	await expect(page.getByLabel('Code')).toHaveValue('NEW');
	await page.getByRole('button', { name: 'Retire region' }).click();
	await page.getByRole('button', { name: `Yes, retire ${region.name}` }).click();
	await expect(page).toHaveURL(/\/sites$/);
});

test('UI-011, WEB-T08: each step on a region leaves the keyboard on what it brought', async ({
	page
}) => {
	const name = unique('e2e-focus');
	await signIn(page);
	await page.goto('/sites/regions/new');
	await settled(page);
	const notice = page.getByTestId('place-saved');
	const press = (button: string) => page.getByRole('button', { name: button }).press('Enter');
	await page.getByLabel('Name', { exact: true }).fill(name);
	await press('Add region');
	await expect(notice).toBeFocused();
	await press('Add another region');
	await expect(page.getByLabel('Name', { exact: true })).toBeFocused();
	await page.getByRole('link', { name: '← Sites' }).click();
	await page.getByRole('link', { name: `Edit region ${name}` }).click();
	await page.getByLabel('Code').fill('F');
	await press('Save changes');
	await expect(notice).toContainText('code: none -> F');
	await expect(notice).toBeFocused();
	await press('Retire region');
	await expect(page.getByRole('button', { name: `Yes, retire ${name}` })).toBeFocused();
	await press('Keep it');
	await expect(page.getByRole('button', { name: 'Retire region' })).toBeFocused();
	await press('Retire region');
	await press(`Yes, retire ${name}`);
	await expect(page).toHaveURL(/\/sites$/);
	await expect(page.locator('#main')).toBeFocused();
	await page.getByLabel('Show retired sites and regions').check();
	await page.getByRole('link', { name: `Edit region ${name}` }).click();
	await press('Restore region');
	await expect(notice).toContainText('retired');
	await expect(notice).toBeFocused();
	await press('Retire region');
	await press(`Yes, retire ${name}`);
	await expect(page).toHaveURL(/\/sites$/);
});

test('META-014: a renamed region’s path changes on lists already read', async ({
	page,
	request
}) => {
	const csrf = await adminCsrf(request);
	const region = await make(request, csrf, 'regions');
	const site = await make(request, csrf, 'sites', { region: region.id });
	const renamed = `${region.name}-renamed`;
	await signIn(page);
	// Every step follows a link, so the lists stay in memory between the pages.
	await page.goto('/sites');
	await settled(page);
	await page.getByRole('link', { name: `Devices: ${site.name} (${region.name})` }).click();
	await expect(page.getByTestId('browsing')).toContainText(`${site.name} (${region.name})`);
	await page.getByRole('link', { name: 'Sites', exact: true }).click();
	await page.getByRole('link', { name: `Edit region ${region.name}` }).click();
	await page.getByLabel('Name', { exact: true }).fill(renamed);
	await page.getByRole('button', { name: 'Save changes' }).click();
	await page.getByRole('link', { name: 'Back to sites' }).first().click();
	await page.getByRole('link', { name: `Devices: ${site.name} (${renamed})` }).click();
	await expect(page.getByTestId('browsing')).toContainText(`${site.name} (${renamed})`);
	for (const path of [`sites/${site.id}`, `regions/${region.id}`]) {
		expect((await request.delete(`/api/v1/${path}`, { headers: csrf })).ok()).toBe(true);
	}
});

test('META-014, E.41 #7: a region retired in another tab is refused, and no longer offered', async ({
	page,
	request
}) => {
	const csrf = await adminCsrf(request);
	const region = await make(request, csrf, 'regions');
	await signIn(page);
	await page.goto('/sites/new');
	await settled(page);
	await page.getByLabel('Name', { exact: true }).fill(unique('e2e-edit'));
	await page.getByLabel('Region').selectOption(region.name);
	expect((await request.delete(`/api/v1/regions/${region.id}`, { headers: csrf })).ok()).toBe(true);
	await page.getByRole('button', { name: 'Add site' }).click();
	await expect(page.locator('#site-region-note')).toContainText('Problem:');
	const offered = page.getByLabel('Region').locator('option', { hasText: region.name });
	await expect(offered).toHaveCount(0);
});
