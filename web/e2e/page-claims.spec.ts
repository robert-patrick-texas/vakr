/**
 * A custom page claims nothing that is not so: no "No site has trouble" while devices are down, no pattern
 * that matches nothing, no half name, no grey without its reason (UI-011, UI-014, UI-015; Appendix E.62 #3, #4,
 * E.63 #4, #9, #16, #23, #31).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { makePage, section, sectionOf } from './pages-support.ts';
import { expect, rewrite, test } from './support.ts';

const plot = (look: string, more = {}) => section('devices', look, { look, ...more });

test('UI-014, E.63 #4: squares show every device, also where "One" or "Two" was stored', async ({
	page,
	campus
}) => {
	const made = await makePage(page, campus.url, [
		plot('squares', { per_site: 'one' }),
		section('devices', 'two', { look: 'squares', per_site: 'two' }),
		plot('strips', { per_site: 'one' })
	]);
	for (const path of ['dashboards', 'kiosk/dashboard']) {
		await page.goto(`${campus.url}/${path}/${made.id}`);
		for (const title of ['squares', 'two']) {
			const board = sectionOf(page, title).getByTestId('site-board');
			await expect(board).toContainText('2 sites have trouble.');
			await expect(board.getByRole('group', { name: /^Houston Campus/ })).toContainText('10 of 47');
		}
		const strips = sectionOf(page, 'strips');
		await strips.scrollIntoViewIfNeeded();
		await expect(strips.getByTestId('plot-devices')).toHaveText('57 devices: every device');
		await expect(strips.locator('tr[data-device="hou-acc-29"]')).toContainText('Down');
	}
	await page.goto(`${campus.url}/dashboards/${made.id}/edit`);
	await expect(sectionOf(page, 'squares').getByLabel('Show as')).toHaveValue('squares');
	await expect(sectionOf(page, 'squares').getByLabel('Of each site')).toHaveCount(0);
});

test('E.63 #9: Enter takes the site that a person means, and never a pattern that nobody typed', async ({
	page,
	campus
}) => {
	const made = await makePage(page, campus.url, [plot('radar')]);
	await page.goto(`${campus.url}/dashboards/${made.id}/edit`);
	const one = sectionOf(page, 'radar');
	const box = one.getByRole('combobox', { name: 'Add devices' });
	const site = one.getByRole('button', { name: /^Take out site Houston Campus/ });
	for (const typed of ['houston', 'Houston Campus']) {
		await box.fill(typed);
		await expect(one.getByRole('listbox').getByRole('option').first()).toContainText(
			'site Houston Campus'
		);
		await expect(one.getByRole('listbox').getByRole('option').last()).toContainText('names like');
		await page.keyboard.press('Enter');
		await expect(one.getByTestId('device-count')).toHaveText('47 devices');
		await site.click();
	}
});

test('E.62 #3, E.63 #31: a strip of a day has steps of 15 minutes, on both pages', async ({
	page,
	campus
}) => {
	const made = await makePage(page, campus.url, [plot('strips')]);
	for (const path of ['/?view=names', `/dashboards/${made.id}`]) {
		const read = page.waitForResponse(/\/devices\/history\/reachability/);
		await page.goto(`${campus.url}${path}`);
		const { grid } = (await (await read).json()) as { grid: { step_seconds: number } };
		expect(grid.step_seconds, path).toBe(900);
	}
});

/**
 * Find the words of a drawing that leave it.
 *
 * @param page - The page.
 * @returns Each with how far it goes out; words on a slant count too.
 */
const outside = (page: Page) =>
	page.locator('[data-plot] svg[role="group"]').evaluateAll((all) =>
		all.flatMap((svg) => {
			const frame = svg.getBoundingClientRect();
			return [...svg.querySelectorAll('text')].flatMap((text) => {
				const box = text.getBoundingClientRect();
				const out = Math.max(frame.left - box.left, box.right - frame.right);
				return out > 0.5 ? [`${text.textContent?.trim()} ${out.toFixed(1)}`] : [];
			});
		})
	);

