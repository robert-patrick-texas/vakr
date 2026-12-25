/**
 * A row that is dragged lands where it is let go, and rests on the order that the screen showed (UI-005,
 * UI-011, LIFE-007, DB-003; Appendix E.62 #15 to #17). Clearing our order brings the standard one back.
 *
 * @packageDocumentation
 */
import type { APIRequestContext, Page } from '@playwright/test';
import { change } from './edit-support.ts';
import { adminCsrf } from './kiosk-support.ts';
import { OPERATOR, expect, fixtures, settled, signIn, test } from './support.ts';

const names = (page: Page) =>
	page
		.getByTestId('arrange')
		.locator('tbody tr[data-name]')
		.evaluateAll((all) => all.map((e) => (e as HTMLElement).dataset['name'] ?? ''));
const rowOf = (page: Page, name: string) =>
	page.getByTestId('arrange').locator(`tr[data-name="${name}"]`);
const handle = (page: Page, name: string) =>
	rowOf(page, name).getByRole('button', { name: /^Handle/ });
const status = (page: Page) => page.getByTestId('arrange-status');
const undo = async (page: Page) => {
	await status(page).getByRole('button', { name: 'Undo' }).click();
	await expect(status(page)).toContainText('undone');
};
const START = ['access2', 'access10', 'branch3', 'branch7', 'branch9', 'edge-a'];

/**
 * Open the order of a site.
 *
 * @param page - The page, signed in.
 * @param at - The site's address.
 */
async function open(page: Page, at = `/sites/${fixtures().sites['Austin']}`): Promise<void> {
	await page.goto(`${at}?sort=ours`);
	await settled(page);
	await page.getByRole('button', { name: 'Arrange', exact: true }).click();
	await expect(page.getByTestId('arrange')).toBeVisible();
}

/**
 * The middle of an element.
 *
 * @param box - Its box.
 * @returns The point.
 */
function middle(box: { x: number; y: number; width: number; height: number } | null) {
	if (!box) throw new Error('the row is not on the screen');
	return { x: box.x + box.width / 2, y: box.y + box.height / 2 };
}

/**
 * Give two devices numbers, as somebody else would.
 *
 * @param request - Signed in as the admin.
 * @param numbers - The numbers by name; null clears one.
 * @param seen - The numbers of before.
 */
async function theirs(
	request: APIRequestContext,
	numbers: Record<string, number | null>,
	seen: Record<string, number | null>
): Promise<void> {
	const { sites, devices } = fixtures();
	const byId = (some: object) =>
		Object.fromEntries(Object.entries(some).map(([name, value]) => [devices[name], value]));
	const answer = await request.post(`/api/v1/sites/${sites['Austin']}/devices/order`, {
		data: {
			devices: byId(numbers),
			seen: byId(seen)
		},
		headers: await adminCsrf(request)
	});
	expect(answer.status(), await answer.text()).toBe(200);
}

for (const steps of [1, 2, 20])
	test(`E.62 #15, S-3: past an end is that end, in ${steps} moves of the hand`, async ({
		page
	}) => {
		await signIn(page, OPERATOR);
		await open(page);
		expect(await names(page)).toEqual(START);
		const last = middle(await rowOf(page, 'edge-a').boundingBox());
		const from = middle(await handle(page, 'access2').boundingBox());
		await page.mouse.move(from.x, from.y);
		await page.mouse.down();
		await page.mouse.move(from.x + 300, last.y + 90, { steps });
		await page.mouse.up();
		await expect(status(page)).toContainText('access2 is at place 6 of 6 now. Saved.');
		const back = middle(await handle(page, 'access2').boundingBox());
		await page.mouse.move(back.x, back.y);
		await page.mouse.down();
		await page.mouse.move(back.x + 300, from.y - 90, { steps });
		await page.mouse.up();
		await expect(status(page)).toContainText('access2 is at place 1 of 6 now. Saved.');
		expect(await names(page)).toEqual(START);
		await undo(page);
		await status(page).getByRole('button', { name: 'Clear our order' }).click();
		await expect(status(page)).toContainText('The standard order is back.');
	});

test('E.62 #15, S-3: a press on the handle without a move changes nothing', async ({ page }) => {
	await signIn(page, OPERATOR);
	await open(page);
	const sent: string[] = [];
	page.on('request', (r) => r.method() === 'POST' && sent.push(r.url()));
	await handle(page, 'branch3').click();
	await page.getByLabel('Find a row').fill('branch'); // three rows of six are on the screen
	await handle(page, 'branch7').click();
	await page.getByLabel('Find a row').fill('');
	expect(await names(page)).toEqual(START);
	expect(sent).toEqual([]);
});

