/**
 * Custom pages on a wall display: every kind is drawn, and nothing there leads away or asks for a
 * hand (UI-004, UI-013; Appendix E.63 #26).
 *
 * @packageDocumentation
 */
import { adminCsrf, newToken, setUp, shown } from './kiosk-support.ts';
import { newDashboard } from './dashboards-support.ts';
import { section } from './pages-support.ts';
import { expect, fixtures, signIn, test } from './support.ts';

const LOOKS = 'radar usual delay_loss map bars columns dots squares strips'.split(' ');
/** The kinds about one device. */
const OF_DEVICE =
	'head key_figures ping_strips delay_graph graph_numbers facts hardware discovery'.split(' ');
/** What a person could press. */
const PRESS =
	'main [data-section] :is(button, a[href], select, input, [role="combobox"], [role="button"])';

/**
 * A page for a set of devices with every kind that it can hold.
 *
 * @returns The sections.
 */
function ofSet() {
	const { interfaces, sites } = fixtures();
	const half = { width: 'half' };
	return [
		...LOOKS.map((look) => section('devices', look, { look, ...half })),
		section('site_graphs', 'Sites', { look: 'ping_wan' }),
		section('bands', 'Bands', { interfaces: [interfaces['core1/Gi0/0/1']] }),
		section('combined', 'Combined', {
			look: 'all',
			interfaces: [interfaces['core1/Gi0/0/1'], interfaces['core1/Gi0/0/2']]
		}),
		section('interface_graphs', 'Graphs', { which: 'wan' }),
		section('interface_graphs', 'Packets', { which: 'wan', look: 'packets' }),
		section('interface_graphs', 'State', { which: 'wan', look: 'state' }),
		section('interface_table', 'Table', { which: 'watched' }),
		section('wan_circuits', 'WAN'),
		section('attention', 'Attention'),
		section('attention', 'Each device', { look: 'list' }),
		section('counts', 'Counts', half),
		section('health', 'Health', half),
		section('events', 'Events'),
		section('browse', 'Browse'),
		section('site_facts', 'Site', { site_id: sites['Austin'] })
	];
}

test('UI-013, E.63 #26: no section of a page has a link or a control on a wall display', async ({
	page,
	request
}) => {
	test.slow();
	const { devices } = fixtures();
	const all = await newDashboard(request, ofSet());
	const device = await newDashboard(request, OF_DEVICE.map((k) => section(k, k)), 60, 'device'); // prettier-ignore
	const groups = await newDashboard(request, ['Group', 'Second group'].map((title) => section('group_delay', title, { width: 'half' }))); // prettier-ignore
	const { token } = await newToken(request);
	await setUp(page, token);
	await page.setViewportSize({ width: 1920, height: 1080 });
	for (const path of [all.id, groups.id, `${device.id}?device=${devices['core1']}`]) {
		await page.goto(`/kiosk/dashboard/${path}`);
		await shown(page);
		const sections = page.locator('[data-section]');
		for (let n = 0; n < (await sections.count()); n += 1) {
			await sections.nth(n).scrollIntoViewIfNeeded();
			await shown(page);
			const found = await page
				.locator(PRESS)
				.evaluateAll((all) =>
					all.map(
						(e) =>
							`${e.closest('[data-section]')?.getAttribute('data-widget')}: ${e.outerHTML.slice(0, 120)}`
					)
				);
			expect(found).toEqual([]);
		}
		// It belongs to the page and not to a section (E.79).
		await expect(page.getByRole('button', { name: 'Same scale' })).toHaveCount(0);
	}
	await expect(page.locator('.device-header h3')).toHaveText('core1');
});

test('UI-013, E.63 #26: an address with a device that does not exist says so, and not that the page is gone', async ({
	page,
	request
}) => {
	const made = await newDashboard(request, [section('head', 'Head')], 60, 'device');
	const { token } = await newToken(request);
	await setUp(page, token);
	const none = '01900000-0000-7000-8000-000000000000';
	await page.goto(`/kiosk/dashboard/${made.id}?device=${none}`);
	await expect(page.getByRole('heading', { name: 'This device does not exist' })).toBeVisible();
	await expect(page.locator('main')).toContainText(none);
	await expect(page.locator('main')).not.toContainText('deleted');
	await page.goto(`/kiosk/dashboard/${none}`);
	await expect(
		page.getByRole('heading', { name: 'This dashboard no longer exists' })
	).toBeVisible();
});

test('E.63 #3, #6: the cards of pinned interfaces follow the page’s one slider', async ({
	page,
	request
}) => {
	const { interfaces } = fixtures();
	const pinned = [interfaces['core1/Gi0/0/1'], interfaces['core1/Gi0/0/2']];
	const made = await newDashboard(request, [
		section('pinned_interfaces', 'Uplinks', { interfaces: pinned }),
		section('interface_graphs', 'WAN', { which: 'wan', height: 'low' })
	]);
	await adminCsrf(request);
	await signIn(page);
	await page.goto(`/dashboards/${made.id}`);
	const cards = page.locator('.graph-card');
	await expect(cards.locator('canvas')).toHaveCount(2);
	const figures = cards.getByTestId('figures');
	const newest = await figures.allInnerTexts();
	await expect(cards.getByRole('slider')).toHaveCount(0);
	const slider = page.getByRole('slider', { name: 'Read values point by point' });
	await slider.focus();
	for (let n = 0; n < 60; n += 1) await page.keyboard.press('ArrowLeft');
	for (const n of [0, 1]) {
		await expect(figures.nth(n)).not.toHaveText(newest[n] ?? '');
		await expect(figures.nth(n)).toContainText('Errors/s');
	}
	await page.getByRole('button', { name: 'Now', exact: true }).click();
	for (const n of [0, 1]) await expect(figures.nth(n)).toContainText(/Errors \d/);
});
