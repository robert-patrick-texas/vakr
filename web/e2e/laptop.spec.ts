/**
 * Every page fits a laptop (UI-011, E.58 #1). Rule A: at 1351 and 1265 px nothing scrolls sideways,
 * neither the page nor a box in it. Rule B: what a person came for stands in the first window,
 * which is 640 px high.
 *
 * `PAGES` names each page. A page is checked twice: with every collector well, and as the seed is,
 * with a silent collector and its notice. A device that is down is a page of its own. Each list is
 * a page for each state of its ports, with device names of 45 characters and the widest values
 * (`wide-rows.ts`). `laptop-lists.spec.ts` has the lists' other rules, and `wall-lists.spec.ts` the
 * walls.
 *
 * To add a page, add its line. `scrolls` lists a box that may still scroll, with the reason
 * beside it; an empty list is the aim.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { newDashboard } from './dashboards-support.ts';
import {
	LAPTOPS,
	allCollectorsWell,
	downWithLongAlias,
	expectBand,
	longFacts,
	oldReadings,
	sideways,
	twoCollectors,
	type Band
} from './laptop-support.ts';
import { expect, fixtures, settled, signIn, test } from './support.ts';
import { LONG, WORDS, listWidgets, longNames } from './wide-rows.ts';

// Each test opens its own page and changes nothing that another one reads, so the 90 tests spread
// over the workers. In order, on one worker, this file alone set the length of a run (E.94).
test.describe.configure({ mode: 'parallel' });

interface LaptopPage {
	name: string;
	path: () => string;
	/** Changes the answers before the page opens. */
	before?: (page: Page) => Promise<void>;
	/** Rule B, with every collector well. */
	bands?: Band[];
	/** Rule B with the notice of a silent collector above the page; `bands` when left out. */
	noticeBands?: Band[];
	/** Boxes that may still scroll sideways. */
	scrolls?: string[];
	/** Opens more of the page before it is checked, or checks more. */
	then?: (page: Page) => Promise<void>;
}

/**
 * Check that the keys of the errors and of the drops have their second line, where the page is narrow: only
 * then do the graphs below it say anything.
 *
 * @param page - The open page.
 */
async function secondLines(page: Page): Promise<void> {
	const keys = page.locator('[data-graph="errors"] .u-legend');
	await expect(keys).toHaveCount(2);
	await expect(keys.first()).toContainText(' at ');
	if ((page.viewportSize()?.width ?? 0) > 1300) return;
	await expect
		.poll(async () => (await keys.first().boundingBox())?.height ?? 0)
		.toBeGreaterThan(30);
}

const at = (testid: string) => (page: Page) => page.getByTestId(testid);
const graph = (name: string) => (page: Page) => page.locator(`[data-graph="${name}"] .canvas`);
/** The delay graph with its heading: the two heights are the owner's (E.58 #2). */
const DELAY: Band = {
	what: 'the delay graph',
	find: (page) => page.locator('[data-graph="delay"]'),
	startsBy: 340,
	to: 600
};
/** The words that a person needs first of a device that is down (E.58 #7). */
const SINCE: Band = {
	what: 'since when it is down',
	find: at('status-since'),
	to: 160,
	whole: true
};
/** Each list, and the address that shows it. */
const LISTS = [
	['the devices', '/devices'],
	['the devices with their hardware', '/devices?columns=hardware'],
	['the interfaces in two lines', '/interfaces?view=two'],
	['the interfaces in one line', '/interfaces?view=one'],
	['the WAN circuits', '/wan'],
	['the High-priority interfaces', '/high-priority']
] as const;

/**
 * Check that the long names are on the page, each of them whole (E.59 #4).
 *
 * @param page - The open page.
 */
async function wholeNames(page: Page): Promise<void> {
	await expect(page.getByRole('link', { name: LONG }).first()).toBeVisible();
	const cut = await page
		.locator('.device a')
		.evaluateAll((all) => all.filter((a) => a.scrollWidth > a.clientWidth).length);
	expect(cut, 'names that are cut off').toBe(0);
}

/**
 * Show every interface of a device, and then the same ones to arrange.
 *
 * @param page - The open page of a device.
 */
async function everyInterface(page: Page): Promise<void> {
	await page.getByRole('button', { name: 'Show other interfaces' }).click();
	await expect(page.getByRole('link', { name: 'Gi1/0/9', exact: true })).toBeVisible();
	await settled(page);
	expect(await sideways(page)).toEqual([]);
	await page.getByRole('button', { name: 'Arrange', exact: true }).click();
	await expect(page.locator('[data-testid="arrange"] tbody tr').nth(20)).toBeVisible();
}

let board = '';
/** The pages with lists, for each state of a port: each word has its own width (E.59 #6). */
const WIDE: LaptopPage[] = WORDS.flatMap((word) => [
	...LISTS.map(([name, path]) => ({
		name: `${name}, with ports that are ${word}`,
		path: () => path,
		before: (page: Page) => longNames(page, word),
		then: wholeNames
	})),
	{
		name: `the overview, with ports that are ${word}`,
		path: () => '/',
		before: (page: Page) => longNames(page, word)
	},
	{
		name: `a site, with ports that are ${word}`,
		path: () => `/sites/${fixtures().sites['Dallas DC1']}`,
		before: (page: Page) => longNames(page, word)
	},
	{
		name: `a dashboard, with ports that are ${word}`,
		path: () => `/dashboards/${board}`,
		before: async (page: Page) => {
			board = (await newDashboard(page.request, listWidgets())).id;
			await longNames(page, word);
		}
	},
	{
		name: `every interface of a device, with ports that are ${word}`,
		path: () => `/devices/${fixtures().devices['core1']}`,
		before: (page: Page) => longNames(page, word),
		then: everyInterface
	}
]);

