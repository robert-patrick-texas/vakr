/**
 * The overview's two views of the devices: those in trouble by name, and every site as squares (UI-008,
 * UI-009, UI-011, MPOS-008, WEB-T09; Appendix E.62 #1 to #7).
 *
 * The server `campus` has a site of 47 devices with ten in trouble, and two collectors with data. A
 * network of 86 sites and 2,600 devices is a changed answer: the board must fit the first window of a
 * laptop and draw in under 200 ms.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { asEnterprise } from './enterprise.ts';
import { sideways } from './laptop-support.ts';
import { expect, openPart, rewrite, settled, signIn, test } from './support.ts';

const SQUARES = '/?view=squares';

/**
 * Open the overview of the large installation.
 *
 * @param page - The page.
 * @param base - The server.
 * @param path - The address.
 */
async function open(page: Page, base: string, path = '/'): Promise<void> {
	await signIn(page, undefined, base);
	await page.goto(base + path);
	await settled(page);
}

test('E.62 #2, #3: many devices of one site with one fault are one line that opens', async ({
	page,
	campus
}) => {
	await open(page, campus.url);
	const table = page.getByTestId('trouble-names');
	const line = table.locator('tr[data-line="site"]');
	await expect(line).toHaveCount(1);
	await expect(line).toContainText('8 devices');
	await expect(line.getByRole('link', { name: 'Houston Campus' })).toHaveAttribute(
		'href',
		`/sites/${campus.fixtures.sites['Houston Campus']}`
	);
	await expect(line).toContainText('min'); // since when the first of them is down
	await expect(table.locator('[data-device="hou-acc-29"]')).toHaveCount(0);
	const more = line.getByRole('button', { name: /^Show the 8/ });
	await more.press('Enter');
	await expect(line.getByRole('button', { name: /^Hide the 8/ })).toHaveAttribute(
		'aria-expanded',
		'true'
	);
	await expect(table.locator('[data-device^="hou-acc-"]')).toHaveCount(9);
	// Down first, then what is slow or loses packets, each with what both collectors see.
	const slow = table.locator('[data-device="hou-rtr-02"]');
	await expect(slow).toContainText(/26\d \/ 26\d ms/);
	await expect(slow).toContainText('from east / west');
	const loss = table.locator('[data-device="hou-acc-05"]');
	await expect(loss).toContainText('40 / 40% loss');
	await expect(loss).toContainText('packet loss');
	// One bar for each collector, with its words for a screen reader.
	await expect(slow.getByRole('img')).toHaveCount(2);
	await expect(slow.getByRole('img', { name: /^Ping from west, 24 hours/ })).toBeVisible();
});

test('E.62 #1: the switch keeps the view in the address and in the browser', async ({
	page,
	campus
}) => {
	await open(page, campus.url, '/?window=1h');
	const view = page.getByRole('group', { name: 'View' });
	await expect(view.getByRole('button', { name: 'Names' })).toHaveAttribute('aria-pressed', 'true');
	await view.getByRole('button', { name: 'Squares' }).click();
	await expect(page).toHaveURL(/\?window=1h&view=squares$/);
	await expect(page.getByTestId('site-board')).toBeVisible();
	await page.goto(`${campus.url}/`);
	await expect(page.getByTestId('site-board')).toBeVisible(); // the browser's last choice
	await page.goto(`${campus.url}/?view=names`);
	await expect(page.getByTestId('trouble-names')).toBeVisible(); // an address wins
	await page.goto(`${campus.url}/`);
	await expect(page.getByTestId('site-board')).toBeVisible(); // and changes no choice
	// By name they are there too, in a part that opens.
	const part = await openPart(page, 'Needs attention, by name');
	await expect(part.getByTestId('trouble-names')).toBeVisible();
});

test('E.62 #4 to #6, WEB-T09: each square has a sign and a name, and a tile is one stop', async ({
	page,
	campus
}) => {
	await open(page, campus.url, SQUARES);
	const tile = page.getByRole('group', { name: 'Houston Campus, 10 of 47 in trouble' });
	const squares = tile.locator('[data-says]');
	await expect(squares).toHaveCount(47);
	expect(await squares.evaluateAll((all) => all.filter((s) => !s.textContent.trim()).length)).toBe(
		0
	);
	await expect(squares.first()).toHaveAccessibleName('hou-acc-29, Down');
	await expect(tile.getByRole('link', { name: 'hou-rtr-02, High latency' })).toBeVisible();
	await expect(tile.getByRole('link', { name: 'hou-core-01, OK' })).toBeVisible();
	const austin = page.getByRole('group', {
		name: 'Austin, 2 of 6 in trouble, 1 unknown'
	});
	await expect(austin.locator('[data-says]')).toHaveCount(6);
	// A site with no trouble is one square; one with nothing polled does not read OK.
	await expect(page.getByRole('link', { name: 'Dallas DC1, OK, 2 devices' })).toBeVisible();
	await expect(page.getByRole('link', { name: 'Depot, no device' })).toBeVisible();

	// The keyboard: the tile's name, then its squares by the arrow keys, then the next tile.
	await tile.getByRole('link', { name: 'Houston Campus', exact: true }).focus();
	await page.keyboard.press('ArrowRight');
	await expect(squares.first()).toBeFocused();
	await expect(page.getByTestId('board-says')).toHaveText('hou-acc-29, Down');
	await page.keyboard.press('End');
	await expect(squares.last()).toBeFocused();
	await page.keyboard.press('Tab');
	await expect(austin.getByRole('link', { name: 'Austin', exact: true })).toBeFocused();
	await page.keyboard.press('Shift+Tab');
	await expect(squares.last()).toBeFocused();
	await page.keyboard.press('Home');
	await page.keyboard.press('ArrowDown');
	await page.keyboard.press('Enter');
	await expect(page).toHaveURL(new RegExp(`/devices/${campus.fixtures.devices['hou-acc-29']}$`));
	await page.goBack();
	await tile.getByRole('link', { name: 'Houston Campus', exact: true }).click();
	await expect(page).toHaveURL(new RegExp(`/sites/${campus.fixtures.sites['Houston Campus']}$`));
});

