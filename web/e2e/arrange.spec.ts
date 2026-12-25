/**
 * Our order by hand: the devices of a site and the interfaces of a device (UI-005, UI-011, LIFE-007,
 * LIFE-T03, DB-003, WEB-T08; Appendix E.60 #20 to #23, E.62 #15 to #18).
 *
 * A row moves by its handle, by Up and Down, to a typed place, or by the keys. Each move is one request, all
 * or nothing, with Undo, and nobody undoes another person's order without a word.
 *
 * @packageDocumentation
 */
import type { Locator, Page } from '@playwright/test';
import { adminCsrf } from './kiosk-support.ts';
import { OPERATOR, expect, fixtures, settled, signIn, test } from './support.ts';

const names = (page: Page) =>
	page
		.getByTestId('arrange')
		.locator('tbody tr[data-name]')
		.evaluateAll((all) => all.map((e) => (e as HTMLElement).dataset['name'] ?? ''));
const rowOf = (page: Page, name: string) =>
	page.getByTestId('arrange').locator(`tr[data-name="${name}"]`);
const press = (row: Locator, what: string) =>
	row.getByRole('button', { name: new RegExp(`^${what}`) }).click();
const status = (page: Page) => page.getByTestId('arrange-status');

/**
 * Open the order of Austin's six devices.
 *
 * @param page - The page, signed in.
 */
async function openAustin(page: Page): Promise<void> {
	await page.goto(`/sites/${fixtures().sites['Austin']}?sort=ours`);
	await settled(page);
	await page.getByRole('button', { name: 'Arrange', exact: true }).click();
	await expect(page.getByTestId('arrange')).toBeVisible();
}

test('E.62 #15, #16: an operator arranges a site by buttons, by place and by a star', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	await openAustin(page);
	const start = ['access2', 'access10', 'branch3', 'branch7', 'branch9', 'edge-a'];
	expect(await names(page)).toEqual(start);
	const sent = page.waitForRequest((r) => r.url().endsWith('/devices/order'));
	await press(rowOf(page, 'access10'), 'Up');
	await expect(status(page)).toContainText('access10 is at place 1 of 6 now. Saved.');
	const body = (await sent).postDataJSON() as { devices: object; seen: object };
	expect(Object.values(body.devices)).toEqual([10]); // one number, and what the page showed of all six
	expect(Object.values(body.seen)).toEqual(Array(6).fill(null));
	expect(await names(page)).toEqual(['access10', 'access2', ...start.slice(2)]);
	await expect(rowOf(page, 'access10').locator('.num')).toHaveText('10');
	// The keyboard stays on the row; its Up is off at the first place, so the handle has it.
	await expect(rowOf(page, 'access10').getByRole('button', { name: /^Handle/ })).toBeFocused();

	await press(rowOf(page, 'edge-a'), 'Move to place');
	const place = page.getByLabel('Place of edge-a, 1 to 6');
	await expect(place).toBeFocused();
	await place.fill('2');
	await place.press('Enter');
	await expect(status(page)).toContainText('edge-a is at place 2 of 6 now. Saved.');
	expect((await names(page)).slice(0, 3)).toEqual(['access10', 'edge-a', 'access2']);
	await status(page).getByRole('button', { name: 'Undo' }).click();
	await expect(status(page)).toContainText('The move is undone.');
	expect(await names(page)).toEqual(['access10', 'access2', ...start.slice(2)]);

	await rowOf(page, 'branch9').getByRole('button', { name: 'Key device: branch9' }).click();
	await expect(page.getByTestId('arrange').locator('.band')).toHaveText([
		'Key devices',
		'Other devices'
	]);
	expect((await names(page))[0]).toBe('branch9');
	// A device moves among those of its own mark: a single one can't move.
	await expect(rowOf(page, 'branch9').getByRole('button', { name: /^Down/ })).toBeDisabled();
	await page.getByRole('button', { name: 'Done' }).click();
	await expect(
		page.getByRole('list', { name: 'Devices' }).locator('.device').first()
	).toContainText('branch9');
	// Everybody sees it, also in the device list's own order.
	const ours = await page.request.get(
		`/api/v1/devices?sort=ours&site=${fixtures().sites['Austin']}`
	);
	const rows = ((await ours.json()) as { rows: { name: string }[] }).rows.map((r) => r.name);
	expect(rows).toEqual(['branch9', 'access10', 'access2', 'branch3', 'branch7', 'edge-a']);
});