test('E.63 #16: a name at the edge of a drawing is whole, in whatever font', async ({
	page,
	campus
}) => {
	// Wide letters, and delays that put the marks at the edges.
	await rewrite(
		page,
		/\/latency$/,
		(json: { rows: { name: string; site: string | null; positions: object[] }[] }) => {
			for (const row of json.rows) {
				if (row.site) row.site = `WWW MMM ${row.site.slice(0, 9)}`;
				row.name = `WMWMWMWM-${row.name}`;
				for (const p of row.positions) Object.assign(p, { delay_ms: 290, judged_delay_ms: 290 });
			}
		}
	);
	const looks = ['map', 'radar', 'bars', 'columns', 'dots', 'usual', 'delay_loss'];
	const made = await makePage(page, campus.url, [
		...looks.map((look) => plot(look, look === 'map' ? { per_site: 'one' } : {})),
		section('devices', 'sites', { look: 'bars', per_site: 'one' })
	]);
	await page.setViewportSize({ width: 1351, height: 6000 });
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	await expect(page.locator('[data-plot] [data-mark]').first()).toBeVisible();
	await expect(page.locator('[data-plot]')).toHaveCount(looks.length + 1);
	expect(await outside(page)).toEqual([]);
});

test('UI-008, E.62 #4, E.63 #31: the same devices are at the same number of sites, with as many squares', async ({
	page,
	campus
}) => {
	const made = await makePage(page, campus.url, [
		plot('squares'),
		plot('map', { per_site: 'one' })
	]);
	const said = '57 devices: 56 at 4 sites, 1 without a site. 2 sites have trouble.';
	await page.goto(`${campus.url}/?view=squares`);
	const board = page.getByTestId('site-board');
	await expect(board).toContainText(said);
	const quiet = board.locator('[data-fit="quiet"]');
	await expect(quiet.getByRole('heading')).toHaveText(
		'2 sites with no trouble, 2 sites without a device, the devices without a site: one square each'
	);
	await expect(quiet.locator('[data-says]')).toHaveCount(2 + 2 + 1);
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	await expect(sectionOf(page, 'squares').getByTestId('site-board')).toContainText(said);
	const map = sectionOf(page, 'map');
	await map.scrollIntoViewIfNeeded();
	await expect(map.getByRole('group', { name: /5 devices at 4 sites/ }).first()).toBeVisible();
});

test('UI-010, E.63 #23, E.78: stacked bands name the circuit that has no data, and go on without it', async ({
	page,
	campus
}) => {
	// Of these two, the seed has only the last hour of ACME-7001.
	const { interfaces } = campus.fixtures;
	const ports = [interfaces['core1/Gi0/0/1'], interfaces['hou-rtr-01/Gi0/0/0']];
	const made = await makePage(page, campus.url, [
		section('bands', 'Bands', { look: 'three', interfaces: ports }),
		section('bands', 'Alone', { look: 'inbound', interfaces: ports.slice(1) })
	]);
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	const time = String.raw`(\d\d-\d\d )?\d\d:\d\d`;
	const when = `ACME ACME-7001 not measured ${time} to ${time}\\.$`;
	const whose = (title: string) => sectionOf(page, title).getByTestId('whose-gaps');
	// The other circuit has a gap of half an hour in that time: none was measured then.
	await expect(whose('Bands')).toHaveText(
		new RegExp(
			`^Hatched: not all were measured, so the sum is at least this much\\. Grey: none was measured\\. ACME ACME-1001 not measured .*; ${when}`
		)
	);
	await sectionOf(page, 'Alone').scrollIntoViewIfNeeded();
	await expect(whose('Alone')).toHaveText(new RegExp(`^Grey: none was measured\\. ${when}`));
});
