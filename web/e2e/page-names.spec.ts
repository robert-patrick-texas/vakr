/**
 * A custom page and its plots write names of real length by the rule of the lists: without the domain that all
 * of them share, never cut at the letters that tell two apart, and whole in the title and for a screen reader
 * (UI-011, UI-013; Appendix E.62 #14, #29, E.63 #16).
 *
 * @packageDocumentation
 */
import { makePage, section, sectionOf } from './pages-support.ts';
import { DOMAIN, realName, realNames, seen } from './real-names.ts';
import { expect, settled, test } from './support.ts';

const LOOKS = ['radar', 'map', 'usual', 'delay_loss', 'bars', 'columns', 'dots', 'strips'];

test('UI-011, E.62 #14, E.63 #16: no section and no plot writes the shared domain, on the page and the wall', async ({
	page,
	campus
}) => {
	test.slow();
	const { interfaces } = campus.fixtures;
	const ports = [interfaces['core1/Gi0/0/1'], interfaces['core1/Gi0/0/3']];
	const made = await makePage(page, campus.url, [
		...LOOKS.map((look) => section('devices', look, { look, width: 'half' })),
		section('site_graphs', 'Sites', { look: 'ping_wan', height: 'low' }),
		section('interface_graphs', 'Graphs', { which: 'chosen', interfaces: ports, height: 'low' }),
		section('bands', 'Bands', { interfaces: ports, height: 'low' }),
		section('wan_circuits', 'WAN'),
		section('attention', 'Trouble', { look: 'list' })
	]);
	await realNames(page);
	await page.setViewportSize({ width: 1265, height: 9000 });
	for (const path of ['dashboards', 'kiosk/dashboard']) {
		await page.goto(`${campus.url}/${path}/${made.id}`);
		await settled(page);
		await expect(sectionOf(page, 'dots').locator('[data-mark]').first()).toBeVisible();
		await expect(sectionOf(page, 'Sites').locator('canvas').first()).toBeVisible();
		await expect
			.poll(async () => (await seen(page.locator('[data-section]'))).join(' '))
			.toContain('hou-dc1-core-rtr-01');
		const texts = await seen(page.locator('[data-section]'));
		expect(texts.filter((t) => t.includes('example.com'))).toEqual([]);
	}
});

test('UI-011, E.63 #16, #20: a name in a plot tells its device from the others, and its link has all of it', async ({
	page,
	campus
}) => {
	const devices = ['access2', 'access10', 'branch3', 'branch7', 'branch9', 'core1', 'dist1'].map(
		(name) => ({ by: 'device', id: campus.fixtures.devices[name] })
	);
	const made = await makePage(page, campus.url, [
		section('devices', 'dots', { look: 'dots', width: 'half', devices }),
		section('devices', 'bars', { look: 'bars', width: 'half', devices }),
		section('devices', 'columns', { look: 'columns', devices })
	]);
	await realNames(page);
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	for (const look of ['dots', 'bars', 'columns']) {
		const one = sectionOf(page, look);
		await one.scrollIntoViewIfNeeded();
		await expect(one.locator('[data-mark]').first()).toBeVisible();
		// Each of them ends with its own number, which is all that some of them differ in.
		const names = await one.locator('svg[role="group"] text').allTextContents();
		const own = names.map((n) => n.trim()).filter((n) => n.includes('hou-'));
		expect(own.length, look).toBeGreaterThanOrEqual(5);
		expect(new Set(own).size, look).toBe(own.length);
		expect(own.filter((n) => !/-\d\d$/.test(n)), look).toEqual([]); // prettier-ignore
	}
	const whole = realName('access10');
	expect(whole).toContain(DOMAIN);
	await expect(sectionOf(page, 'dots').locator('.name-link title', { hasText: whole })).toHaveCount(
		1
	);
	await expect(
		sectionOf(page, 'bars').getByRole('link', { name: new RegExp(`^${whole}`) })
	).toHaveCount(1);
});
