/**
 * The two examples of combined graphs from end to end, on the server's own answers (UI-004, UI-010, UI-011,
 * RATE-004, SNMP-006, SEC-006; Appendix E.78 to E.82): four internet circuits of which one was down while the
 * others carried its traffic, and four east routers beside four west routers. The seed is `tests/e2e/groups.py`.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { circuitsOf, example } from './examples-support.ts';
import { keepNumbers, numbersOn } from './group-support.ts';
import { setUp, shown, unique } from './kiosk-support.ts';
import { makePage, section, sectionOf } from './pages-support.ts';
import { expect, settled, test } from './support.ts';

const CIRCUITS = ['east-rtr-01', 'east-rtr-02', 'west-rtr-01', 'west-rtr-02'];
const EAST = ['east-rtr-01', 'east-rtr-02', 'east-rtr-03', 'east-rtr-04'];
const RATE = String.raw`[\d.]+ [GMk]?bit\/s`;

const tick = (page: Page, name: string) => page.getByLabel(`Select ${name}`, { exact: true });
const figure = (page: Page, name: string) =>
	page.getByTestId('sum-figures').locator(`[data-figure="${name}"]`);
const slider = (page: Page) => page.getByRole('slider', { name: 'Read values point by point' });

/**
 * Read a rate from words of the page.
 *
 * @param words - Such as `Inbound at least 1.20 Gbit/s (3 of 4)`.
 * @returns Bits per second.
 */
function rateIn(words: string): number {
	const [, value = '', prefix = ''] = /([\d.]+) ([GMk]?)bit\/s/.exec(words) ?? [];
	return Number(value) * ({ G: 1e9, M: 1e6, k: 1e3 }[prefix] ?? 1);
}

/**
 * Move the page's mark back into the time at which a circuit was down.
 *
 * @param page - The page, with the slider in focus.
 * @returns What the slider says there.
 */
async function wordsInOutage(page: Page): Promise<string> {
	const said = async () => (await slider(page).getAttribute('aria-valuetext')) ?? '';
	for (let n = 0; n < 60 && !(await said()).includes('at least'); n += 1)
		await page.keyboard.press('ArrowLeft');
	for (let n = 0; n < 5; n += 1) await page.keyboard.press('ArrowLeft'); // past the edge of it
	return said();
}

test('four internet circuits from the list to a saved page: one was down, and the sum goes on as "at least"', async ({
	page,
	groups
}) => {
	const { url } = groups;
	await makePage(page, url, []);
	await page.goto(`${url}/interfaces?search=internet`);
	await settled(page);
	for (const name of CIRCUITS) await tick(page, `${name} Gi0/0/0`).check();
	await page.getByRole('link', { name: 'Graph together', exact: true }).click();
	await expect(page.locator('h1')).toHaveText('Interfaces together');
	await page.getByRole('button', { name: '6h', exact: true }).click();

	// All four carry traffic now. The line says who was missing, when, and why; it is no 0 and no gap.
	await expect(figure(page, 'In')).toContainText(new RegExp(RATE));
	await expect(figure(page, 'In')).not.toContainText('at least');
	const whose = page.getByTestId('whose-gaps');
	await expect(whose).toContainText('Hatched: not all were measured');
	await expect(whose).toContainText(
		/ACME ACME-8003 [^;]*was down (\d\d-\d\d )?\d\d:\d\d to (\d\d-\d\d )?\d\d:\d\d/
	);
	await expect(whose).not.toContainText(/ACME-8001 was down/);
	const strip = page.locator(`[data-port-state="${circuitsOf(groups)[2]}"]`);
	await page.getByTestId('volume').scrollIntoViewIfNeeded();
	await page.mouse.wheel(0, 2000); // the strips are read when they come into sight
	await expect(strip).toContainText(/down (\d\d-\d\d )?\d\d:\d\d to /);

	// In the outage, 85 minutes back: three of four, with the traffic of all.
	const now = rateIn((await figure(page, 'In').textContent()) ?? '');
	await slider(page).focus();
	const said = await wordsInOutage(page);
	expect(said).toMatch(new RegExp(String.raw`at least ${RATE} \(3 of 4\)`));
	const then = rateIn(/at least .*?bit\/s/.exec(said)?.[0] ?? '');
	expect(then / now).toBeGreaterThan(0.6);
	expect(then / now).toBeLessThan(1.4);
	for (const graph of ['traffic', 'use', 'errors', 'packets'])
		await expect(page.locator(`[data-graph="${graph}"] canvas`).first(), graph).toBeVisible();

	// Without the circuit that was down nothing is missing but the time at which nobody was measured.
	await page.getByRole('checkbox', { name: 'ACME ACME-8003 in the sum' }).uncheck();
	await expect(whose).not.toContainText('ACME-8003');
	await page.getByRole('checkbox', { name: 'ACME ACME-8003 in the sum' }).check();

	await page.getByRole('link', { name: 'Save as page' }).click();
	const name = unique('internet');
	await page.getByLabel('Name', { exact: true }).fill(name);
	await page.getByRole('button', { name: 'Save', exact: true }).click();
	await expect(page.locator('h1')).toHaveText(name);
	await expect(page.getByTestId('whose-gaps')).toContainText(/ACME-8003 [^;]*was down/);
});

