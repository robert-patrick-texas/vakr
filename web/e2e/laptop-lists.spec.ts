/**
 * The lists on a laptop (UI-011, 12.3, 12.5, Appendix E.59): no table scrolls sideways at 1351
 * and 1265 px, with device names of 45 characters, in every theme; the first row stands at most
 * 220 px from the top at 1351 x 640; and one row of filters stands over it.
 *
 * The seed's names are short, so the test gives the devices longer ones in the API's answers.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { newDashboard } from './dashboards-support.ts';
import { newToken, setUp, shown } from './kiosk-support.ts';
import { ADMIN, expect, fixtures, moreFilters, settled, signIn, test } from './support.ts';

const HEIGHT = 640;
const WIDTHS = [1351, 1265];
/** 45 characters, as a real name of a site, a role, a number and a domain has. */
const LONG = 'dallas-dc1-distribution-switch-04.example.net';

/** Each list, and the address that shows it. */
const LISTS = [
	['Devices', '/devices'],
	['Devices, with the hardware', '/devices?columns=hardware'],
	['Interfaces, two lines', '/interfaces?view=two'],
	['Interfaces, one line', '/interfaces?view=one'],
	['WAN', '/wan'],
	['High priority', '/high-priority']
] as const;

interface Reading {
	text: string;
	value: unknown;
	stale: boolean;
}

interface Row {
	name?: string;
	status?: { label: string; color: string; icon: string };
	ref?: { device: string };
	current?: Record<string, object>;
}

/**
 * Make an interface's row as wide as real ones get: its port is down since some days, and its
 * values are from an old sample.
 *
 * @param current - The row's current values, changed in place.
 */
function wideValues(current: Record<string, object>): void {
	const at = new Date(Date.now() - 3 * 86_400_000).toISOString();
	for (const [name, part] of Object.entries(current)) {
		const reading = part as Reading | null;
		if (typeof reading?.text !== 'string' || reading.value === null) continue;
		current[name] = { ...reading, text: `${reading.text} (stale)`, stale: true };
	}
	current['link'] = {
		word: 'Down',
		level: 'attention',
		since: at,
		last_traffic_at: at,
		reason: null
	};
}

/**
 * Give every device of the answers a long name, and some rows the widest values there are.
 *
 * @param page - The page, before it opens.
 */
async function longNames(page: Page): Promise<void> {
	await page.route(
		/\/api\/v1\/(devices|interfaces|wan-circuits|high-priority)\?/,
		async (route) => {
			const answer = await route.fetch();
			const body = (await answer.json()) as { rows?: Row[] };
			(body.rows ?? []).forEach((row, i) => {
				if (row.ref) row.ref.device = LONG;
				else row.name = LONG;
				if (i % 3 === 0 && row.current) wideValues(row.current);
				if (i === 0 && row.status)
					row.status = {
						...row.status,
						label: 'Packet loss and high latency',
						color: 'amber',
						icon: '▲'
					};
			});
			await route.fulfill({ response: answer, json: body });
		}
	);
}

/**
 * What is wider than its place: the page, or the box around a table.
 *
 * @param page - The page.
 * @param name - What to call the page in a message.
 * @param boxes - Which boxes to look at.
 * @returns One line for each, with by how much.
 */
async function sideways(page: Page, name: string, boxes = '.table-wrap, .card'): Promise<string[]> {
	const found = await page.evaluate((selector) => {
		const root = document.documentElement;
		return [root, ...document.querySelectorAll(selector)]
			.map((e) => ({
				what: e === root ? 'the page' : (e.querySelector('caption') ?? e).textContent.trim(),
				by: e.scrollWidth - e.clientWidth
			}))
			.filter(({ by }) => by > 0)
			.map(({ what, by }) => `${what.slice(0, 40)}: ${by} px`);
	}, boxes);
	return found.map((line) => `${name}: ${line}`);
}

test('E.59 #1, #4: no list scrolls sideways on a laptop, with names of 45 characters', async ({
	page
}) => {
	await signIn(page);
	await longNames(page);
	const wide: string[] = [];
	for (const width of WIDTHS) {
		await page.setViewportSize({ width, height: HEIGHT });
		for (const [name, path] of LISTS) {
			await page.goto(path);
			await settled(page);
			await expect(page.getByRole('link', { name: LONG }).first()).toBeVisible();
			wide.push(...(await sideways(page, `${name} at ${width}`)));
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

test('E.59 #1: the overview, a dashboard and the wall do not scroll sideways', async ({
	page,
	request,
	browser,
	baseURL
}) => {
	const fx = fixtures();
	const made = await newDashboard(request, [
		{
			kind: 'pinned_interfaces',
			title: 'Uplinks',
			interfaces: [fx.interfaces['core1/Gi0/0/1'], fx.interfaces['core1/Gi0/0/2']]
		},
		{ kind: 'interface_selection', title: 'WAN circuits', criteria: { wan_only: true } },
		{ kind: 'device_selection', title: 'Wide devices', criteria: { tag_id: fx.tags['wan'] } }
	]);
	await signIn(page);
	const wide: string[] = [];
	for (const width of WIDTHS) {
		await page.setViewportSize({ width, height: HEIGHT });
		for (const path of ['/', `/dashboards/${made.id}`, `/devices/${fx.devices['core1']}`]) {
			await page.goto(path);
			await settled(page);
			// The overview's own panels are not lists: only the interfaces and the rankings count here.
			const boxes =
				path === '/'
					? ':is(#hp-h, #wan-h, #top-h) ~ * .table-wrap, :is(#hp-h, #wan-h) ~ .table-wrap'
					: undefined;
			wide.push(...(await sideways(page, `${path} at ${width}`, boxes)));
		}
	}
	const { token } = await newToken(request);
	const wall = await browser.newPage({ baseURL });
	await setUp(wall, token);
	for (const width of WIDTHS) {
		await wall.setViewportSize({ width, height: HEIGHT });
		for (const board of ['overview', 'high-priority', 'wan', 'rankings', `dashboard/${made.id}`]) {
			await wall.goto(`/kiosk/${board}`);
			await shown(wall);
			wide.push(...(await sideways(wall, `the wall's ${board} at ${width}`)));
		}
	}
	await wall.close();
	await request.delete(`/api/v1/dashboards/${made.id}`, { headers: made.csrf });
	expect(wide).toEqual([]);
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
