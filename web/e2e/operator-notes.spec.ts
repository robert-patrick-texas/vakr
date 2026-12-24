/**
 * An operator writes the comment and the tags of a device and of an interface, and finds no other
 * field (SEC-006, SEC-018; Appendix E.56 #15 to #17, E.58 #17).
 *
 * @packageDocumentation
 */
import { adminCsrf } from './kiosk-support.ts';
import { OPERATOR, expect, fixtures, openForm, settled, signIn, test } from './support.ts';

test('E.56 #15, E.58 #17: an operator writes the comment and the tags, and nothing else', async ({
	page,
	request
}) => {
	const fx = fixtures();
	const csrf = await adminCsrf(request);
	await signIn(page, OPERATOR);
	const fields = (prefix: string) =>
		page
			.locator('form.inventory-form :is(input, select, textarea)')
			.evaluateAll((all, cut) => all.map((e) => e.id.replace(cut, '')), prefix);
	const id = fx.interfaces['access2/Gi1/0/2'];
	await page.goto(`/interfaces/${id}`);
	await settled(page);
	await openForm(page);
	expect(await fields('ann-')).toEqual(['tags', 'comment']);
	await page.getByLabel('Comment', { exact: true }).fill('call the carrier first');
	await page.getByRole('button', { name: 'Save annotation' }).click();
	await expect(page.getByTestId('annotation-saved')).toContainText('comment');
	await expect(page.getByTestId('interface-line')).toContainText('call the carrier first');

	await page.goto(`/devices/${fx.devices['access2']}`);
	await settled(page);
	await page.getByRole('link', { name: 'Edit device' }).click();
	await expect(page.getByRole('heading', { level: 1 })).toHaveText('Edit access2');
	expect(await fields('dev-')).toEqual(['tags', 'comment']);
	await expect(page.getByRole('button', { name: 'Retire device' })).toHaveCount(0);
	const before = await page.getByLabel('Comment', { exact: true }).inputValue();
	await page.getByLabel('Comment', { exact: true }).fill('rack 2, by the door');
	await page.getByRole('button', { name: 'Save changes' }).click();
	await expect(page.getByTestId('device-saved')).toContainText('comment changed');
	await page.getByRole('link', { name: '← Back to the device' }).click();
	await expect(page.getByTestId('device-line')).toContainText('comment: rack 2, by the door');
	// Put the seed back for the specs that follow.
	for (const [path, read, comment] of [
		[`devices/${fx.devices['access2']}`, `devices/${fx.devices['access2']}/record`, before],
		[`interfaces/${id}/annotation`, `interfaces/${id}/annotation`, '']
	] as const) {
		const { version } = await (await request.get(`/api/v1/${read}`)).json();
		const back = { data: { version, comment }, headers: csrf };
		expect((await request.patch(`/api/v1/${path}`, back)).status()).toBe(200);
	}
});
