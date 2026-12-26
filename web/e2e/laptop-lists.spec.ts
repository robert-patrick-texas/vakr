/**
 * The lists on a laptop (UI-011, 12.3, 12.5, Appendix E.59), beside what `laptop.spec.ts` checks of
 * every page: no table scrolls sideways at 1265 px in any theme, or with the hardware of devices; the
 * first row stands at most 220 px from the top at 1351 x 640; a port that is down makes its row no
 * higher; and one row of filters stands over the list. A use "under 0.1%" is among the wide values
 * (E.73 #1).
 *
 * The seed's names are short, so `wide-rows.ts` gives the devices longer ones in the answers.
 * `wall-lists.spec.ts` has the kiosk displays.
 *
 * @packageDocumentation
 */
import { LAPTOPS, sideways } from './laptop-support.ts';
import { ADMIN, expect, moreFilters, settled, signIn, test } from './support.ts';
import { LONG, longNames } from './wide-rows.ts';

const [WIDER, NARROWER] = LAPTOPS;

/** Each list, and the address that shows it. */
const LISTS = [
	['Devices', '/devices'],
	['Devices, with the hardware', '/devices?columns=hardware'],
	['Interfaces, two lines', '/interfaces?view=two'],
	['Interfaces, one line', '/interfaces?view=one'],
	['WAN', '/wan'],
	['High priority', '/high-priority']
] as const;

test('E.59 #1, UI-018: no list scrolls sideways at 1265 px in any theme', async ({ page }) => {
	test.slow(); // six lists in nine themes
	await signIn(page);
	await longNames(page);
	await page.setViewportSize(NARROWER);
	const wide: string[] = [];
	for (const [name, path] of LISTS) {
		await page.goto(path);
		await settled(page);
		await expect(page.getByRole('link', { name: LONG }).first()).toBeVisible();
		const themes = await page.evaluate(() => window.theme.list.map((t) => t.id));
		expect(themes.length).toBeGreaterThanOrEqual(9);
		for (const theme of themes) {
			await page.evaluate((id) => window.theme.choose(id), theme);
			await page.evaluate(() => document.fonts.ready);
			for (const line of await sideways(page)) wide.push(`${name} in ${theme}: ${line}`);
		}
	}
	expect(wide).toEqual([]);
});

test('E.59 #1, E.46 #67: the hardware that devices report fits a laptop too', async ({
	page,
	joined
}) => {
	await signIn(page, ADMIN, joined.url);
	await longNames(page);
	const wide: string[] = [];
	for (const window of LAPTOPS) {
		await page.setViewportSize(window);
		await page.goto(`${joined.url}/devices?columns=hardware`);
		await settled(page);
		await expect(page.getByText('FOC0000A101')).toBeVisible();
		for (const line of await sideways(page)) wide.push(`${window.width}: ${line}`);
	}
	expect(wide).toEqual([]);
});

test('E.59 #6: a port that is down takes two lines, as a port that is up does', async ({
	page
}) => {
	await signIn(page);
	await longNames(page, 'Down');
	const higher: string[] = [];
	for (const window of LAPTOPS) {
		await page.setViewportSize(window);
		await page.goto('/interfaces?view=two');
		await settled(page);
		const down = page.locator('main table tbody tr:has([data-link="attention"])');
		expect(await down.count()).toBeGreaterThan(10);
		const rows = await down.evaluateAll((all) =>
			all.map((row) => ({
				text: row.textContent?.replace(/\s+/g, ' ').trim().slice(0, 250) ?? '',
				row: row.getBoundingClientRect().height,
				state: row.querySelector('td > div:has([data-link])')?.getBoundingClientRect().height ?? 999
			}))
		);
		for (const { text, row, state } of rows) {
			// A circuit names its carrier and its ID, and may have another rate each way: it may need
			// more lines.
			const circuit = text.includes('WAN');
			if (state > 42 || (row > 56 && !circuit))
				higher.push(`${window.width}: ${row} px, ${state} px: ${text}`);
		}
	}
	expect(higher).toEqual([]);
});

test('E.59: the first row stands at most 220 px from the top at 1351 x 640', async ({ page }) => {
	await signIn(page);
	await page.setViewportSize(WIDER);
	// The seed's silent collector puts a notice over the devices, which this rule leaves out.
	await page.route(/\/api\/v1\/devices\?/, async (route) => {
		const answer = await route.fetch();
		const body = (await answer.json()) as {
			health: { collectors: { state: { value: string } }[] };
		};
		body.health.collectors = body.health.collectors.filter((c) => c.state.value === 'healthy');
		await route.fulfill({ response: answer, json: body });
	});
	const low: string[] = [];
	for (const [name, path] of LISTS) {
		await page.goto(path);
		await settled(page);
		const box = await page.locator('main table tbody tr').first().boundingBox();
		if (!box || box.y > 220) low.push(`${name}: ${box?.y} px`);
	}
	expect(low).toEqual([]);
	// The menu keeps to one row at the smaller width too, with WAN in it.
	await page.setViewportSize(NARROWER);
	expect((await page.getByRole('banner').boundingBox())?.height).toBeLessThanOrEqual(55);
});

test('E.59 #10: the filters take one row, and More filters says how many are in use', async ({
	page
}) => {
	await signIn(page);
	await page.setViewportSize(NARROWER);
	for (const [path, form] of [
		['/devices', 'Device filters'],
		['/interfaces', 'Interface filters'],
		['/wan', 'Interface filters']
	] as const) {
		await page.goto(`${path}?carrier=ACME&include_retired=true`);
		await settled(page);
		const filters = page.getByRole('form', { name: form });
		expect((await filters.boundingBox())?.height, path).toBeLessThanOrEqual(45);
		const button = page.getByTestId('more-filters');
		await expect(button).toContainText('More filters (2)');
		await expect(button).toHaveAttribute('aria-expanded', 'false');
		await button.focus();
		await page.keyboard.press('Enter');
		await expect((await moreFilters(page)).getByLabel('Carrier')).toHaveValue('ACME');
		await page.keyboard.press('Enter');
		await expect(page.getByTestId('more-filters-panel')).toHaveCount(0);
	}
});
