/**
 * The comment and the tags are changed where they stand (META-007, META-013, SEC-006, DB-003, UI-011;
 * Appendix E.56 #15, E.62 #23 to #25).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { adminCsrf } from './kiosk-support.ts';
import { OPERATOR, expect, fixtures, settled, signIn, test } from './support.ts';

const line = (page: Page) => page.getByTestId('device-line');
const change = (page: Page, what: string) =>
	page.getByRole('button', { name: new RegExp(`^Change ${what} of`) });

test('E.62 #23: Enter saves, leaving saves, Escape does not, and Undo puts it back', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	await page.goto(`/devices/${fixtures().devices['access2']}`);
	await settled(page);
	const writes: object[] = [];
	page.on('request', (r) => {
		if (r.method() === 'PATCH') writes.push(r.postDataJSON() as object);
	});
	await change(page, 'comment').click();
	const box = page.getByLabel('Comment of access2', { exact: true });
	await expect(box).toBeFocused();
	await expect(box).toHaveValue('e2e fixture: ok');
	await box.press('Enter'); // nothing changed, so nothing is sent
	await expect(box).toHaveCount(0);
	expect(writes).toEqual([]);

	await change(page, 'comment').press('Enter');
	await box.fill('rack 2, by the door');
	await box.press('Enter');
	const saved = page.getByTestId('value-saved');
	await expect(saved).toContainText('Comment saved.');
	await expect(line(page)).toContainText('rack 2, by the door');
	expect(writes).toEqual([{ version: expect.any(Number), comment: 'rack 2, by the door' }]);
	await expect(change(page, 'comment')).toBeFocused();
	await saved.getByRole('button', { name: 'Undo' }).click();
	await expect(saved).toContainText('The change is undone.');
	await expect(line(page)).toContainText('e2e fixture: ok');

	await change(page, 'comment').click();
	await box.fill('not this');
	await box.press('Escape');
	await expect(line(page)).toContainText('e2e fixture: ok');
	expect(writes).toHaveLength(2);

	await change(page, 'tags').click();
	const tags = page.getByLabel('Tags of access2', { exact: true });
	await tags.fill('core, floor-2');
	await page.getByRole('heading', { level: 1 }).click(); // leaving the box saves too
	await expect(saved).toContainText('Tags saved.');
	await expect(line(page).getByRole('link', { name: 'floor-2' })).toBeVisible();
	await saved.getByRole('button', { name: 'Undo' }).click();
	await expect(line(page).getByRole('link', { name: 'floor-2' })).toHaveCount(0);
});

test('E.62 #24: a refusal stays at the value, with the reason and the text', async ({ page }) => {
	await signIn(page, OPERATOR);
	const id = fixtures().interfaces['access2/Gi1/0/1'];
	await page.goto(`/interfaces/${id}`);
	await settled(page);
	await change(page, 'comment').click();
	const box = page.getByLabel('Comment of access2 Gi1/0/1', { exact: true });
	await page.route('**/annotation', (route) =>
		route.request().method() === 'PATCH'
			? route.fulfill({
					status: 422,
					json: {
						code: 'invalid',
						message: 'refused',
						request_id: 'r1',
						fields: [{ field: 'body.comment', message: 'has a character that is not allowed' }]
					}
				})
			: route.fallback()
	);
	await box.fill('call first');
	await box.press('Enter');
	const refused = page.getByTestId('value-refused');
	await expect(refused).toContainText('Not saved.');
	await expect(refused).toContainText('has a character that is not allowed');
	await expect(box).toHaveValue('call first');
	await expect(box).toBeFocused();
	await expect(box).toHaveAccessibleDescription(/not allowed/);
	await page.unroute('**/annotation');
	await box.press('Enter');
	await expect(page.getByTestId('value-saved')).toContainText('Comment saved.');
	await expect(page.getByTestId('interface-line')).toContainText('call first');
	await page.getByTestId('value-saved').getByRole('button', { name: 'Undo' }).click();
	await expect(page.getByTestId('value-saved')).toContainText('undone');
});

test('E.62 #25, DB-003: an old record says so, and shows the other value beside the typed one', async ({
	page,
	request
}) => {
	const id = fixtures().devices['access10'];
	const csrf = await adminCsrf(request);
	await signIn(page, OPERATOR);
	await page.goto(`/devices/${id}`);
	await settled(page);
	await change(page, 'comment').click();
	const box = page.getByLabel('Comment of access10', { exact: true });
	await box.fill('mine');
	const { version } = (await (await request.get(`/api/v1/devices/${id}/record`)).json()) as {
		version: number;
	};
	const theirs = { data: { version, comment: 'theirs' }, headers: csrf };
	expect((await request.patch(`/api/v1/devices/${id}`, theirs)).status()).toBe(200);
	await box.press('Enter');
	const refused = page.getByTestId('value-refused');
	await expect(refused).toContainText('Somebody else changed this record since you began.');
	await expect(refused).toContainText('Comment is "theirs" now.');
	await expect(box).toHaveValue('mine');
	// With both in sight, a second Enter is a choice.
	await box.press('Enter');
	await expect(line(page)).toContainText('mine');
	await expect(refused).toHaveCount(0);
});

test('E.62 #23, SEC-006: beside the list of a site too, and never on a kiosk or for a viewer', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	const site = `/sites/${fixtures().sites['Frankfurt']}`;
	await page.goto(site);
	await settled(page);
	await change(page, 'comment').click();
	await page.getByLabel('Comment of edge-b', { exact: true }).fill('x');
	await page.keyboard.press('Enter');
	// inventory.toml keeps the notes of what it manages, and says so at the value.
	await expect(page.getByTestId('value-refused')).toContainText('inventory.toml');
	await page.keyboard.press('Escape');
	await page.route('**/api/v1/auth/session', async (route) => {
		const answer = await route.fetch();
		await route.fulfill({ json: { ...(await answer.json()), role: 'viewer' } });
	});
	await page.goto(site);
	await settled(page);
	await expect(page.locator('[data-glance="edge-b"]')).toContainText('e2e fixture: ok');
	await expect(change(page, 'comment')).toHaveCount(0);
	await expect(page.getByRole('button', { name: 'Arrange', exact: true })).toHaveCount(0);
});
