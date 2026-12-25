/**
 * The plots of devices on a custom page: their marks, their words, their tables, the collectors, and
 * the admin's settings (E.60 #3 to #8, #19; E.63 #14 to #20, #25; MPOS-008, UI-011, WEB-T09).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import type { Server } from './servers.ts';
import { makePage, section, sectionOf, type Body } from './pages-support.ts';
import { expect, rewrite, test } from './support.ts';

const plot = (look: string, more: Body = {}) => section('devices', look, { look, ...more });

/**
 * Open a page with some plots.
 *
 * @param page - The page.
 * @param campus - The server.
 * @param plots - The sections.
 */
async function open(page: Page, campus: Server, plots: Body[]): Promise<void> {
	const made = await makePage(page, campus.url, plots);
	await page.goto(`${campus.url}/dashboards/${made.id}`);
}

test('E.63 #16: the scatter plots draw only what stands out, and say how many they leave out', async ({
	page,
	campus
}) => {
	await open(page, campus, [plot('delay_loss'), plot('usual')]);
	const loss = sectionOf(page, 'delay_loss');
	await expect(loss.locator('[data-mark]').first()).toBeVisible();
	const names = await loss
		.locator('[data-mark]')
		.evaluateAll((m) => m.map((e) => e.getAttribute('data-mark')));
	expect(names).toContain('hou-rtr-02'); // slow, and loses nothing: the bottom quarter
	expect(names).toContain('hou-acc-05'); // loses probes
	expect(names).not.toContain('core1');
	await expect(loss.getByTestId('plot-words')).toContainText(
		/\d+ devices are within their usual and not drawn/
	);
	const y = async (name: string) =>
		(await loss.locator(`[data-mark="${name}"]`).first().boundingBox())?.y ?? 0;
	const quarter = (await loss.locator('.quarter').boundingBox())?.y ?? 0;
	expect(await y('hou-rtr-02')).toBeGreaterThan(quarter);
	expect(await y('hou-acc-05')).toBeLessThan(quarter);
	await loss.getByRole('button', { name: 'Draw them too' }).click();
	await expect(loss.locator('[data-mark="core1"]').first()).toBeAttached();
	await expect(loss.locator('[data-plot]')).toHaveAttribute('data-drawn', '40');

	const usual = sectionOf(page, 'usual');
	await expect(usual.locator('[data-mark="hou-rtr-02"]').first()).toBeVisible();
	await expect(usual.locator('[data-mark="hou-acc-05"]')).toHaveCount(0); // a loss is no move
});

test('E.63 #14: East, West and Both; both are two marks, and never an average', async ({
	page,
	campus
}) => {
	await open(page, campus, [plot('radar'), plot('map', { per_site: 'one' })]);
	const radar = sectionOf(page, 'radar');
	const router = radar.locator('[data-mark="hou-rtr-02"]');
	await expect(router).toHaveCount(2);
	await expect(router.first()).toHaveAttribute(
		'aria-label',
		/from east 2\d\d ms.*from west 2\d\d ms/
	);
	await radar.getByRole('button', { name: 'West' }).click();
	await expect(router).toHaveCount(1);
	await expect(router).not.toHaveAttribute('aria-label', /from east/);
	const map = sectionOf(page, 'map');
	await expect(map.locator('svg[role="group"]')).toHaveCount(2);
	await expect(map).toContainText(/Houston Campus \d+\/47/);
	// One site alone, with every device of it.
	await map
		.getByLabel('Only the site')
		.selectOption({ label: 'Houston Campus (Americas > Central)' });
	await expect(map.locator('svg[role="group"]').first().locator('[data-mark]')).toHaveCount(47);
});

test('MPOS-008, E.63 #14: with one collector there is no choice, and the line says why', async ({
	page,
	campus
}) => {
	await rewrite(page, /\/view$/, (json: { collectors: { position: string; gives_data: boolean; reason: string | null }[] }) => {
		for (const c of json.collectors)
			if (c.position === 'west') Object.assign(c, { gives_data: false, reason: 'no fresh ping result' });
	}); // prettier-ignore
	await open(page, campus, [plot('dots', { collector: 'east' })]);
	await expect(page.getByTestId('collector-words')).toHaveText(
		'From East. West gives no data now (no fresh ping result).'
	);
	await expect(page.getByRole('button', { name: 'Both' })).toHaveCount(0);
});