test('E.62 #4: 86 sites and 2,600 devices fit the first window, drawn in under 200 ms', async ({
	page
}) => {
	await signIn(page);
	await asEnterprise(page);
	for (const width of [1351, 1265]) {
		await page.setViewportSize({ width, height: 640 });
		await page.goto(SQUARES);
		await settled(page);
		const board = page.getByTestId('site-board');
		await expect(board).toContainText('2,600 devices at 86 sites. 5 sites have trouble.');
		expect(await sideways(page)).toEqual([]);
		await expect(board.locator('[data-site]')).toHaveCount(5);
		await expect(board.locator('[data-site="Delta Plant"] [data-says]')).toHaveCount(41);
		// The seed's silent collector has its notice above: 35 px that a well installation does not have.
		const notice = await page.locator('[data-state="partial"]').first().boundingBox();
		const box = await board.boundingBox();
		const end = (box?.y ?? 0) + (box?.height ?? 0) - (notice?.height ?? 0);
		if (width === 1351) expect(Math.round(end)).toBeLessThanOrEqual(640);
	}
	// From the press to the board on the screen: the answer is in the page already.
	const view = page.getByRole('group', { name: 'View' });
	const times: number[] = [];
	for (let n = 0; n < 5; n++) {
		await view.getByRole('button', { name: 'Names' }).click();
		await expect(page.getByTestId('site-board')).toHaveCount(0);
		times.push(
			await view.getByRole('button', { name: 'Squares' }).evaluate(async (button) => {
				const start = performance.now();
				(button as HTMLElement).click();
				while (!document.querySelector('[data-testid="site-board"] .calm'))
					await new Promise((done) => setTimeout(done, 1));
				await new Promise((done) => requestAnimationFrame(() => setTimeout(done, 0)));
				return performance.now() - start;
			})
		);
	}
	expect(times.sort((a, b) => a - b)[2]).toBeLessThan(200);
});

test('E.62 #4, #5: a site of hundreds has a bar and a line for each kind in trouble', async ({
	page
}) => {
	await signIn(page);
	const names = await asEnterprise(page);
	await page.goto(SQUARES);
	await settled(page);
	const mesa = page.locator('[data-site="Mesa Campus"]');
	await expect(mesa.getByRole('img', { name: /171 Down, 2 Packet loss, 347 OK/ })).toBeVisible();
	// 171 switches are a number, and so are two routers whose names are behind them in the answer.
	await expect(mesa.locator('.kind')).toHaveText([/switch\s*✖\s*171/, /router\s*▲\s*2/]);
	const nova = page.locator('[data-site="Nova Campus"]');
	await expect(nova.locator('.kind')).toHaveCount(1); // the kinds in trouble alone
	await expect(nova.getByRole('link', { name: /nova-campus-router-\d, Packet loss/ })).toHaveCount(
		2
	);
	await expect(page.locator('[data-site]').first()).toHaveAttribute('data-site', 'Mesa Campus');
	// Only the tiles that draw each device ask for names, once each.
	await expect.poll(() => names.length).toBe(3);
	expect(new Set(names).size).toBe(3);
});

test('E.62 #2, UI-014: devices that nobody can judge are one line, and last', async ({ page }) => {
	await signIn(page);
	const state = { label: 'Unknown — collector unavailable', color: 'amber', icon: '?' };
	const status = { ...state, bucket: 'attention', severity: 20, row: 3 };
	type Site = { devices: number; states: object[]; trouble: object[]; trouble_total: number };
	await rewrite(page, /\/site-summaries$/, (json: { sites: Site[] }) => {
		for (const site of json.sites.filter((s) => s.devices > 0)) {
			site.states.unshift({ ...state, bucket: 'attention', count: 4 });
			site.trouble_total += 4;
			site.trouble.push(
				...Array.from({ length: 4 }, (_, i) => ({
					...{ device_id: crypto.randomUUID(), name: `dark-${i}`, kind: 'switch', status },
					...{ status_since: null, key_device: false, place: null }
				}))
			);
		}
	});
	await page.goto('/');
	await settled(page);
	const lines = page.getByTestId('trouble-names').locator('tbody tr');
	await expect(lines.last()).toContainText('16 devices');
	await expect(lines.last()).toContainText('this says nothing of the devices');
	await expect(lines.last()).toContainText('collector unavailable');
});

test('E.62 #3, UI-014: without the pings and the delays the names stand, and say why', async ({
	page
}) => {
	await signIn(page);
	for (const path of ['**/api/v1/latency?**', '**/history/reachability?**'])
		await page.route(path, (route) => route.fulfill({ status: 500, json: { code: 'internal' } }));
	await page.goto('/');
	const row = page.locator('[data-device="branch3"]');
	await expect(row).toContainText('Down');
	await expect(row).toContainText('no collector has a fresh reading');
	await expect(row).toContainText('could not be read', { timeout: 20_000 });
});
