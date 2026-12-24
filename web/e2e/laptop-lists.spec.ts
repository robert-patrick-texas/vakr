/**
 * The lists on a laptop (UI-011, 12.3, 12.5, Appendix E.59): no table scrolls sideways at 1351
 * and 1265 px, with device names of 45 characters, whatever the state of the ports, in every theme;
 * the first row stands at most 220 px from the top at 1351 x 640; a port that is down makes its row no
 * higher; and one row of filters stands over the list.
 *
 * The seed's names are short, so `wide-rows.ts` gives the devices longer ones in the answers.
 * `wall-lists.spec.ts` has the kiosk displays.
 *
 * @packageDocumentation
 */
import { newDashboard } from './dashboards-support.ts';
import { ADMIN, expect, fixtures, moreFilters, settled, signIn, test } from './support.ts';
import { HEIGHT, LONG, WIDTHS, WORDS, listWidgets, longNames, sideways } from './wide-rows.ts';

/** Each list, and the address that shows it. */
const LISTS = [
	['Devices', '/devices'],
	['Devices, with the hardware', '/devices?columns=hardware'],
	['Interfaces, two lines', '/interfaces?view=two'],
	['Interfaces, one line', '/interfaces?view=one'],
	['WAN', '/wan'],
	['High priority', '/high-priority']
] as const;

test('E.59 #1, #4: no list scrolls sideways on a laptop, with names of 45 characters', async ({
	page
}) => {
	test.slow(); // six lists, two widths, three states of a port
	await signIn(page);
	const wide: string[] = [];
	for (const [width, word] of WIDTHS.flatMap((w) => WORDS.map((s) => [w, s] as const))) {
		await page.setViewportSize({ width, height: HEIGHT });
		await longNames(page, word);
		for (const [name, path] of LISTS) {
			await page.goto(path);
			await settled(page);
			await expect(page.getByRole('link', { name: LONG }).first()).toBeVisible();
			wide.push(...(await sideways(page, `${name}, ${word}, at ${width}`)));
			const cut = await page
				.locator('.device a')
				.evaluateAll((all) => all.filter((a) => a.scrollWidth > a.clientWidth).length);
			if (cut > 0) wide.push(`${name} at ${width}: ${cut} names cut`);
		}
	}
	expect(wide).toEqual([]);
});

test('E.59 #1, UI-018: no list scrolls sideways at 1265 px in any theme', async ({ page }) => {
	test.slow(); // six lists in seven themes
	await signIn(page);
	await longNames(page);
	await page.setViewportSize({ width: 1265, height: HEIGHT });
	const wide: string[] = [];
	for (const [name, path] of LISTS) {
		await page.goto(path);
		await settled(page);
		await expect(page.getByRole('link', { name: LONG }).first()).toBeVisible();
		const themes = await page.evaluate(() => window.theme.list.map((t) => t.id));
		expect(themes.length).toBeGreaterThanOrEqual(7);
		for (const theme of themes) {
			await page.evaluate((id) => window.theme.choose(id), theme);
			await page.evaluate(() => document.fonts.ready);
			wide.push(...(await sideways(page, `${name} in ${theme}`)));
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
	for (const width of WIDTHS) {
		await page.setViewportSize({ width, height: HEIGHT });
		await page.goto(`${joined.url}/devices?columns=hardware`);
		await settled(page);
		await expect(page.getByText('FOC0000A101')).toBeVisible();
		wide.push(...(await sideways(page, `hardware at ${width}`)));
	}
	expect(wide).toEqual([]);
});

test('E.59 #1: the overview, a dashboard and a device do not scroll sideways', async ({
	page,
	request
}) => {
	const fx = fixtures();
	const made = await newDashboard(request, listWidgets());
	await signIn(page);
	const wide: string[] = [];
	for (const [width, word] of WIDTHS.flatMap((w) => WORDS.map((s) => [w, s] as const))) {
		await page.setViewportSize({ width, height: HEIGHT });
		await longNames(page, word);
		for (const path of ['/', `/dashboards/${made.id}`, `/devices/${fx.devices['core1']}`]) {
			await page.goto(path);
			await settled(page);
			// The overview's own panels are not lists: only the interfaces and the rankings count here.
			const boxes =
				path === '/'
					? ':is(#hp-h, #wan-h, #top-h) ~ * .table-wrap, :is(#hp-h, #wan-h) ~ .table-wrap'
					: undefined;
			wide.push(...(await sideways(page, `${path}, ${word}, at ${width}`, boxes)));
		}
	}
	await request.delete(`/api/v1/dashboards/${made.id}`, { headers: made.csrf });
	expect(wide).toEqual([]);
});

test('E.59 #6: a port that is down takes two lines, as a port that is up does', async ({
	page
}) => {
	await signIn(page);
	await longNames(page, 'Down', LONG, false);
	const higher: string[] = [];
	for (const width of WIDTHS) {
		await page.setViewportSize({ width, height: HEIGHT });
		await page.goto('/interfaces?view=two');
		await settled(page);
		const down = page.locator('main table tbody tr:has([data-link="attention"])');
		expect(await down.count()).toBeGreaterThan(10);
		const rows = await down.evaluateAll((all) =>
			all.map((row) => ({
				text: row.textContent?.replace(/\s+/g, ' ').trim().slice(0, 90) ?? '',
				row: row.getBoundingClientRect().height,
				state: row.querySelector('td > div:has([data-link])')?.getBoundingClientRect().height ?? 999
			}))
		);
		for (const { text, row, state } of rows) {
			// A circuit with another rate each way names both, with their sources, and may need more lines.
			const twoRates = text.includes('ACME') || text.includes('Globex branch');
			if (state > 42 || (row > 56 && !twoRates))
				higher.push(`${width}: ${row} px, ${state} px: ${text}`);
		}
	}
	expect(higher).toEqual([]);
});

test('E.59: the first row stands at most 220 px from the top at 1351 x 640', async ({ page }) => {
	await signIn(page);
	await page.setViewportSize({ width: 1351, height: HEIGHT });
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
	await page.setViewportSize({ width: 1265, height: HEIGHT });
	expect((await page.getByRole('banner').boundingBox())?.height).toBeLessThanOrEqual(55);
});

test('E.59 #10: the filters take one row, and More filters says how many are in use', async ({
	page
}) => {
	await signIn(page);
	await page.setViewportSize({ width: 1265, height: HEIGHT });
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
