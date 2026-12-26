/**
 * No list page and no form scrolls sideways, at the WCAG reflow width and on a telephone
 * (UI-011, WCAG 1.4.10). Wide tables scroll inside their own frame. The seed's site in Chicago
 * is in a region with a path as long as real ones are.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { adminCsrf, unique } from './kiosk-support.ts';
import { expect, fixtures, openEveryPart, settled, signIn, test } from './support.ts';

/**
 * How far a page is wider than its window.
 *
 * @param page - The page.
 * @returns The excess in CSS pixels; 0 when it fits.
 */
async function excess(page: Page): Promise<number> {
	return page.evaluate(() => {
		const { scrollWidth, clientWidth } = document.documentElement;
		return scrollWidth - clientWidth;
	});
}

/** The editor of a new custom page. */
const EDITOR = '/dashboards/new?about=set';

/**
 * The list pages, the overview and the forms.
 *
 * @returns Their addresses.
 */
function pages(): string[] {
	const { devices, sites, regions } = fixtures();
	const forms = [
		'/devices/new',
		`/devices/${devices['core1']}/edit`,
		'/sites/new',
		`/sites/${sites['Chicago Data Center 1']}/edit`,
		'/sites/regions/new',
		`/sites/regions/${regions['Illinois']}/edit`,
		EDITOR
	];
	const lists = ['/', '/devices', '/interfaces', '/wan', '/rankings', '/sites', '/high-priority'];
	const browsing = `/devices?region=${regions['Illinois']}&site=${sites['Chicago Data Center 1']}`;
	const search = '/search?q=Chicago';
	const places = [
		'/?view=squares',
		`/sites/${sites['Chicago Data Center 1']}`,
		`/sites/${sites['Austin']}?view=split`,
		`/sites/${sites['Austin']}?view=rows`
	];
	return [...lists, ...places, browsing, search, ...forms];
}

for (const width of [320, 375]) {
	test(`UI-011: no list and no form scrolls sideways at ${width} px`, async ({ page }) => {
		await signIn(page);
		await page.setViewportSize({ width, height: 900 });
		const wide: string[] = [];
		for (const path of pages()) {
			await page.goto(path);
			await settled(page);
			if (path === EDITOR)
				for (const kind of ['Interfaces by filters', 'Devices on a plot', 'Stacked bands'])
					await page.getByRole('button', { name: `+ ${kind}`, exact: true }).click();
			const by = await excess(page);
			if (by > 0) wide.push(`${path}: ${by} px`);
		}
		expect(wide).toEqual([]);
	});
}

test('UI-011: the device and interface pages fit 375 px; a wide table scrolls in its own box', async ({
	page
}) => {
	await signIn(page);
	await page.setViewportSize({ width: 375, height: 900 });
	const { devices, interfaces } = fixtures();
	const device = `/devices/${devices['core1']}`;
	const wide: string[] = [];
	for (const path of [
		device,
		`${device}?view=graphs`,
		`/interfaces/${interfaces['core1/Gi0/0/1']}`
	]) {
		await page.goto(path);
		await settled(page);
		await openEveryPart(page);
		const by = await excess(page);
		if (by > 0) wide.push(`${path}: ${by} px`);
	}
	expect(wide).toEqual([]);
	// The interface page is open. Its table of numbers is wider than the screen: the table keeps
	// its header, and the keyboard reaches its box and scrolls it.
	const box = page.getByRole('region', { name: 'Numbers of each series' });
	await expect(box.getByRole('columnheader')).toHaveCount(10);
	expect(await box.evaluate((e) => e.scrollWidth > e.clientWidth)).toBe(true);
	await expect(box).toHaveAttribute('tabindex', '0');
	await box.focus();
	await page.keyboard.press('ArrowRight');
	await expect.poll(() => box.evaluate((e) => e.scrollLeft)).toBeGreaterThan(0);
});

test('UI-011: the longest name fits a wide screen too', async ({ page, request }) => {
	const csrf = await adminCsrf(request);
	const name = unique('e2e-').padEnd(255, 'x');
	const made = await request.post('/api/v1/regions', { data: { name }, headers: csrf });
	const region = ((await made.json()) as { id: string }).id;
	const data = { name, region };
	const site = (await (await request.post('/api/v1/sites', { data, headers: csrf })).json()) as {
		id: string;
	};
	await signIn(page);
	const wide: string[] = [];
	for (const width of [320, 1400]) {
		await page.setViewportSize({ width, height: 900 });
		for (const path of [
			'/',
			'/sites',
			`/devices?site=${site.id}`,
			`/wan?region=${region}`,
			`/sites/${site.id}/edit`,
			`/sites/regions/${region}/edit`,
			`/search?q=${name.slice(0, 20)}`
		]) {
			await page.goto(path);
			await settled(page);
			const by = await excess(page);
			if (by > 0) wide.push(`${path} at ${width}: ${by} px`);
			if (path === '/sites' && width === 1400) {
				// The other rows' links stay on the screen.
				const box = await page.getByRole('link', { name: 'Edit Austin' }).boundingBox();
				expect(box && box.x + box.width).toBeLessThanOrEqual(width);
			}
		}
	}
	await request.delete(`/api/v1/sites/${site.id}`, { headers: csrf });
	await request.delete(`/api/v1/regions/${region}`, { headers: csrf });
	expect(wide).toEqual([]);
});
