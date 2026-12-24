/**
 * Every page fits a laptop (UI-011, E.58 #1). Rule A: at 1351 and 1265 px nothing scrolls sideways,
 * neither the page nor a box in it. Rule B: what a person came for stands in the first window,
 * which is 640 px high.
 *
 * `PAGES` names each page. A page is checked twice: with every collector well, and as the seed is,
 * with a silent collector and its notice. A device that is down is a page of its own.
 *
 * To add a page, add its line. `scrolls` lists a box that may still scroll, with the reason
 * beside it; an empty list is the aim.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import {
	LAPTOPS,
	allCollectorsWell,
	downWithLongAlias,
	expectBand,
	longFacts,
	sideways,
	twoCollectors,
	type Band
} from './laptop-support.ts';
import { expect, fixtures, settled, signIn, test } from './support.ts';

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
/** The interface table gets its two lines in a cell in a change of its own (E.59). */
const INTERFACES = 'section[aria-labelledby="ifaces-h"]';

const PAGES: LaptopPage[] = [
	// One device and one interface.
	{
		name: 'a device',
		path: () => `/devices/${fixtures().devices['core1']}`,
		bands: [DELAY],
		scrolls: [INTERFACES]
	},
	{
		name: 'a device with two collectors',
		path: () => `/devices/${fixtures().devices['core1']}?range=6h`,
		before: twoCollectors,
		bands: [DELAY],
		scrolls: [INTERFACES]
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
			{ what: 'the errors graph', find: graph('errors'), to: 640 }
		]
	},
	{
		name: 'an interface that is down, with a long alias and comment',
		path: () => `/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?view=three`,
		before: downWithLongAlias,
		bands: [
			{ what: 'since when it is down', find: at('port-times'), to: 130, whole: true },
			{ what: 'the errors graph', find: graph('errors'), to: 640 }
		]
	},
	{
		name: 'an interface opened from a list',
		path: () =>
			`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?view=three&from=%2Finterfaces`,
		bands: [{ what: 'the errors graph', find: graph('errors'), to: 640 }]
	},
	{
		name: 'an interface with one graph',
		path: () => `/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?view=one`,
		bands: [{ what: 'the traffic graph', find: graph('traffic'), startsBy: 300, to: 520 }]
	}
	// The lists.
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
				expect(await sideways(page, p.scrolls), size).toEqual([]);
				for (const band of (well ? p.bands : (p.noticeBands ?? p.bands)) ?? [])
					await test.step(`${band.what} at ${size}`, () => expectBand(page, band));
			}
		});
	}
}
