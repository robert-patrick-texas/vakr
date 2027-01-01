/**
 * Custom pages for everybody: axe on every kind of plot and graph and on the editor, in every
 * theme, and both laptops without a sideways scroll (WEB-T08, WEB-T09, WEB-T12, UI-011, E.58 #1;
 * Appendix E.63 #5, #19, #20).
 *
 * @packageDocumentation
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { LAPTOPS, sideways } from './laptop-support.ts';
import { makePage, section, type Body } from './pages-support.ts';
import type { Server } from './servers.ts';
import { expect, settled, test } from './support.ts';

// Each test makes its own pages, so the three spread over the workers (E.94).
test.describe.configure({ mode: 'parallel' });

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
const THEMES = [
	...(['light', 'dark', 'lightcb', 'darkcb'] as const),
	...(['america', 'energy', 'federal', 'military', 'texas'] as const)
];
/** What reads the colours and the sizes of a theme; the other rules run once. */
const COLOURS = ['color-contrast', 'link-in-text-block', 'target-size'];
const LOOKS = [
	'radar',
	'usual',
	'delay_loss',
	'map',
	'bars',
	'columns',
	'dots',
	'squares',
	'strips'
];

/**
 * Every plot, at half the width where a person would put it.
 *
 * @returns The sections.
 */
const plots = (): Body[] =>
	LOOKS.map((look) =>
		section('devices', look, {
			look,
			width: ['map', 'columns'].includes(look) ? 'full' : 'half',
			height: 'low'
		})
	);

/**
 * The graphs over time, and the tables at half the width.
 *
 * @param campus - The server.
 * @returns The sections.
 */
function graphs(campus: Server): Body[] {
	const { fixtures: fx } = campus;
	const half = { width: 'half', height: 'low' };
	const circuits = [fx.interfaces['core1/Gi0/0/1'], fx.interfaces['core1/Gi0/0/2']];
	return [
		section('site_graphs', 'Sites', { look: 'ping_wan', height: 'low' }),
		section('bands', 'Bands', { look: 'three', interfaces: circuits, height: 'low' }),
		section('combined', 'Combined', { look: 'all', interfaces: circuits, height: 'low' }),
		section('interface_table', 'Interfaces', { ...half, which: 'watched' }),
		section('wan_circuits', 'WAN', half),
		section('attention', 'Attention', half),
		section('attention', 'Each device', { ...half, look: 'list' }),
		section('high_priority', 'High', half),
		section('pinned_interfaces', 'Pinned', { ...half, interfaces: circuits }),
		section('device_selection', 'Devices', {
			...half,
			criteria: { region_id: fx.regions['Central'] }
		}),
		section('interface_selection', 'By filters', { ...half, criteria: { wan_only: true } }),
		section('health', 'Health', half),
		section('note', 'Note', { ...half, text: 'Call first.' }),
		section('counts', 'Counts', half)
	];
}

/**
 * Bring each section into sight, so that each graph is drawn once.
 *
 * @param page - The open page.
 */
async function walk(page: Page): Promise<void> {
	await settled(page);
	for (const one of await page.locator('[data-section]').all()) await one.scrollIntoViewIfNeeded();
	await settled(page);
}

/**
 * Check the open page: all rules once, and those on colours and sizes in each theme.
 *
 * @param page - The page.
 * @param name - What to call it in a message.
 * @returns One line for each fault.
 */
async function faults(page: Page, name: string): Promise<string[]> {
	const found: string[] = [];
	// At the top the bar with the slider covers nothing.
	await page.evaluate(() => window.scrollTo(0, 0));
	await settled(page);
	const scan = async (theme: string, builder: AxeBuilder) => {
		const { violations } = await builder.analyze();
		found.push(...violations.map((v) => `${name} in ${theme}: ${v.id}: ${v.nodes[0]?.target}`));
	};
	await scan('its first theme', new AxeBuilder({ page }).withTags(TAGS));
	for (const theme of THEMES) {
		await page.evaluate((id) => window.theme.choose(id), theme);
		await scan(theme, new AxeBuilder({ page }).setLegacyMode().withRules(COLOURS));
	}
	return found;
}

test('WEB-T08, WEB-T12: axe finds no WCAG A/AA violation in the plots, in every theme', async ({
	page,
	campus
}) => {
	test.slow();
	await page.emulateMedia({ reducedMotion: 'reduce' });
	const made = await makePage(page, campus.url, plots());
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	await walk(page);
	for (const table of await page.getByTestId('plot-table').locator('summary').all())
		await table.click();
	expect(await faults(page, 'the plots')).toEqual([]);
});

test('WEB-T08, WEB-T12: axe finds no WCAG A/AA violation in the graphs and the editor, in every theme', async ({
	page,
	campus
}) => {
	test.slow();
	await page.emulateMedia({ reducedMotion: 'reduce' });
	const made = await makePage(page, campus.url, graphs(campus));
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	await walk(page);
	expect(await faults(page, 'the graphs')).toEqual([]);
	await page.goto(`${campus.url}/dashboards/${made.id}/edit`);
	await walk(page);
	// The bar at the foot covers a part of what is under it, which a person scrolls free. It stands
	// at the end of the page here, so no link is measured with half its height.
	await page.getByRole('button', { name: 'Save', exact: true }).evaluate((button) => {
		const bar = button.closest<HTMLElement>('.bar');
		if (!bar) throw new Error('no bar at the foot');
		bar.style.position = 'static';
	});
	await page.getByRole('combobox', { name: 'Add devices' }).first().focus();
	await expect(page.getByRole('listbox', { name: 'Add devices' }).first()).toBeVisible();
	expect(await faults(page, 'the editor')).toEqual([]);
});

test('UI-011, E.58 #1, E.63 #5: a custom page and its editor fit both laptops', async ({
	page,
	campus
}) => {
	test.slow();
	const one = await makePage(page, campus.url, plots());
	const two = await makePage(page, campus.url, graphs(campus));
	const device = await makePage(page, campus.url, [
		...['head', 'key_figures', 'ping_graph', 'delay_graph', 'graph_numbers', 'facts', 'hardware'].map((k) => section(k, k)),
		section('interface_table', 'All', { which: 'all' })
	], { about: 'device' }); // prettier-ignore
	const at = `?device=${campus.fixtures.devices['core1']}`;
	const paths = [
		'/dashboards',
		`/dashboards/${one.id}`,
		`/dashboards/${two.id}`,
		`/dashboards/${two.id}/edit`,
		`/dashboards/${device.id}${at}`,
		`/dashboards/${device.id}/edit${at}`
	];
	for (const window of LAPTOPS) {
		await page.setViewportSize(window);
		for (const path of paths) {
			await page.goto(`${campus.url}${path}`);
			await walk(page);
			expect(await sideways(page), `${path} at ${window.width}`).toEqual([]);
		}
		// The first section starts high enough for a whole graph in the first window.
		await page.goto(`${campus.url}/dashboards/${two.id}`);
		await expect(page.locator('[data-graph="ping"] canvas').first()).toBeVisible();
		const box = await page.locator('[data-graph="use"]').first().boundingBox();
		expect((box?.y ?? 0) + (box?.height ?? 0), 'the ping and the use of a site').toBeLessThan(640);
	}
});
