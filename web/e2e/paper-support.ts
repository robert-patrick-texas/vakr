/**
 * A page as the browser lays it out for paper, in a form that a test can measure (UI-011, 12.8; Appendix E.71 #10).
 *
 * The browser gives a page the width of the sheet and tells no script of it: a `ResizeObserver` hears nothing
 * before the sheet is drawn. Playwright's print media with a narrower window does tell the scripts, and
 * would hide a chart that keeps the width of the window. So the page's observers are deaf from then on.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';

/** The width in which Chromium lays a sheet of Letter or A4 out, about, in CSS pixels. */
export const SHEET = 1060;

/**
 * Let the page's observers be switched off later. Call it before the page opens.
 *
 * @param page - The page.
 */
export async function readyForPaper(page: Page): Promise<void> {
	await page.addInitScript(() => {
		const Native = window.ResizeObserver;
		window.ResizeObserver = class extends Native {
			/**
			 * Observe as usual, until the page is on paper.
			 *
			 * @param heard - The page's own function.
			 */
			constructor(heard: ResizeObserverCallback) {
				super((...news) => {
					if (!document.documentElement.dataset['paper']) heard(...news);
				});
			}
		};
	});
}

/**
 * Lay the open page out for paper.
 *
 * @param page - The page, settled.
 */
export async function toPaper(page: Page): Promise<void> {
	await page.evaluate(() => (document.documentElement.dataset['paper'] = 'yes'));
	await page.emulateMedia({ media: 'print' });
	await page.setViewportSize({ width: SHEET, height: 1400 });
}