test('E.62 #15, UI-011, WEB-T08: the keys lift a row, move it and put it down', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	await openAustin(page);
	const before = (await names(page)).slice(1); // the key device of the first test stands apart
	const [first = '', second = ''] = before;
	const said = page.getByTestId('announcer');
	const handle = (name: string) => rowOf(page, name).getByRole('button', { name: /^Handle/ });
	await handle(first).focus();
	await page.keyboard.press('Space');
	await expect(said).toContainText(`${first} is lifted.`);
	await expect(handle(first)).toHaveAttribute('aria-pressed', 'true');
	await page.keyboard.press('ArrowDown');
	await expect(said).toContainText(`${first}, place 2 of 5`);
	await page.keyboard.press('ArrowDown');
	await expect(handle(first)).toBeFocused();
	await page.keyboard.press('Escape');
	await expect(said).toContainText(`${first} is back at place 1.`);
	expect((await names(page)).slice(1)).toEqual(before);
	await page.keyboard.press('Space');
	await page.keyboard.press('ArrowDown');
	await page.keyboard.press('Enter');
	await expect(status(page)).toContainText(`${first} is at place 2 of 5 now. Saved.`);
	expect((await names(page)).slice(1, 3)).toEqual([second, first]);
	await expect(handle(first)).toBeFocused();
	await status(page).getByRole('button', { name: 'Undo' }).click();
	await expect(status(page)).toContainText('undone');
	expect((await names(page)).slice(1)).toEqual(before);
});

test('E.62 #15: a row is dragged by its handle, and Escape puts it back', async ({ page }) => {
	await signIn(page, OPERATOR);
	await openAustin(page);
	const before = (await names(page)).slice(1);
	const drag = async (from: string, to: string) => {
		await rowOf(page, from)
			.getByRole('button', { name: /^Handle/ })
			.hover();
		await page.mouse.down();
		const box = await rowOf(page, to).boundingBox();
		await page.mouse.move((box?.x ?? 0) + 40, (box?.y ?? 0) + (box?.height ?? 0) / 2, { steps: 8 });
	};
	const [a = '', , c = ''] = before;
	await drag(a, c);
	expect((await names(page)).slice(1, 4)).toEqual([before[1], c, a]);
	await page.keyboard.press('Escape');
	await page.mouse.up();
	expect((await names(page)).slice(1)).toEqual(before);
	await expect(status(page)).not.toContainText('Saved');
	await drag(a, c);
	await page.mouse.up();
	await expect(status(page)).toContainText(`${a} is at place 3 of 5 now. Saved.`);
	await status(page).getByRole('button', { name: 'Undo' }).click();
	await expect(status(page)).toContainText('undone');
});

test("E.62 #17, DB-003: somebody else's order is named and shown, and nothing is lost", async ({
	page,
	request
}) => {
	const fx = fixtures();
	await signIn(page, OPERATOR);
	await openAustin(page);
	const before = await names(page);
	const csrf = await adminCsrf(request);
	const order = `/api/v1/sites/${fx.sites['Austin']}/devices/order`;
	const edge = fx.devices['edge-a'] ?? '';
	const theirs = { devices: { [edge]: 1 }, seen: { [edge]: null } };
	expect((await request.post(order, { data: theirs, headers: csrf })).status()).toBe(200);
	await press(rowOf(page, 'branch7'), 'Up');
	const refused = page.getByTestId('arrange-refused');
	await expect(refused).toContainText('Not saved.');
	await expect(refused).toContainText('Somebody else changed the order of edge-a since you began.');
	// Their order is on the screen, and the move that was refused is not.
	expect((await names(page))[1]).toBe('edge-a');
	expect((await names(page)).indexOf('branch7')).toBe(before.indexOf('branch7') + 1);
	await press(rowOf(page, 'branch7'), 'Up');
	await expect(refused).toHaveCount(0);
	await expect(status(page)).toContainText('Saved.');
});

