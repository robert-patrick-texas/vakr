/**
 * The graphs of circuits on a custom page: packets and states beside the traffic, stacked bands, their
 * volume, the counts of a choice, and what stays during a refresh (UI-002, UI-010, UI-013, RATE-004; Appendix E.63
 * #1, #7, #8, #23, #24, #29).
 *
 * @packageDocumentation
 */
import { makePage, section, sectionOf } from './pages-support.ts';
import { expect, rewrite, settled, test } from './support.ts';

test('UI-002, E.63 #7, #29: packets and states stand on the time axis of the traffic, with one mark', async ({
	page,
	campus
}) => {
	const { interfaces, devices } = campus.fixtures;
	const chosen = { which: 'chosen', interfaces: [interfaces['core1/Gi0/0/1']], height: 'low' };
	const looks = ['traffic', 'packets', 'state'];
	const made = await makePage(
		page,
		campus.url,
		looks.map((look) => section('interface_graphs', look, { look, ...chosen }))
	);
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	for (const look of looks) {
		const one = sectionOf(page, look);
		await one.scrollIntoViewIfNeeded();
		await expect(one.locator(`[data-graph="${look}"] canvas`).first()).toBeVisible();
	}
	const plots = await page.locator('.u-over, .frame .over').evaluateAll((all) =>
		all.map((e) => {
			const { left, right } = e.getBoundingClientRect();
			return [Math.round(left), Math.round(right)];
		})
	);
	expect(plots).toHaveLength(3);
	expect(new Set(plots.map(String)).size).toBe(1);
	const slider = page.getByRole('slider', { name: 'Read values point by point' });
	await slider.focus();
	for (let n = 0; n < 5; n += 1) await page.keyboard.press('ArrowLeft');
	await expect(slider).toHaveAttribute(
		'aria-valuetext',
		/Traffic: .*Packets: .*State: admin up, oper \w+ since/
	);
	const marks = await page
		.locator('.u-cursor-x, .frame .over line')
		.evaluateAll((all) => all.map((e) => Math.round(e.getBoundingClientRect().left)));
	expect(marks).toHaveLength(3);
	expect(Math.max(...marks) - Math.min(...marks)).toBeLessThanOrEqual(1);
	// A page for any device takes them too, for the interfaces of its device.
	const any = await makePage(page, campus.url, [section('interface_graphs', 'States', { look: 'state', which: 'wan' })], { about: 'device' }); // prettier-ignore
	await page.goto(`${campus.url}/dashboards/${any.id}?device=${devices['core1']}`);
	await expect(page.locator('[data-graph="state"] canvas')).toHaveCount(2);
});

test('RATE-004, E.63 #23, #24: the sum has a colour of its own, and says "at least" when it lacks a part', async ({
	page,
	campus
}) => {
	const { interfaces } = campus.fixtures;
	const ports = ['core1/Gi0/0/1', 'core1/Gi0/0/2', 'hou-rtr-01/Gi0/0/0', 'hou-rtr-02/Gi0/0/0'];
	let missing = 0;
	await rewrite(
		page,
		/\/history\/volume$/,
		(json: { interfaces: { positions: Record<string, { unmeasured_minutes: number }>[] }[] }) => {
			json.interfaces.forEach((one, n) => {
				for (const p of one.positions)
					for (const way of ['inbound', 'outbound'])
						if (p[way]) p[way].unmeasured_minutes = n < 2 ? missing : 0;
			});
		}
	);
	const made = await makePage(page, campus.url, [
		section('bands', 'Bands', { look: 'together', interfaces: ports.map((p) => interfaces[p]) })
	]);
	const at = `${campus.url}/dashboards/${made.id}`;
	await page.goto(at);
	const total = page.getByTestId('volume').locator('tfoot th');
	await expect(total).toHaveText('All 4');
	const colours = () =>
		page
			.locator('.u-legend .u-series:not(.u-spare) .u-marker')
			.evaluateAll((all) => all.map((m) => getComputedStyle(m).backgroundColor));
	// Four circuits and their sum: the graph may come after the table.
	await expect.poll(async () => (await colours()).length).toBe(5);
	expect(new Set(await colours()).size).toBe(5);
	missing = 23 * 60;
	await page.goto(at);
	await expect(total).toHaveText('All 4, at least');
});

test('UI-008, E.63 #1: counts of some devices do not lead to the list of all of them', async ({
	page,
	campus
}) => {
	const devices = [{ by: 'pattern', text: 'hou-*', without: false }];
	const made = await makePage(page, campus.url, [
		section('counts', 'Houston', { devices }),
		section('counts', 'Everything')
	]);
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	await expect(
		sectionOf(page, 'Everything').getByRole('link', { name: /^Attention/ })
	).toBeVisible();
	await expect(sectionOf(page, 'Houston')).toContainText(/Attention: \d+/);
	await expect(sectionOf(page, 'Houston').getByRole('link')).toHaveCount(0);
});

/**
 * A section of each sort that reads for itself.
 *
 * @param first - An interface.
 * @param second - Another one.
 * @returns The sections.
 */
const reading = (first?: string, second?: string) => [
	section('devices', 'Radar', { look: 'radar', height: 'low' }),
	section('devices', 'Strips', { look: 'strips' }),
	section('bands', 'Bands', { interfaces: [first] }),
	section('combined', 'Combined', { look: 'traffic', interfaces: [first, second] })
];

test('UI-013, E.63 #8: a refresh keeps the marks, the strips and the bands until the new ones are there', async ({
	page,
	campus
}) => {
	test.slow();
	const { interfaces } = campus.fixtures;
	const circuits = reading(interfaces['core1/Gi0/0/1'], interfaces['core1/Gi0/0/2']);
	const made = await makePage(page, campus.url, circuits, { refresh_s: 15 });
	let held = false;
	let views = 0;
	await page.route(/\/view/, async (route) => {
		const response = await route.fetch();
		const json = (await response.json()) as { generated_at: string };
		json.generated_at = new Date(Date.parse(json.generated_at) + views * 120_000).toISOString();
		views += 1;
		await route.fulfill({ response, json });
	});
	const waiting: string[] = [];
	await page.route(/\/api\/v1\/(latency|(devices|interfaces)\/history\/)/, async (route) => {
		if (held) waiting.push(route.request().url());
		while (held) await new Promise((done) => setTimeout(done, 50));
		await route.continue().catch(() => undefined);
	});
	await page.clock.install();
	await page.setViewportSize({ width: 1400, height: 3200 });
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	const shown = {
		Radar: sectionOf(page, 'Radar').locator('[data-mark="hou-rtr-02"]').first(),
		Strips: sectionOf(page, 'Strips').locator('svg[role="img"]').first(),
		Bands: sectionOf(page, 'Bands').locator('canvas').first(),
		Combined: sectionOf(page, 'Combined').locator('canvas').first()
	};
	for (const one of Object.values(shown)) await expect(one).toBeVisible();
	await settled(page);
	held = true;
	await page.clock.runFor('00:16');
	await expect.poll(() => waiting.length).toBeGreaterThan(0);
	for (const [name, one] of Object.entries(shown)) await expect(one, name).toBeVisible();
	await expect(page.locator('[data-section] [data-state="loading"]')).toHaveCount(0);
	held = false;
	for (const one of Object.values(shown)) await expect(one).toBeVisible();
});
