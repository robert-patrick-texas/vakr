/**
 * The page of one site: its circuits first, then its devices as a list beside the chosen one, or as rows
 * that open (UI-005, UI-009, UI-011, UI-013, UI-014, MPOS-008; Appendix E.62 #8 to #14).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { LAPTOPS, sideways } from './laptop-support.ts';
import { ADMIN, OPERATOR, expect, fixtures, rewrite, settled, signIn, test } from './support.ts';
import type { Server } from './servers.ts';

/**
 * Open the site with 47 devices.
 *
 * @param page - The page.
 * @param campus - Its server.
 * @param query - The address's query.
 */
async function openCampus(page: Page, campus: Server, query = ''): Promise<void> {
	await signIn(page, OPERATOR, campus.url);
	await page.goto(`${campus.url}/sites/${campus.fixtures.sites['Houston Campus']}${query}`);
	await settled(page);
}
const list = (page: Page) => page.getByRole('list', { name: 'Devices' });
const row = (page: Page, name: string) =>
	list(page).getByRole('button', { name: new RegExp(name) });
const glance = (page: Page, name: string) => page.locator(`[data-glance="${name}"]`);

test('E.62 #8: the name, the worst state, the place and the time, then the WAN circuits', async ({
	page,
	campus
}) => {
	await openCampus(page, campus);
	await expect(page.getByRole('heading', { level: 1 })).toHaveText('Houston Campus');
	await expect(page.getByTestId('site-count')).toHaveText('10 of 47 in trouble');
	const line = page.getByTestId('site-line');
	await expect(line).toContainText('code HOU1');
	await expect(line).toContainText(/local time \d\d:\d\d \(America\/Chicago\)/);
	const wan = page.locator('table:has(caption:text("WAN circuits"))');
	await expect(wan.locator('tbody tr')).toHaveCount(2);
	const circuits = await wan.boundingBox();
	const devices = await list(page).boundingBox();
	expect((circuits?.y ?? 0) + (circuits?.height ?? 0)).toBeLessThan(devices?.y ?? 0);
	await expect(page.getByRole('link', { name: 'Edit', exact: true })).toHaveCount(0);
	await page.getByRole('link', { name: 'Devices as a list' }).click();
	await expect(page.getByTestId('browsing')).toContainText('site Houston Campus');
});

test('E.62 #10, #14: 47 devices fold: trouble first, then a closed line for each kind', async ({
	page,
	campus
}) => {
	await openCampus(page, campus);
	const items = list(page).getByRole('button');
	const words = (await items.allTextContents()).map((t) => t.replace(/\s+/g, ' ').trim());
	expect(words.map((t) => t.replace(/ since .*/, '').replace(/ \d.*(%|ms)$/, ''))).toEqual([
		expect.stringMatching(/8 switches Down$/),
		expect.stringMatching(/hou-acc-05 .*packet loss$/),
		expect.stringMatching(/hou-rtr-02 .*high latency$/),
		expect.stringMatching(/1 firewall no trouble/),
		expect.stringMatching(/1 router no trouble/),
		expect.stringMatching(/29 switches no trouble/),
		expect.stringMatching(/6 wireless controllers no trouble/)
	]);
	const calm = row(page, '29 switches');
	await calm.click();
	await expect(calm).toHaveAttribute('aria-expanded', 'true');
	await expect(list(page).locator('.device')).toHaveCount(2 + 25); // 25 at a time
	await list(page).getByRole('button', { name: 'Show more of 4' }).click();
	await expect(list(page).locator('.device')).toHaveCount(2 + 29);
	await row(page, '8 switches').click();
	await expect(row(page, 'hou-acc-31')).toContainText(/✖\s+Down/);
	// Find looks in every line, and opens the lines that hold a hit.
	await calm.click();
	await page.getByLabel('Find a device here').fill('wlc-0');
	await expect(list(page).locator('.device')).toHaveCount(6);
	await page.getByLabel('Find a device here').fill('no such device');
	await expect(page.getByText('No device here matches “no such device”.')).toBeVisible();
});

