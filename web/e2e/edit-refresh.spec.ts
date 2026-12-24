/**
 * What an open edit page reads again, and what it leaves alone (DB-003, UI-011, UI-014): the facts
 * and counts follow the stored record, the form stays on the version it opened, and a Reload that
 * fails never claims to have worked.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { FORMS, change, comeBack, make } from './edit-support.ts';
import { adminCsrf } from './kiosk-support.ts';
import { OPERATOR, expect, fixtures, openForm, settled, signIn, test } from './support.ts';

/**
 * Open the page of an interface that no other test here uses.
 *
 * @param page - The page.
 * @param name - Such as `access2/Gi1/0/1`.
 * @returns The path of its annotation in the API, without `/api/v1/`.
 */
async function openInterface(page: Page, name: string): Promise<string> {
	const id = fixtures().interfaces[name];
	await page.goto(`/interfaces/${id}`);
	await settled(page);
	return `interfaces/${id}/annotation`;
}

for (const [kind, at, field, label, needs] of FORMS) {
	test(`DB-003, UI-014: a Reload of ${kind} that fails keeps the form, and says so`, async ({
		page,
		request
	}) => {
		const csrf = await adminCsrf(request);
		const record = await make(request, csrf, kind, needs);
		const path = `/api/v1/${kind}/${record.id}`;
		await page.clock.install();
		await signIn(page);
		await page.goto(`${at}/${record.id}/edit`);
		await settled(page);
		const input = page.getByLabel(label, { exact: true });
		await input.fill('typed here');
		const theirs = { version: record.version, [field]: 'changed elsewhere' };
		await change(request, csrf, `${kind}/${record.id}`, theirs);
		await page.getByRole('button', { name: /^Save/ }).click();
		const reload = page.getByRole('button', { name: /^Reload/ });
		await expect(reload).toBeVisible();
		const away = (url: URL) => [path, `${path}/record`].includes(url.pathname);
		await page.route(away, (route) => route.fulfill({ status: 503, body: '' }));
		await reload.click();
		// Two retries, after 1 s and 2 s, on the fake clock.
		const stale = page.locator('[data-state="stale"]');
		await expect
			.poll(async () => {
				await page.clock.runFor('00:02');
				return stale.count();
			})
			.toBe(1);
		await expect(page.getByText('This is the newest version')).toHaveCount(0);
		await expect(input).toHaveValue('typed here');
		await page.unroute(away);
		await reload.click();
		await expect(input).toHaveValue('changed elsewhere');
		expect((await request.delete(path, { headers: csrf })).ok()).toBe(true);
	});
}

test('META-013: an open interface page shows a new classification, to operators too', async ({
	page,
	request
}) => {
	const csrf = await adminCsrf(request);
	await page.clock.install();
	await signIn(page, OPERATOR);
	const path = await openInterface(page, 'access2/Gi1/0/1');
	const card = page.getByTestId('classification');
	await expect(card).toContainText('Not yet classified');
	const { version } = await (await request.get(`/api/v1/${path}`)).json();
	await change(request, csrf, path, { version, tags: ['e2e-fresh'] });
	await page.clock.fastForward('00:31');
	await expect(card).toContainText('e2e-fresh');
});

test('DB-003, UI-011: the annotation form keeps typed text while its card refreshes', async ({
	page,
	request
}) => {
	const csrf = await adminCsrf(request);
	await page.clock.install();
	await signIn(page);
	const path = await openInterface(page, 'access2/Gi1/0/2');
	await openForm(page);
	const comment = page.getByLabel('Comment', { exact: true });
	await comment.fill('typed here');
	const { version } = await (await request.get(`/api/v1/${path}`)).json();
	await change(request, csrf, path, { version, comment: 'changed elsewhere', tags: ['e2e-card'] });
	await comeBack(page);
	await expect(page.getByTestId('classification')).toContainText('e2e-card');
	await expect(comment).toHaveValue('typed here');
	await page.getByRole('button', { name: 'Save annotation' }).click();
	await expect(page.getByRole('alert')).toContainText('Someone changed this interface');
	await page.getByRole('button', { name: 'Reload the annotation' }).click();
	await expect(comment).toHaveValue('changed elsewhere');
	const notice = page.getByTestId('annotation-saved');
	await expect(notice).toContainText('This is the newest version');
	await expect(notice).toBeFocused();
	await comment.fill('');
	await page.getByRole('button', { name: 'Save annotation' }).click();
	await expect(notice).toContainText('comment');
	await expect(notice).toBeFocused();
});

test('META-009, E.41 #8: what still holds a site or a region is counted again', async ({
	page,
	request
}) => {
	const csrf = await adminCsrf(request);
	const region = await make(request, csrf, 'regions');
	const site = await make(request, csrf, 'sites', { region: region.id });
	const device = await make(request, csrf, 'devices', { address: '192.0.2.232', site: site.id });
	await page.clock.install();
	await signIn(page);
	for (const [kind, record, at, free] of [
		['site', site, 'sites', { path: 'devices/move', data: { devices: [device.id], site: null } }],
		['region', region, 'sites/regions', { path: `sites/${site.id}`, data: null }]
	] as const) {
		await page.goto(`/${at}/${record.id}/edit`);
		await settled(page);
		await page.getByLabel('Description').fill('typed here');
		await expect(page.getByTestId(`${kind}-holds`)).toBeVisible();
		const url = `/api/v1/${free.path}`;
		const done = free.data
			? await request.post(url, { data: free.data, headers: csrf })
			: await request.delete(url, { headers: csrf });
		expect(done.ok()).toBe(true);
		await comeBack(page);
		await expect(page.getByRole('button', { name: `Retire ${kind}` })).toBeVisible();
		await expect(page.getByTestId(`${kind}-holds`)).toHaveCount(0);
		await expect(page.getByLabel('Description')).toHaveValue('typed here');
	}
	expect((await request.delete(`/api/v1/regions/${region.id}`, { headers: csrf })).ok()).toBe(true);
});

test('UI-011: "Keep it" gives the keyboard back to "Retire region"', async ({ page }) => {
	await signIn(page);
	await page.goto(`/sites/regions/${fixtures().regions['North']}/edit`);
	await settled(page);
	const retire = page.getByRole('button', { name: 'Retire region' });
	await retire.press('Enter');
	await expect(retire).toHaveCount(0);
	await page.getByRole('button', { name: 'Keep it' }).press('Enter');
	await expect(retire).toBeFocused();
});

test('META-009, E.41 #8: a refused restore is a sentence of its own', async ({ page, request }) => {
	const csrf = await adminCsrf(request);
	const outer = await make(request, csrf, 'regions');
	const inner = await make(request, csrf, 'regions', { parent: outer.id });
	for (const r of [inner, outer]) {
		expect((await request.delete(`/api/v1/regions/${r.id}`, { headers: csrf })).ok()).toBe(true);
	}
	await signIn(page);
	await page.goto(`/sites/regions/${inner.id}/edit`);
	await settled(page);
	await page.getByRole('button', { name: 'Restore region' }).click();
	await expect(page.getByRole('alert')).toHaveText(/^\s*Not saved\.\s+[A-Z].*\.\s*$/);
});
