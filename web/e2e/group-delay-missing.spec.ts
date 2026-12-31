/**
 * What the section "Delay of a group" does where something is missing: a device that cannot be read, a request
 * that fails, answers that are on their way, an outage of a device that is polled less often, and a part
 * without a device (UI-004, UI-011, UI-013, UI-014, UI-015, ICMP-009, invariants 1 and 2; Appendix E.79).
 *
 * @packageDocumentation
 */
import { inkOf, keyOf, named, REACHABILITY, type Pings } from './group-support.ts';
import { hold, makePage, section, sectionOf } from './pages-support.ts';
import { expect, rewrite, settled, test } from './support.ts';

test('UI-014, invariant 2: telemetry that cannot be read is never a device without an answer', async ({
	page,
	campus
}) => {
	await rewrite(
		page,
		/\/devices\/history\/reachability$/,
		(json: { devices: { available: boolean; reason: string; positions: unknown[] }[] }) => {
			for (const one of json.devices)
				Object.assign(one, { available: false, reason: 'the database is locked', positions: [] });
		}
	);
	const made = await makePage(page, campus.url, [
		section('group_delay', 'Houston', named('hou-rtr-*'))
	]);
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	const one = sectionOf(page, 'Houston');
	await expect(one.locator('[data-state="partial"]')).toContainText('the database is locked');
	await expect(one).not.toContainText(/not measured|no answer/i);
});

test('UI-014, invariant 2: one device of several that cannot be read is named, and the others are drawn', async ({
	page,
	campus
}) => {
	await rewrite(page, REACHABILITY, (json: Pings) => {
		for (const one of json.devices.filter((d) => d.device === 'hou-rtr-02'))
			Object.assign(one, { available: false, reason: 'the database is locked', positions: [] });
	});
	const devices = named('hou-rtr-*', 'hou-core-*');
	const made = await makePage(page, campus.url, [section('group_delay', 'Houston', devices)]);
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	const one = sectionOf(page, 'Houston');
	const note = one.locator('[data-state="partial"]');
	await expect(note).toContainText('hou-rtr-02: Not available: the database is locked.');
	await expect(keyOf(page, 'Houston')).toHaveCount(3);
	await expect(one.getByTestId('ping-words')).toHaveText(
		/^\s*The others answered every poll\.\s*$/
	);
});

test('UI-014, UI-015: a request that fails hides no other device, and leaves no old range on the new axis', async ({
	page,
	campus
}) => {
	let refused = true;
	await page.route('**/devices/history/reachability**', async (route) => {
		const many = new URL(route.request().url()).searchParams.getAll('device').length;
		if (!refused || many === 6) return route.fallback();
		const body = { code: 'validation_error', title: 'Refused', detail: 'refused', status: 400 };
		return route.fulfill({ status: 400, contentType: 'application/problem+json', json: body });
	});
	const made = await makePage(page, campus.url, [
		section('group_delay', 'Access', named('hou-acc-01', 'hou-acc-02', 'hou-acc-03', 'hou-acc-04', 'hou-acc-05', 'hou-acc-06', 'hou-acc-07', 'hou-acc-08')) // prettier-ignore
	]);
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	const one = sectionOf(page, 'Access');
	const note = one.locator('[data-state="partial"]');
	await expect(note).toContainText('hou-acc-07, hou-acc-08: could not be read.');
	await expect(keyOf(page, 'Access')).toHaveCount(6);
	await expect(one).not.toContainText(/not measured/i);
	refused = false;
	await page.getByRole('button', { name: '6h', exact: true }).first().click();
	await expect(keyOf(page, 'Access')).toHaveCount(8);
	await expect(note).toHaveCount(0);
	refused = true;
	await page.getByRole('button', { name: '24h', exact: true }).first().click();
	await expect(note).toContainText('hou-acc-07, hou-acc-08: could not be read.');
	await expect(keyOf(page, 'Access')).toHaveCount(6);
	await expect(one.getByTestId('ping-words')).not.toContainText('hou-acc-07');
});

