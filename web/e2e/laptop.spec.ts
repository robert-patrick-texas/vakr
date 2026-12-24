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
import { LAPTOPS, allCollectorsWell, expectBand, sideways, type Band } from './laptop-support.ts';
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

const PAGES: LaptopPage[] = [
	// One device and one interface.
	{
		name: 'a device',
		path: () => `/devices/${fixtures().devices['core1']}`,
		// The interface table gets its two lines in a cell in its own change.
		scrolls: ['section[aria-labelledby="ifaces-h"]']
	},
	{ name: 'a device that is down', path: () => `/devices/${fixtures().devices['branch3']}` },
	{ name: 'an interface', path: () => `/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}` }
	// The lists.
];

for (const well of [true, false]) {
	for (const at of PAGES) {
		test(`UI-011, E.58 #1: ${at.name} fits a laptop${well ? '' : ', under a collector notice'}`, async ({
			page
		}) => {
			await signIn(page);
			if (well) await allCollectorsWell(page);
			await at.before?.(page);
			for (const window of LAPTOPS) {
				await page.setViewportSize(window);
				await page.goto(at.path());
				await settled(page);
				const size = `${window.width} x ${window.height}`;
				expect(await sideways(page, at.scrolls), size).toEqual([]);
				for (const band of (well ? at.bands : (at.noticeBands ?? at.bands)) ?? [])
					await test.step(`${band.what} at ${size}`, () => expectBand(page, band));
			}
		});
	}
}
