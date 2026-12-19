/**
 * The keyboard keeps its place on the device pages (UI-011, WEB-T08, WEB-T09). After an add, a
 * save, a refusal or a retirement, of one device or of many, the focus goes to what the step
 * brought: the message that says what happened, or the next control. It never falls to the page
 * body, where a screen-reader user would have to look for it.
 *
 * @packageDocumentation
 */
import { change, make } from './edit-support.ts';
import { adminCsrf, unique } from './kiosk-support.ts';
import { expect, settled, signIn, test } from './support.ts';

test('UI-011, WEB-T08: each step on a device leaves the keyboard on what it brought', async ({
	page,
	request
}) => {
	const name = unique('e2e-focus');
	await signIn(page);
	await page.goto('/devices/new');
	await settled(page);
	const notice = page.getByTestId('device-saved');
	const press = (button: string) =>
		page.getByRole('button', { name: button, exact: true }).press('Enter');
	await page.getByLabel('Name', { exact: true }).fill(name);
	await page.getByLabel('Poll address').fill('192.0.2.232');
	await press('Add device');
	await expect(notice).toBeFocused();
	const href = await notice
		.getByRole('link', { name: 'Open the device page' })
		.getAttribute('href');
	await press('Add another device');
	await expect(page.getByLabel('Name', { exact: true })).toBeFocused();
	await page.goto(`${href}/edit`);
	await settled(page);
	for (const comment of ['first', 'second']) {
		await page.getByLabel('Comment', { exact: true }).fill(comment);
		await press('Save changes');
		await expect(notice).toContainText('comment changed');
		await expect(notice).toBeFocused();
	}
	await press('Retire device');
	await expect(page.getByRole('button', { name: `Yes, retire ${name}` })).toBeFocused();
	await press('Keep it');
	await expect(page.getByRole('button', { name: 'Retire device' })).toBeFocused();
	// Someone else saves, so the retirement is refused.
	const csrf = await adminCsrf(request);
	const id = href?.split('/').pop() ?? '';
	const stored = (await (await request.get(`/api/v1/devices/${id}/record`)).json()) as {
		version: number;
	};
	await change(request, csrf, `devices/${id}`, { version: stored.version, comment: 'elsewhere' });
	await press('Retire device');
	await press(`Yes, retire ${name}`);
	await expect(page.getByRole('alert')).toContainText('Someone changed this device');
	await expect(page.getByRole('alert')).toBeFocused();
	await press('Reload the device');
	await press('Retire device');
	await press(`Yes, retire ${name}`);
	await expect(page).toHaveURL(new RegExp(`/devices/${id}$`));
	await expect(page.locator('#main')).toBeFocused();
});

test('UI-011, WEB-T08: each step on many devices leaves the keyboard on what it brought', async ({
	page,
	request
}) => {
	const device = await make(request, await adminCsrf(request), 'devices', {
		address: '192.0.2.233'
	});
	await signIn(page);
	const press = (button: string) =>
		page.getByRole('button', { name: button, exact: true }).press('Enter');
	const status = page.getByTestId('bulk-devices-status');
	// inventory.toml manages edge-b, so its retirement is refused.
	for (const [name, outcome] of [
		['edge-b', page.getByRole('alert')],
		[device.name, status]
	] as const) {
		await page.goto(`/devices?search=${name}`);
		await settled(page);
		await page.getByLabel(`Select ${name}`).check();
		await press('Retire 1');
		await expect(page.getByRole('button', { name: 'Yes, retire 1 device(s)' })).toBeFocused();
		await press('Keep them');
		await expect(page.getByRole('button', { name: 'Retire 1', exact: true })).toBeFocused();
		await press('Retire 1');
		await press('Yes, retire 1 device(s)');
		await expect(outcome).toBeFocused();
		if (outcome === status) {
			// A change that worked clears the selection itself. With nothing left to change,
			// the list then hides the whole panel once it reloads, so read the result and stop.
			await expect(status).toContainText('Retired 1 device(s)');
		} else {
			await press('Clear selection');
		}
	}
});
