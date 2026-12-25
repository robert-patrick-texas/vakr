/**
 * A custom page has the squares, the names and the strips of the standard pages, and the names of sites and
 * devices lead to their pages (UI-004, UI-008, UI-009, UI-013; Appendix E.63 #13, #31, #32).
 *
 * @packageDocumentation
 */
import type { Locator, Page } from '@playwright/test';
import { makePage, section, sectionOf } from './pages-support.ts';
import { OPERATOR, expect, passwordOf, test } from './support.ts';

/**
 * What the squares of one site say.
 *
 * @param inside - Where the board stands.
 * @returns The name of the tile, and of each square.
 */
async function tileOf(inside: Locator): Promise<string[]> {
	const tile = inside.getByRole('group', { name: /^Houston Campus/ });
	const squares = tile.locator('[data-says]');
	await expect(squares).toHaveCount(47);
	const said = await squares.evaluateAll((all) =>
		all.map((s) => `${s.getAttribute('data-says')} ${s.textContent.trim()}`)
	);
	return [(await tile.getAttribute('aria-label')) ?? '', ...said.sort()];
}

/**
 * The text of each row of a table of devices, without the times that move on.
 *
 * @param inside - Where the table stands.
 * @returns The rows.
 */
async function linesOf(inside: Locator): Promise<string[]> {
	const rows = inside.locator('tbody tr');
	await expect(rows.first()).toBeVisible();
	const text = await rows.evaluateAll((all) =>
		all.map((r) =>
			[...r.querySelectorAll('td')]
				.slice(0, 3)
				.map((c) => c.textContent)
				.join('|')
		)
	);
	return text.map((t) => t.replace(/\s+/g, ' '));
}

test('UI-008, E.63 #31: squares and names are those of the overview', async ({ page, campus }) => {
	const made = await makePage(page, campus.url, [
		section('devices', 'Squares', { look: 'squares' }),
		section('attention', 'Names'),
		section('attention', 'Half', { width: 'half' })
	]);
	await page.goto(`${campus.url}/?view=squares`);
	const squares = await tileOf(page.locator('main'));
	await page.goto(`${campus.url}/?view=names`);
	const names = await linesOf(page.getByTestId('trouble-names'));
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	expect(await tileOf(sectionOf(page, 'Squares'))).toEqual(squares);
	expect(await linesOf(sectionOf(page, 'Names'))).toEqual(names);
	const half = sectionOf(page, 'Half');
	await half.scrollIntoViewIfNeeded();
	await half.getByRole('button', { name: /^Show the 8/ }).click();
	await expect(half.locator('tr[data-device="hou-acc-29"]')).toContainText('Houston Campus');
	await expect(half.locator('thead th')).toHaveCount(4); // no room for the site and since when
});

test('E.63 #31: the trouble can have a line for each device, with every one in reach', async ({
	page,
	campus
}) => {
	const made = await makePage(page, campus.url, [
		section('attention', 'Trouble', { look: 'list', limit: 5 })
	]);
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	const one = sectionOf(page, 'Trouble');
	const pager = one.getByTestId('section-pager');
	const names = one.locator('tbody .device');
	const seen: string[] = [];
	for (const [said, rows] of [
		['1 to 5 of 13 devices', 5],
		['6 to 10 of 13 devices', 5],
		['11 to 13 of 13 devices', 3]
	] as const) {
		await expect(pager).toContainText(said);
		await expect(names).toHaveCount(rows);
		seen.push(...(await names.allTextContents()).map((n) => n.trim()));
		if (rows === 5) await pager.getByRole('button', { name: 'Next' }).click();
	}
	expect(new Set(seen).size).toBe(13);
	expect(seen.filter((n) => /^hou-acc-(29|3\d)$/.test(n))).toHaveLength(8); // no line stands for many
	// The editor shows the choice, and the other drawing.
	await page.goto(`${campus.url}/dashboards/${made.id}/edit`);
	const look = one.getByLabel('Show as');
	await expect(look).toHaveValue('list');
	await look.selectOption('By site, with names');
	await expect(one.getByRole('button', { name: /^Show the 8/ })).toBeVisible();
});