test('four east routers from the list, then beside four west routers on one page', async ({
	page,
	groups
}) => {
	const { url } = groups;
	const made = await makePage(page, url, example(circuitsOf(groups)));
	await page.goto(`${url}/devices?search=east-rtr`);
	await settled(page);
	for (const name of EAST) await tick(page, name).check();
	await page.getByRole('link', { name: 'Graph together', exact: true }).click();
	await expect(page.locator('h1')).toHaveText('Devices together');
	const key = (within: ReturnType<typeof sectionOf>) =>
		within.locator('.u-legend .u-series:not(.u-quiet)');
	await expect(key(sectionOf(page, 'Delay of a group'))).toHaveCount(4);

	await page.goto(`${url}/dashboards/${made.id}?range=6h`);
	const [east, west] = [sectionOf(page, 'East'), sectionOf(page, 'West')];
	for (const side of [east, west]) {
		await expect(side.locator('canvas')).toHaveCount(1);
		await expect(key(side)).toHaveCount(4);
		await expect(side.locator('[data-track="ping"]')).toHaveCount(4);
	}
	const [left, right] = [await east.boundingBox(), await west.boundingBox()];
	expect(left?.y, 'side by side').toBe(right?.y);
	expect((left?.x ?? 0) + (left?.width ?? 0)).toBeLessThanOrEqual(right?.x ?? 0);
	// One of the west does not answer: its line stops, and the words say since when.
	await expect(key(west).filter({ hasText: 'west-rtr-03' })).toHaveText(/no answer since/);
	await expect(key(east).filter({ hasText: 'no answer' })).toHaveCount(0);
	// One height for both, so that one delay stands at one height on the same scale.
	const tops = await page.locator('[data-graph="group-delay"] .u-over').evaluateAll((all) => all.map((e) => Math.round(e.getBoundingClientRect().top))); // prettier-ignore
	expect(new Set(tops).size, tops.join()).toBe(1);
	await page.getByRole('button', { name: 'Same scale' }).click();
	await expect(page.getByRole('button', { name: 'Same scale' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	await expect(sectionOf(page, 'Internet').locator('[data-graph="traffic"] canvas')).toBeVisible();
});

test('UI-011, UI-013, E.79 #6, #13: on a wall display nothing in the key of eight routers is cut, and each line has its number', async ({
	page,
	groups
}) => {
	const { url } = groups;
	const devices = ['east', 'west'].map((side) => ({ by: 'pattern', text: `${side}-rtr-*`, without: false })); // prettier-ignore
	const made = await makePage(page, url, [section('group_delay', 'All routers', { devices })]);
	const answer = await page.request.post(`${url}/api/v1/kiosk-tokens`, {
		data: { label: unique('wall') },
		headers: made.csrf
	});
	const { token } = (await answer.json()) as { token: string };
	await keepNumbers(page);
	await page.context().clearCookies();
	await setUp(page, token, url);
	const key = sectionOf(page, 'All routers').locator('.u-legend .u-series:not(.u-quiet)');
	for (const width of [1920, 2560]) {
		await page.setViewportSize({ width, height: 1080 });
		await page.goto(`${url}/kiosk/dashboard/${made.id}`);
		await shown(page);
		await expect(key).toHaveCount(8);
		await expect(key.filter({ hasText: 'west-rtr-03' })).toHaveText(/no answer since/);
		const cut = await key.evaluateAll((all) => all.filter((e) => e.scrollWidth > e.clientWidth).map((e) => e.textContent)); // prettier-ignore
		expect(cut, `${width}`).toEqual([]);
		// Nobody can point at a name here, so the number tells the lines apart, in the letters of the key.
		await expect(key.locator('.line-number')).toHaveText([...'12345678']);
		const on = Object.values(await numbersOn(page, 'All routers'));
		expect(on).toHaveLength(8);
		const letters = await key.first().evaluate((e) => parseFloat(getComputedStyle(e).fontSize));
		for (const { size } of on) expect(Math.abs(size - letters)).toBeLessThan(1);
	}
});