const PAGES: LaptopPage[] = [
	// One device and one interface.
	{
		name: 'a device',
		path: () => `/devices/${fixtures().devices['core1']}`,
		bands: [DELAY]
	},
	{
		name: 'a device with two collectors',
		path: () => `/devices/${fixtures().devices['core1']}?range=6h`,
		before: twoCollectors,
		bands: [DELAY]
	},
	{
		name: 'a device that is down',
		path: () => `/devices/${fixtures().devices['branch3']}`,
		bands: [SINCE, DELAY]
	},
	{
		name: 'a device that is down, with two collectors',
		path: () => `/devices/${fixtures().devices['branch3']}`,
		before: twoCollectors,
		bands: [DELAY]
	},
	{
		name: 'a device that is down, with two collectors and long facts',
		path: () => `/devices/${fixtures().devices['branch3']}`,
		before: async (page) => {
			await twoCollectors(page);
			await longFacts(page);
		},
		bands: [SINCE, DELAY]
	},
	{
		name: 'a device with old evidence',
		path: () => `/devices/${fixtures().devices['branch9']}`,
		bands: [DELAY]
	},
	{
		name: 'a device with old evidence, two collectors and long facts',
		path: () => `/devices/${fixtures().devices['branch9']}`,
		before: async (page) => {
			await twoCollectors(page);
			await longFacts(page);
		},
		bands: [DELAY]
	},
	{
		name: 'an interface with three graphs',
		path: () => `/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?view=three`,
		bands: [
			{ what: 'the traffic graph', find: graph('traffic'), startsBy: 300 },
			{ what: 'the use graph', find: graph('utilization'), to: 640 },
			{ what: 'the errors graph', find: graph('errors'), to: 640 },
			{ what: 'the drops graph', find: graph('drops'), to: 640 }
		]
	},
	{
		name: 'an interface that is down, with a long alias and comment',
		path: () => `/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?view=three`,
		before: downWithLongAlias,
		bands: [
			{ what: 'since when it is down', find: at('port-times'), to: 130, whole: true },
			{
				what: 'why a figure is missing',
				find: (p) => p.locator('[data-figure] .words'),
				whole: true
			},
			{ what: 'the errors graph', find: graph('errors'), to: 640 },
			{ what: 'the drops graph', find: graph('drops'), to: 640 }
		]
	},
	{
		name: 'an interface opened from a list',
		path: () =>
			`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?view=three&from=%2Finterfaces`,
		bands: [{ what: 'the drops graph', find: graph('drops'), to: 640 }]
	},
	{
		name: 'an interface opened from a list, with a reading that is 80 seconds old',
		// Single polls: a key with an average and a peak has no unit, and fits one line (E.72).
		path: () =>
			`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?view=three&range=6h&from=%2Finterfaces`,
		before: oldReadings,
		bands: [
			{ what: 'the errors graph', find: graph('errors'), to: 640 },
			{ what: 'the drops graph', find: graph('drops'), to: 640 }
		],
		then: secondLines
	},
	{
		name: 'an interface with one graph',
		path: () => `/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?view=one`,
		bands: [{ what: 'the traffic graph', find: graph('traffic'), startsBy: 300, to: 520 }]
	},
	{
		name: 'the overview as squares',
		path: () => '/?view=squares',
		bands: [{ what: 'the board', find: at('site-board'), startsBy: 220, to: 640 }],
		noticeBands: [{ what: 'the board', find: at('site-board'), startsBy: 255, to: 640 }]
	},
	{
		name: 'the devices of a site in rows',
		path: () => `/sites/${fixtures().sites['Austin']}?view=rows`,
		bands: [{ what: 'the circuits', find: (p) => p.locator('tbody tr').first(), to: 270 }]
	},
	{
		name: 'a site with its devices to arrange',
		path: () => `/sites/${fixtures().sites['Austin']}?sort=ours`,
		then: (page) => page.getByRole('button', { name: 'Arrange', exact: true }).click()
	},
	...WIDE
];

for (const well of [true, false]) {
	for (const p of PAGES) {
		test(`UI-011, E.58 #1: ${p.name} fits a laptop${well ? '' : ', under a collector notice'}`, async ({
			page
		}) => {
			await signIn(page);
			if (well) await allCollectorsWell(page);
			await p.before?.(page);
			for (const window of LAPTOPS) {
				await page.setViewportSize(window);
				await page.goto(p.path());
				await settled(page);
				const size = `${window.width} x ${window.height}`;
				await p.then?.(page);
				expect(await sideways(page, p.scrolls), size).toEqual([]);
				for (const band of (well ? p.bands : (p.noticeBands ?? p.bands)) ?? [])
					await test.step(`${band.what} at ${size}`, () => expectBand(page, band));
			}
			// A page that refreshes itself may have asked again while the last check ran.
			await page.unrouteAll({ behavior: 'ignoreErrors' });
		});
	}
}