test('E.63 #31: a table with strips has the rows of the lists, and squares show a few sites whole', async ({
	page,
	campus
}) => {
	const { sites } = campus.fixtures;
	const dallas = [{ by: 'site', id: sites['Dallas DC1'] }];
	const made = await makePage(page, campus.url, [
		section('devices', 'Strips', { look: 'strips' }),
		section('devices', 'Dallas', { look: 'squares', devices: dallas })
	]);
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	const strips = sectionOf(page, 'Strips');
	const row = strips.locator('tr[data-device="hou-acc-29"]');
	await expect(row.locator('td')).toHaveCount(6);
	await expect(row).toContainText(/Down.*hou-acc-29.*switch.*Houston Campus.*Central.*100/s);
	await expect(row.locator('td').nth(4)).toContainText(/\d\d:\d\d/); // since when
	const one = sectionOf(page, 'Dallas');
	await one.scrollIntoViewIfNeeded();
	await expect(one.getByRole('group', { name: 'Dallas DC1, no trouble' })).toBeVisible();
	await expect(one.locator('[data-says]')).toHaveCount(2);
	await one.getByRole('link', { name: 'core1, OK' }).click();
	await expect(page).toHaveURL(new RegExp(`/devices/${campus.fixtures.devices['core1']}`));
});

test('UI-009, E.63 #32: the name of a site leads to its page, in a plot and in a table', async ({
	page,
	campus
}) => {
	const { sites, devices } = campus.fixtures;
	const plot = (look: string) => section('devices', look, { look, per_site: 'one' });
	const made = await makePage(page, campus.url, [
		plot('bars'),
		plot('columns'),
		plot('dots'),
		plot('map'),
		section('devices', 'radar', { look: 'radar' }),
		section('wan_circuits', 'Circuits')
	]);
	const url = `${campus.url}/dashboards/${made.id}`;
	await page.goto(url);
	const houston = `/sites/${sites['Houston Campus']}`;
	for (const look of ['bars', 'columns', 'dots', 'map']) {
		const one = sectionOf(page, look);
		await one.scrollIntoViewIfNeeded();
		const name = one.getByRole('link', { name: /^Site Houston Campus/ }).first();
		await expect(name, look).toHaveAttribute('href', houston);
	}
	const radar = sectionOf(page, 'radar');
	await radar.scrollIntoViewIfNeeded();
	const label = radar.locator('.name-link', { hasText: 'hou-rtr-02' });
	await expect(label).toHaveAttribute('href', `/devices/${devices['hou-rtr-02']}`);
	const circuits = sectionOf(page, 'Circuits');
	await circuits.scrollIntoViewIfNeeded();
	await expect(circuits.locator('a[href^="/sites/"]').first()).toBeVisible();
	// By the keyboard: the marks first, then the names of the sites, and Enter opens the page.
	const bars = sectionOf(page, 'bars');
	await bars.scrollIntoViewIfNeeded();
	await bars.locator('[data-mark]').first().focus();
	await page.keyboard.press('End');
	const last = bars.locator('[data-name]').last();
	await expect(last).toBeFocused();
	const to = (await last.getAttribute('href')) ?? '';
	await page.keyboard.press('Enter');
	await expect(page).toHaveURL(new RegExp(`${to}$`));
});

test('UI-004, SEC-006, E.63 #13: the overview and a site have a copy to change', async ({
	page,
	campus
}) => {
	const site = campus.fixtures.sites['Houston Campus'];
	const copy = (on: Page) => on.getByRole('link', { name: 'Copy to a custom page' });
	await page.request.post(`${campus.url}/api/v1/auth/login`, {
		data: { username: OPERATOR, password: passwordOf(OPERATOR) }
	});
	for (const [path, first] of [
		['/', 'Needs attention'],
		[`/sites/${site}`, 'Facts of the site']
	] as const) {
		await page.goto(`${campus.url}${path}`);
		await copy(page).click();
		await expect(page).toHaveURL(/\/dashboards\/new\?copy=/);
		await expect(sectionOf(page, first)).toBeVisible();
	}
});