test('UI-013, E.79 #12: another range leaves a reader at their place far down a page of several groups', async ({
	page,
	campus
}) => {
	const groups = ['hou-acc-0*', 'hou-acc-1*', 'hou-acc-2*', 'hou-rtr-*'];
	const made = await makePage(
		page,
		campus.url,
		groups.map((names, i) => section('group_delay', `Group ${i + 1}`, named(names)))
	);
	await page.setViewportSize({ width: 1400, height: 900 });
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	for (const [i] of groups.entries()) {
		const one = sectionOf(page, `Group ${i + 1}`);
		await one.scrollIntoViewIfNeeded();
		await expect(one.locator('canvas')).toBeVisible();
	}
	await settled(page);
	await page.evaluate(() => scrollTo(0, document.documentElement.scrollHeight));
	const last = page.getByRole('heading', { name: 'Group 4', exact: true });
	const place = () => last.evaluate((e) => e.getBoundingClientRect().top);
	const scrolled = () => page.evaluate(() => scrollY);
	const before = await place();
	expect(await scrolled()).toBeGreaterThan(300);
	await hold(page, '**/devices/history/reachability*', 1_000);
	// A real click would first scroll the page: Playwright brings the bar that sticks to the top into view.
	await page.getByRole('button', { name: '6h', exact: true }).first().dispatchEvent('click');
	await expect(sectionOf(page, 'Group 4').locator('[data-state="loading"]')).toBeVisible();
	expect(await scrolled()).toBeGreaterThan(0);
	expect(Math.abs((await place()) - before)).toBeLessThan(100);
	await settled(page);
	await expect(sectionOf(page, 'Group 4').locator('canvas')).toBeVisible();
	expect(await scrolled()).toBeGreaterThan(0);
	expect(Math.abs((await place()) - before)).toBeLessThan(100);
});

test('E.79, invariant 1: the line of a device that is polled less often stops through its outage', async ({
	page,
	campus
}) => {
	// Each fifth step has a poll of hou-core-02. In the middle of the window six of them gave no answer.
	await rewrite(page, REACHABILITY, (json: Pings) => {
		for (const { device, positions } of json.devices)
			for (const p of positions) {
				p.probes = [];
				const slow = device === 'hou-core-02';
				const steps = p.loss.points.length;
				for (const s of [p.median, p.loss]) {
					if (slow) s.points = s.points.filter((_x, i) => i % 5 === 0);
					s.points.forEach((x, i, all) => {
						const down = slow && Math.abs(i / all.length - 0.5) < 0.25;
						x.value = s === p.loss ? (down ? 100 : 0) : down ? null : slow ? 3000 : 1000;
					});
				}
				expect(steps).toBeGreaterThan(20);
			}
	});
	const made = await makePage(page, campus.url, [
		section('group_delay', 'Core', named('hou-core-*'))
	]);
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	await expect(keyOf(page, 'Core')).toHaveCount(2);
	await settled(page);
	await expect.poll(() => inkOf(page, 1, [0, 0.2])).toBeGreaterThan(50);
	expect(await inkOf(page, 1, [0.35, 0.65])).toBe(0);
	expect(await inkOf(page, 0, [0.35, 0.65])).toBeGreaterThan(50);
});

test('UI-004, E.79: a group that got smaller keeps the way back from its last part', async ({
	page,
	campus
}) => {
	await rewrite(page, /\/sections\/0$/, (json: { selection: object }) =>
		Object.assign(json.selection, { devices: [], total: 8, more: 0 })
	);
	const made = await makePage(page, campus.url, [
		section('group_delay', 'Access', named('hou-acc-*'))
	]);
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	const one = sectionOf(page, 'Access');
	await one.getByRole('button', { name: 'Next' }).click();
	await expect(one).toContainText('No device in this part.');
	await expect(one.getByTestId('section-pager')).toContainText('None of 8 devices');
	await one.getByRole('button', { name: 'Previous' }).click();
	await expect(keyOf(page, 'Access')).toHaveCount(8);
});

test('E.79 #6: the key has the whole time of an outage in a past window of several days', async ({
	page,
	campus
}) => {
	await rewrite(page, REACHABILITY, (json: Pings) => {
		for (const p of json.devices.flatMap((d) => d.positions)) {
			p.median.points.forEach((x) => (x.value = null));
			p.loss.points.forEach((x) => (x.value = 100));
		}
	});
	const devices = { ...named('hou-acc-28', 'hou-acc-29'), width: 'half' };
	const made = await makePage(page, campus.url, [section('group_delay', 'Past', devices)]);
	await page.setViewportSize({ width: 1400, height: 900 });
	const ago = (hours: number) => new Date(Date.now() - hours * 3_600_000).toISOString();
	const range = new URLSearchParams({ start: ago(78), end: ago(26) });
	await page.goto(`${campus.url}/dashboards/${made.id}?${range}`);
	const key = keyOf(page, 'Past');
	await expect(key.first()).toHaveText(/no answer \d\d-\d\d \d\d:\d\d to /);
	expect(await key.evaluateAll((all) => all.filter((e) => e.scrollWidth > e.clientWidth))).toEqual(
		[]
	);
});