test('UI-011, E.63 #19, #20: one Tab stop, arrows between marks, Enter opens, and a table has the facts', async ({
	page,
	campus
}) => {
	await open(page, campus, [plot('bars', { per_site: 'one' }), plot('columns')]);
	const bars = sectionOf(page, 'bars');
	await expect(bars.locator('[data-mark]').first()).toBeVisible();
	await expect(bars.locator('[data-mark][tabindex="0"]')).toHaveCount(1);
	const first = bars.locator('[data-mark]').first();
	await first.focus();
	await page.keyboard.press('ArrowDown');
	await expect(bars.locator('[data-mark]').nth(1)).toBeFocused();
	await expect(bars.locator('.tip')).toBeVisible();
	const facts = bars.getByTestId('plot-table');
	await facts.locator('summary').click();
	await expect(facts.locator('tbody tr').first()).toBeVisible();
	expect(await facts.locator('tbody tr').count()).toBe(
		2 * (await bars.locator('[data-mark]').count()) + 2
	);
	const columns = sectionOf(page, 'columns');
	await columns.scrollIntoViewIfNeeded();
	await expect(columns.getByTestId('no-delay')).toContainText('No delay to rank: ');
	await expect(columns).toContainText('The first 24 of');
	await columns.getByRole('button', { name: 'Show all' }).click();
	await expect(columns).toContainText(/All \d+\./);
	await bars.locator('[data-mark]').nth(1).focus();
	await page.keyboard.press('Enter');
	await expect(page).toHaveURL(/\/devices\/[0-9a-f-]{36}$/);
});

test('E.63 #4, #18: squares have a sign for trouble, and strips the ping of each device', async ({
	page,
	campus
}) => {
	await open(page, campus, [plot('squares'), plot('strips')]);
	const squares = sectionOf(page, 'squares');
	const down = squares.getByRole('link', { name: /hou-acc-29, Down/ });
	await expect(down).toHaveText('✖');
	await expect(squares.getByRole('link', { name: 'core1, OK' })).toBeVisible();
	const strips = sectionOf(page, 'strips');
	await strips.scrollIntoViewIfNeeded();
	const row = strips.locator('tbody tr').filter({ hasText: 'hou-acc-29' });
	await expect(
		row.getByRole('img', { name: /Ping from east, 24 h\..*(o answer|ost probes)/ })
	).toBeVisible();
	await expect(row.getByRole('img', { name: /Ping from west, 24 h\./ })).toBeVisible();
	await strips.getByRole('button', { name: 'Next' }).click();
	await expect(strips).toContainText('25 to 48 of');
});

test('SEC-006, DB-003, E.63 #17, #25: the admin says which moves count and how many get a shadow', async ({
	page,
	campus
}) => {
	const made = await makePage(page, campus.url, [plot('radar')]);
	const board = `${campus.url}/dashboards/${made.id}`;
	await page.goto(board);
	await expect(page.locator('[data-shadow="shadow"]').first()).toBeAttached();
	await page.getByRole('button', { name: 'Trail' }).click();
	await expect(page.locator('[data-shadow="trail"] .step').first()).toBeAttached();
	await page.getByRole('button', { name: 'Off', exact: true }).click();
	await expect(page.locator('[data-shadow]')).toHaveCount(0);
	await expect(page.getByTestId('plot-words')).toContainText('Far counts large moves alone.');

	await page.goto(`${campus.url}/admin`);
	const settings = page.getByTestId('display-settings');
	await settings.getByRole('button', { name: '5 ms and more', exact: true }).click();
	await expect(settings.getByTestId('display-outcome')).toContainText('Saved.');
	// Another admin saves in between: the second save is refused, and shows the newer settings.
	const now = (await (await page.request.get(`${campus.url}/api/v1/settings/display`)).json()) as {
		version: number;
	};
	const other = await page.request.patch(`${campus.url}/api/v1/settings/display`, {
		data: { version: now.version, shadows: 'all' },
		headers: made.csrf
	});
	expect(other.status()).toBe(200);
	await settings.getByRole('button', { name: '10 ms and more' }).click();
	await expect(settings.getByTestId('display-outcome')).toContainText('another admin changed');
	await expect(settings.getByRole('button', { name: 'All', exact: true })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	await page.goto(board);
	await expect(page.getByTestId('plot-words')).toContainText('Far counts moves of 5 ms and more.');
	await expect(page.locator('[data-shadow]'), 'the reader’s own choice stays').toHaveCount(0);
});