test('E.62 #9, #11: Split shows the chosen device beside the list, by pointer and by keyboard', async ({
	page,
	campus
}) => {
	await openCampus(page, campus);
	// The first device that the list shows, until a person chooses.
	await expect(row(page, 'hou-acc-05')).toHaveAttribute('aria-current', 'true');
	await row(page, 'hou-rtr-02').click();
	await expect(row(page, 'hou-rtr-02')).toHaveAttribute('aria-current', 'true');
	const shown = glance(page, 'hou-rtr-02');
	await expect(shown).toContainText('High latency');
	await expect(shown.locator('[data-track="ping"], [data-testid="ping"]').first()).toBeVisible();
	await expect(shown.locator('[data-graph="delay"]')).toBeVisible();
	const ports = shown.locator('table:has(caption:text("The first interfaces")) tbody tr');
	await expect(ports).toHaveCount(2);
	await row(page, 'hou-acc-05').click();
	await expect(glance(page, 'hou-acc-05')).toBeVisible();
	const id = campus.fixtures.devices['hou-acc-05'];
	await expect(page).toHaveURL(new RegExp(`device=${id}`));
	// The list is one stop: the arrow keys go through it, and the device follows when they rest.
	await page.keyboard.press('ArrowDown');
	await expect(row(page, 'hou-rtr-02')).toBeFocused();
	await expect(shown).toBeVisible();
	await page.reload();
	await settled(page);
	await expect(shown).toBeVisible(); // the address holds the device
	await shown.getByRole('link', { name: 'Open device' }).click();
	await expect(page.getByRole('heading', { level: 1 })).toHaveText('hou-rtr-02');
});

test('E.62 #9: Rows opens a device in its place, and the browser keeps the view', async ({
	page,
	campus
}) => {
	await openCampus(page, campus);
	await page.getByRole('group', { name: 'View' }).getByRole('button', { name: 'Rows' }).click();
	const table = page.getByTestId('device-rows');
	const slow = table.locator('[data-device="hou-rtr-02"]');
	await expect(slow).toContainText(/26\d \/ 26\d ms/); // both collectors, never one number
	await expect(slow.getByRole('img')).toHaveCount(2);
	const name = slow.getByRole('button', { name: 'hou-rtr-02' });
	await expect(name).toHaveAttribute('aria-expanded', 'false');
	await name.click();
	await expect(name).toHaveAttribute('aria-expanded', 'true');
	await expect(table.locator('[data-glance="hou-rtr-02"]')).toBeVisible();
	await name.press('Enter');
	await expect(table.locator('[data-glance]')).toHaveCount(0);
	await page.goto(`${campus.url}/sites/${campus.fixtures.sites['Austin']}`);
	await expect(page.getByTestId('device-rows')).toBeVisible();
	// Six devices are one list, with nothing folded.
	await expect(page.locator('[data-device]')).toHaveCount(6);
});

test('E.62 #12: three orders, and the address holds the one chosen', async ({ page }) => {
	await signIn(page, OPERATOR);
	await page.goto(`/sites/${fixtures().sites['Austin']}`);
	await settled(page);
	const names = async () =>
		(await list(page).locator('.device .name').allTextContents()).map(
			(t) => /[a-z]+-?[a-z0-9]+/.exec(t)?.[0]
		);
	expect(await names()).toEqual(['branch3', 'branch9', 'branch7', 'access2', 'access10', 'edge-a']);
	const sort = page.getByRole('group', { name: 'Sort' });
	await sort.getByRole('button', { name: 'Name' }).click();
	await expect(page).toHaveURL(/sort=name/);
	expect(await names()).toEqual(['access2', 'access10', 'branch3', 'branch7', 'branch9', 'edge-a']);
	await sort.getByRole('button', { name: 'Worst first' }).click();
	await expect(page).not.toHaveURL(/sort=/);
});