test('E.62 #18: in another order the control is off, says why, and offers ours', async ({
	page,
	campus
}) => {
	await signIn(page, OPERATOR);
	await page.goto(`/sites/${fixtures().sites['Austin']}?sort=name`);
	await settled(page);
	const arrange = page.getByRole('button', { name: 'Arrange', exact: true });
	await expect(arrange).toHaveAttribute('aria-disabled', 'true');
	await expect(arrange).toHaveAccessibleDescription(/Arrange works in our order/);
	await arrange.press('Enter');
	await expect(page.getByTestId('announcer')).toHaveText('Arrange works in our order.');
	await expect(page.getByTestId('arrange')).toHaveCount(0);
	await page.getByRole('button', { name: 'our order', exact: true }).click();
	await arrange.click();
	await expect(page.getByTestId('arrange')).toBeVisible();
	// A large site shows 40 rows at first; a row further down is found and moved to a place.
	await signIn(page, OPERATOR, campus.url);
	await page.goto(`${campus.url}/sites/${campus.fixtures.sites['Houston Campus']}?sort=ours`);
	await settled(page);
	await arrange.click();
	expect(await names(page)).toHaveLength(40);
	await page.getByLabel('Find a row').fill('wlc-06');
	expect(await names(page)).toEqual(['hou-wlc-06']);
	await press(rowOf(page, 'hou-wlc-06'), 'Move to place');
	await page.getByLabel(/^Place of hou-wlc-06/).fill('1');
	await page.keyboard.press('Enter');
	await expect(status(page)).toContainText('hou-wlc-06 is at place 1 of 47 now. Saved.');
	await page.getByLabel('Find a row').fill('');
	expect((await names(page))[0]).toBe('hou-wlc-06');
});

test('E.62 #15, LIFE-007: the interfaces of a device move inside their own group', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	const device = `/devices/${fixtures().devices['core1']}`;
	await page.goto(device);
	await settled(page);
	const primary = page.locator('table:has(caption:text("Primary interfaces"))');
	const shown = primary.locator('tbody tr td:first-child a');
	await expect(shown).toHaveText(['Gi0/0/3', 'Te1/0/1', 'Te1/0/2', 'Gi0/0/4']);
	await page.getByRole('button', { name: 'Arrange', exact: true }).click();
	await expect(page.getByTestId('arrange').locator('.band')).toHaveText([
		'High priority',
		'Primary, sticky',
		'Primary',
		'Other, WAN circuits',
		'Other'
	]);
	await press(rowOf(page, 'Te1/0/1'), 'Down');
	await expect(status(page)).toContainText('Te1/0/1 is at place 2 of 2 now. Saved.');
	await press(rowOf(page, 'Gi1/0/20'), 'Move to place');
	await page.getByLabel('Place of Gi1/0/20, 1 to 24').fill('1');
	await page.keyboard.press('Enter');
	await expect(status(page)).toContainText('Gi1/0/20 is at place 1 of 24 now. Saved.');
	await page.getByRole('button', { name: 'Done' }).click();
	await expect(shown).toHaveText(['Gi0/0/3', 'Te1/0/2', 'Te1/0/1', 'Gi0/0/4']);
	await page.getByRole('button', { name: 'Show other interfaces' }).click();
	const other = page.locator('table:has(caption:text("Other interfaces"))');
	await expect(other.locator('tbody tr td:first-child a').nth(2)).toHaveText('Gi1/0/20');
	// The number that is stored is what the command line and the API have too (E.49 #12).
	const id = fixtures().interfaces['core1/Gi1/0/20'];
	const rows = await page.request.get(`/api${'/v1'}${device}/interfaces?limit=500`);
	const found = ((await rows.json()) as { rows: { ref: object; display_rank: number }[] }).rows;
	const ranked = found.find((r) => (r.ref as { interface_id: string }).interface_id === id);
	expect(ranked?.display_rank).toBe(10);
});

test('E.62 #17, META-008: a refusal of the file is shown with its reason, and the row goes back', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	await page.goto(`/devices/${fixtures().devices['edge-b']}`);
	await settled(page);
	await page.getByRole('button', { name: 'Arrange', exact: true }).click();
	await expect(rowOf(page, 'Gi0/0/1')).toBeVisible();
	expect(await names(page)).toEqual(['Gi0/0/0', 'Gi0/0/1']);
	await press(rowOf(page, 'Gi0/0/1'), 'Up'); // inventory.toml governs it
	await expect(page.getByTestId('arrange-refused')).toContainText('inventory.toml');
	expect(await names(page)).toEqual(['Gi0/0/0', 'Gi0/0/1']);
});
