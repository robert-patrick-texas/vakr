/**
 * The key of a graph from the keyboard: each entry that hides a line is a button (UI-011, 12.8,
 * WEB-T08, WEB-T09, WCAG 2.1.1; Appendix E.72).
 *
 * @packageDocumentation
 */
import AxeBuilder from '@axe-core/playwright';
import type { Locator, Page } from '@playwright/test';
import { makePage, section } from './pages-support.ts';
import { expect, fixtures, picture, settled, signIn, test } from './support.ts';

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

/**
 * The key of a graph.
 *
 * @param page - The page.
 * @param name - The graph's name.
 * @returns The group of its buttons.
 */
function keyOf(page: Page, name: string): Locator {
	return page.getByRole('group', { name: `Lines of ${name}`, exact: true });
}

/**
 * Press Tab until the focus is in a place.
 *
 * @param page - The page.
 * @param place - Where to.
 * @returns How many times it was pressed.
 */
async function tabInto(page: Page, place: Locator): Promise<number> {
	const inside = () => place.evaluate((e) => e.contains(document.activeElement));
	for (let n = 1; n <= 12; n += 1) {
		await page.keyboard.press('Tab');
		if (await inside()) return n;
	}
	throw new Error('Tab never got there');
}

/**
 * Check a page with axe.
 *
 * @param page - The page.
 */
async function expectAccessible(page: Page): Promise<void> {
	const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
	expect(result.violations.map((v) => `${v.id}: ${v.nodes[0]?.target.join(' ')}`)).toEqual([]);
}

test.beforeEach(async ({ page }) => signIn(page));

test('UI-011, E.72: the keyboard hides a line and its peak, and shows them again', async ({
	page
}) => {
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?view=three&range=24h`);
	await settled(page);
	const traffic = page.locator('[data-graph="traffic"]');
	const key = keyOf(page, 'Traffic');
	await expect(key.getByRole('button')).toHaveCount(2); // no button for "Average / peak" or a peak
	const [inbound, outbound] = [
		key.getByRole('button', { name: 'Inbound (east)', exact: true }),
		key.getByRole('button', { name: 'Outbound (east)', exact: true })
	];
	const hidden = traffic.locator('.u-series.u-off');
	await page.getByRole('slider', { name: 'Read values point by point' }).focus();
	await tabInto(page, key);
	await expect(inbound).toBeFocused();
	await expect(inbound).not.toHaveCSS('outline-style', 'none');
	await expect(inbound).toHaveCSS('outline-offset', '-2px'); // outside, the drawing covers it
	await expect(inbound).toHaveAttribute('aria-pressed', 'true');
	const both = await picture(traffic);
	await page.keyboard.press('Space');
	await expect(inbound).toHaveAttribute('aria-pressed', 'false');
	await expect(hidden).toHaveCount(2); // the average, and its peak with it
	await expect(inbound.locator('.u-label')).toHaveCSS('text-decoration-line', 'line-through');
	await expect(inbound).toHaveCSS('opacity', '1');
	await expect(inbound.locator('.u-marker')).toHaveCSS('visibility', 'hidden');
	expect(await picture(traffic)).not.toBe(both);
	await page.keyboard.press('ArrowRight');
	await expect(outbound).toBeFocused();
	await page.keyboard.press('Enter');
	await expect(hidden).toHaveCount(4);
	await expectAccessible(page);
	await page.keyboard.press('Enter');
	await page.keyboard.press('Home');
	await page.keyboard.press('Enter');
	await expect(hidden).toHaveCount(0);
	await expect.poll(() => picture(traffic)).toBe(both);
	// One stop for the key: the next one is the box under the graph.
	await page.keyboard.press('Tab');
	await expect(traffic.getByRole('checkbox').first()).toBeFocused();
});

test('UI-013, 12.8, E.72: a refresh, another theme and another size keep the line and the focus', async ({
	page
}) => {
	await page.clock.install();
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?view=three&range=24h`);
	await settled(page);
	const outbound = keyOf(page, 'Traffic').getByRole('button', { name: 'Outbound (east)' });
	await outbound.focus();
	await page.keyboard.press('Space');
	const kept = async (when: string) => {
		await expect(outbound, when).toHaveAttribute('aria-pressed', 'false');
		await expect(outbound, when).toBeFocused();
	};
	const again = page.waitForResponse(/history\/traffic/);
	await page.clock.fastForward('01:01');
	await again;
	await kept('after a refresh');
	await page.evaluate(() => window.theme.choose('dark'));
	await kept('in another theme');
	await page.setViewportSize({ width: 900, height: 700 });
	await kept('in another size');
	await page.keyboard.press('ArrowLeft');
	await expect(page.getByRole('button', { name: 'Inbound (east)' }).first()).toBeFocused();
});

test('UI-011, E.72: the delay as a line has the switches, and as smoke it has none', async ({
	page
}) => {
	await page.goto(`/devices/${fixtures().devices['core1']}?range=6h`);
	await settled(page);
	const delay = page.locator('[data-graph="delay"]');
	const smoke = delay.locator('.u-legend').first();
	await expect(smoke.getByRole('button')).toHaveCount(0);
	const said = await smoke.innerText();
	await smoke.getByText('Median (east)').click(); // nothing to hide
	await expect(delay.locator('.u-series.u-off')).toHaveCount(0);
	expect(await smoke.innerText()).toBe(said);
	await page.getByRole('button', { name: 'Line', exact: true }).focus();
	await page.keyboard.press('Enter');
	const key = delay.getByRole('group', { name: /^Lines of / });
	await tabInto(page, key);
	const median = key.getByRole('button', { name: 'Median (east)' });
	await expect(median).toBeFocused();
	await page.keyboard.press('ArrowRight');
	await expect(key.getByRole('button', { name: 'Loss (east)' })).toBeFocused();
	await page.keyboard.press('Space');
	await expect(delay.locator('.u-series.u-off')).toHaveCount(1);
	await expectAccessible(page);
});

test('UI-011, E.72: the Health page and the graphs of a custom page have the same key', async ({
	page
}) => {
	await page.goto('/health');
	await settled(page);
	await expect(page.locator('[data-graph="spool"]').getByRole('button').first()).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	const { devices, interfaces } = fixtures();
	const circuits = [interfaces['core1/Gi0/0/1'], interfaces['core1/Gi0/0/2']];
	const made = await makePage(
		page,
		'',
		[
			section('ping_graph', 'Ping'),
			section('bands', 'Bands', { interfaces: circuits }),
			section('interface_graphs', 'Graphs', { which: 'wan' })
		],
		{ about: 'device' }
	);
	await page.goto(`/dashboards/${made.id}?device=${devices['core1']}`);
	await settled(page);
	for (const name of ['Ping', 'Bands', 'Graphs']) {
		const heading = page.getByRole('heading', { name, exact: true });
		const one = page.locator('[data-section]').filter({ has: heading });
		await one.scrollIntoViewIfNeeded();
		const key = one.getByRole('group', { name: /^Lines of / }).first();
		const button = key.getByRole('button').first();
		await button.focus();
		await page.keyboard.press('Space');
		await expect(button, name).toHaveAttribute('aria-pressed', 'false');
	}
	await expectAccessible(page);
});