test('E.62 #12, UI-013: no row moves while the pointer or the keyboard is in the list', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	let turned = false;
	type Answer = { rows: { name: string; status: object }[] };
	await rewrite(page, /\/api\/v1\/devices$/, (json: Answer) => {
		if (!turned) return;
		// edge-a goes down, so the newest order has it first.
		const [down] = json.rows.filter((r) => r.name === 'branch3');
		const edge = json.rows.find((r) => r.name === 'edge-a');
		if (!down || !edge) return;
		edge.status = down.status;
		json.rows.sort((a, b) => Number(b === edge) - Number(a === edge));
	});
	await page.clock.install();
	await page.goto(`/sites/${fixtures().sites['Austin']}`);
	await settled(page);
	const first = list(page).locator('.device').first();
	await expect(first).toContainText('branch3');
	await first.hover();
	turned = true;
	await page.clock.fastForward('00:31');
	await expect(row(page, 'edge-a')).toContainText('Down'); // the value is new, the place is not
	await expect(first).toContainText('branch3');
	const held = page.getByTestId('order-held');
	await expect(held).toContainText('The order is held while you are in the list.');
	await page.mouse.move(0, 0);
	await page.clock.runFor(500);
	await expect(first).toContainText('edge-a');
	await expect(held).not.toContainText('held');
});

test('E.62 #8, UI-014: a site with no device, no circuit or nothing polled says so', async ({
	page
}) => {
	await signIn(page, ADMIN);
	await page.goto(`/sites/${fixtures().sites['Depot']}`);
	await settled(page);
	await expect(page.getByTestId('site-line')).toContainText('no code');
	await expect(page.getByText('No WAN circuit is recorded for this site.')).toBeVisible();
	await expect(page.getByTestId('nothing-polled')).toContainText('vakr has no device at this site');
	await expect(page.getByRole('link', { name: 'Edit', exact: true })).toBeVisible();
	await page.goto('/sites/0193a8e2-6c1f-7a10-8b2c-3d4e5f00ffff');
	await settled(page);
	await expect(page.getByText('vakr has no such site.')).toBeVisible();
	type Answer = { rows: { status: object }[] };
	await rewrite(page, /\/api\/v1\/devices$/, (json: Answer) => {
		const status = { label: 'Disabled', color: 'gray', icon: '○', bucket: 'offline' };
		for (const r of json.rows) r.status = { ...status, severity: 90, row: 1 };
	});
	await page.goto(`/sites/${fixtures().sites['Frankfurt']}`);
	await settled(page);
	await expect(page.getByTestId('nothing-polled')).toContainText(
		'polls no device at this site now'
	);
});

test('E.62 #6, #8, UI-014: without telemetry a site is unknown, and nothing is called trouble', async ({
	page,
	degraded
}) => {
	await signIn(page, OPERATOR, degraded.url);
	await page.goto(`${degraded.url}/sites/${degraded.fixtures.sites['Austin']}`);
	await settled(page);
	await expect(page.getByTestId('site-count')).toHaveText('6 of 6 unknown');
	await expect(glance(page, 'access2')).toContainText('telemetry unavailable');
	await page.goto(`${degraded.url}/?view=squares`);
	await settled(page);
	await expect(page.getByTestId('site-board')).toContainText(
		'No site has trouble. 3 sites have devices that are unknown.'
	);
	await expect(page.getByRole('link', { name: /^core1, Unknown/ })).toBeVisible();
});

test('E.62 #8, META-020: a site of hirdir has a link to its record there', async ({
	page,
	joined
}) => {
	await signIn(page, OPERATOR, joined.url);
	await page.goto(`${joined.url}/sites/${joined.fixtures.sites['Dallas DC1']}`);
	await settled(page);
	await expect(page.getByRole('link', { name: 'Open in hirdir' })).toHaveAttribute(
		'href',
		/\/site\/0193a8e2-6c1f-7a10-8b2c-000000000003$/
	);
});

test('UI-011, E.58 #1: the page of a large site fits a laptop, in each view', async ({
	page,
	campus
}) => {
	for (const window of LAPTOPS) {
		await page.setViewportSize(window);
		for (const query of ['?view=split', '?view=rows', '?view=split&sort=ours']) {
			await openCampus(page, campus, query);
			if (query.includes('ours')) await page.getByRole('button', { name: 'Arrange' }).click();
			else await row(page, '8 switches').or(page.getByText('8 switches')).first().click();
			await settled(page);
			expect(await sideways(page), `${query} at ${window.width}`).toEqual([]);
		}
		await openCampus(page, campus);
		const devices = await list(page).boundingBox();
		expect(devices?.y, 'the devices start in the first window').toBeLessThan(420);
	}
});