for (const by of ['mouse', 'keys'])
	test(`E.62 #17, S-4: a move rests on the rows from the moment of lifting, by ${by}`, async ({
		page,
		request
	}) => {
		await signIn(page, OPERATOR);
		await page.clock.install();
		await open(page);
		const at = middle(await handle(page, 'edge-a').boundingBox());
		const to = middle(await rowOf(page, 'branch3').boundingBox());
		if (by === 'mouse') {
			await page.mouse.move(at.x, at.y);
			await page.mouse.down();
			await page.mouse.move(at.x, to.y - 4, { steps: 4 });
		} else {
			await handle(page, 'edge-a').focus();
			for (const key of ['Space', 'ArrowUp', 'ArrowUp', 'ArrowUp']) await page.keyboard.press(key);
		}
		const shown = ['access2', 'access10', 'edge-a', 'branch3', 'branch7', 'branch9'];
		expect(await names(page)).toEqual(shown);
		// Somebody else puts two devices first, and the page reads the order again.
		await theirs(request, { branch9: 10, branch7: 20 }, { branch9: null, branch7: null });
		const again = page.waitForResponse((r) => /\/api\/v1\/devices\?/.test(r.url()));
		await page.clock.fastForward('00:31');
		await again;
		await page.clock.runFor(200);
		expect(await names(page)).toEqual(shown); // nothing moved under the hand
		if (by === 'mouse') await page.mouse.up();
		else await page.keyboard.press('Space');
		await expect(page.getByTestId('arrange-refused')).toContainText(
			'Somebody else changed the order of branch7 and branch9 since you began.'
		);
		const stored = ['branch9', 'branch7', 'access2', 'access10', 'branch3', 'edge-a'];
		expect(await names(page)).toEqual(stored);
		await theirs(request, { branch9: null, branch7: null }, { branch9: 10, branch7: 20 });
	});

test('E.62 #17, S-9: a device that moved to another site is named', async ({ page, request }) => {
	await signIn(page, OPERATOR);
	await open(page);
	const path = `devices/${fixtures().devices['branch7']}`;
	const csrf = await adminCsrf(request);
	const read = async () =>
		((await (await request.get(`/api/v1/${path}/record`)).json()) as { version: number }).version;
	await change(request, csrf, path, { version: await read(), site: fixtures().sites['Depot'] });
	await rowOf(page, 'branch3').getByRole('button', { name: /^Up/ }).click();
	const refused = page.getByTestId('arrange-refused');
	await expect(refused).toContainText('branch7 left this site since you began.');
	expect(await names(page)).toEqual(START.filter((name) => name !== 'branch7'));
	await change(request, csrf, path, { version: await read(), site: fixtures().sites['Austin'] });
});

test('E.62 #16: Clear our order brings the standard order back, and Undo ours', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	await open(page);
	const clear = status(page).getByRole('button', { name: 'Clear our order' });
	await expect(clear).toHaveAttribute('aria-disabled', 'true');
	await clear.press('Enter');
	await expect(page.getByTestId('announcer')).toContainText('No row has a number');
	await rowOf(page, 'branch9')
		.getByRole('button', { name: /^Move to place/ })
		.click();
	await page.getByLabel('Place of branch9, 1 to 6').fill('2');
	await page.keyboard.press('Enter');
	await expect(status(page)).toContainText('Saved.');
	const ours = await names(page);
	expect(ours).not.toEqual(START);
	const sent = page.waitForRequest((r) => r.url().endsWith('/devices/order'));
	await clear.click();
	await expect(status(page)).toContainText('Our order is cleared. The standard order is back.');
	expect(await names(page)).toEqual(START);
	const { devices } = (await sent).postDataJSON() as { devices: Record<string, null> };
	expect(new Set(Object.values(devices))).toEqual(new Set([null])); // one request for every number
	await expect(clear).toBeFocused();
	await undo(page);
	expect(await names(page)).toEqual(ours);
	await clear.click();
	await expect(status(page)).toContainText('The standard order is back.');
	// The interfaces of a device too: a number there is cleared in each group.
	await page.goto(`/devices/${fixtures().devices['core1']}`);
	await settled(page);
	await page.getByRole('button', { name: 'Arrange', exact: true }).click();
	await expect(rowOf(page, 'Te1/0/2')).toBeVisible();
	const ports = await names(page);
	await rowOf(page, 'Te1/0/2').getByRole('button', { name: /^Up/ }).click();
	await expect(status(page)).toContainText('Saved.');
	await clear.click();
	await expect(status(page)).toContainText('The standard order is back.');
	expect(await names(page)).toEqual(ports);
});

for (const by of ['mouse', 'finger'])
	test(`E.62 #15, S-9: a row held at the edge of the window scrolls the list, by ${by}`, async ({
		page,
		campus
	}) => {
		await page.setViewportSize({ width: 1351, height: 640 });
		await signIn(page, OPERATOR, campus.url);
		await open(page, `${campus.url}/sites/${campus.fixtures.sites['Houston Campus']}`);
		const [first = ''] = await names(page);
		await handle(page, first).scrollIntoViewIfNeeded();
		const at = middle(await handle(page, first).boundingBox());
		const cdp = await page.context().newCDPSession(page);
		const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', y?: number) =>
			cdp.send('Input.dispatchTouchEvent', {
				type,
				touchPoints: y === undefined ? [] : [{ x: at.x, y }]
			});
		if (by === 'mouse') {
			await page.mouse.move(at.x, at.y);
			await page.mouse.down();
			await page.mouse.move(at.x, 630, { steps: 5 });
		} else {
			await touch('touchStart', at.y);
			for (const y of [at.y + 10, 400, 630]) await touch('touchMove', y);
		}
		// It goes on to the last of the 47 rows, though the list has 40 at first.
		await expect(rowOf(page, 'hou-wlc-06')).toBeInViewport({ timeout: 20_000 });
		await expect.poll(async () => (await names(page)).indexOf(first)).toBe(46);
		if (by === 'mouse') await page.mouse.up();
		else await touch('touchEnd');
		await expect(status(page)).toContainText(`${first} is at place 47 of 47 now. Saved.`);
		await undo(page);
	});
