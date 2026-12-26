/**
 * The graphs of a page as one picture (UI-010, UI-011, UI-017, WEB-T08, WEB-T09; Appendix E.58):
 * one cursor over all of them, the views of an interface, the state of a port, and dropped
 * packets.
 *
 * Where the seed has no such interface, the test changes the API's answer on its way to the page.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { SHEET, readyForPaper, toPaper } from './paper-support.ts';
import { expect, fixtures, openPart, rewrite, settled, signIn, test } from './support.ts';

test.beforeEach(async ({ page }) => signIn(page));

test('E.58 #13: the pointer over one graph marks the moment in all of them', async ({ page }) => {
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?range=6h&view=three`);
	await settled(page);
	const graphs = ['traffic', 'utilization', 'errors', 'packets'];
	const lines = () =>
		page.evaluate(
			(names) =>
				names.map((name) => {
					const over = document.querySelector(`[data-graph="${name}"] .u-over`);
					const line = over?.querySelector('.u-cursor-x');
					if (!over || !line) return -1;
					const at = line.getBoundingClientRect().left - over.getBoundingClientRect().left;
					return at / over.getBoundingClientRect().width;
				}),
			graphs
		);
	const moment = page.getByTestId('moment').first();
	await expect(moment).toHaveText('Newest values');
	expect((await lines()).every((at) => at < 0)).toBe(true);
	const over = page.locator('[data-graph="traffic"] .u-over');
	const box = (await over.boundingBox()) ?? { x: 0, y: 0, width: 0, height: 0 };
	await page.mouse.move(box.x + box.width / 4, box.y + 40);
	await expect(moment).toHaveText(/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/);
	await expect.poll(async () => Math.min(...(await lines()))).toBeGreaterThan(0.2);
	for (const at of await lines()) expect(Math.abs(at - 0.25)).toBeLessThan(0.02);
	await expect(page.locator('.over line')).toHaveAttribute('x1', /^2[45]\.\d+%$/); // the states
	await page.mouse.move(5, 5);
	await expect(moment).toHaveText('Newest values');
	await expect.poll(async () => Math.max(...(await lines()))).toBeLessThan(0);
});

test('E.58 #13, WEB-T08: the slider holds a moment, says every graph, and Now lets go', async ({
	page
}) => {
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?range=6h&view=three`);
	await settled(page);
	const slider = page.getByRole('slider', { name: 'Read values point by point' });
	await expect(slider).toHaveCount(1); // one for the page
	await slider.focus();
	await page.keyboard.press('PageDown');
	for (const words of [
		/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d: /,
		/Traffic: Inbound \(east\) [\d.]+ Mbit\/s, Outbound \(east\) [\d.]+ Mbit\/s/,
		/Use of capacity: Inbound \(east\) [\d.]+ %/,
		/Errors: Input errors \(east\) /,
		/Packets: Inbound \(east\) /,
		/State: admin up, oper up since /
	])
		await expect(slider).toHaveAttribute('aria-valuetext', words);
	const held = await page.getByTestId('moment').first().textContent();
	expect(held).not.toBe('Newest values');
	await page.mouse.move(5, 300); // the pointer elsewhere does not let it go
	await expect(page.getByTestId('moment').first()).toHaveText(held ?? '');
	await page.getByRole('button', { name: 'Now', exact: true }).click();
	await expect(page.getByTestId('moment').first()).toHaveText('Newest values');
	await expect(slider).toBeFocused(); // the button is gone, and the keyboard keeps its place
	// A moment that the next range does not hold is let go.
	await slider.press('Home');
	await page.getByRole('button', { name: '1h', exact: true }).click();
	await expect(page.getByTestId('moment').first()).toHaveText('Newest values');
	// The bar stays in sight while the page scrolls.
	await page.setViewportSize({ width: 1400, height: 360 });
	await page.locator('.timeline').evaluate((e) => {
		scrollTo(0, scrollY + e.getBoundingClientRect().top); // the last graph, at the very top
	});
	await expect(page.locator('.timeline')).toBeInViewport();
	await expect(slider).toBeInViewport();
});

/**
 * Look at the page's slider as a picture, with its thumb at the right end.
 *
 * @param page - The open page.
 * @returns How much of the width the track has, how high the thumb is in pixels, and whether the two have one colour.
 */
async function sliderPicture(page: Page): Promise<{ track: number; thumb: number; same: boolean }> {
	const slider = page.getByRole('slider', { name: 'Read values point by point' });
	const shot = (await slider.screenshot()).toString('base64');
	return page.evaluate(async (base64) => {
		const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
		const image = await createImageBitmap(new Blob([bytes], { type: 'image/png' }));
		const { width, height } = image;
		const ctx = new OffscreenCanvas(width, height).getContext('2d');
		ctx?.drawImage(image, 0, 0);
		const at = (x: number, y: number) => ctx?.getImageData(x, y, 1, 1).data.join();
		const [empty, middle, thumb] = [at(0, 0), Math.floor(height / 2), width - 9];
		const across = Array.from({ length: width }, (_, x) => at(x, middle) !== empty);
		const down = Array.from({ length: height }, (_, y) => at(thumb, y) !== empty);
		return {
			track: across.filter(Boolean).length / width,
			thumb: down.filter(Boolean).length,
			same: at(thumb, middle) === at(20, middle)
		};
	}, shot);
}

test('UI-011, 12.8, E.58 #13: the slider is in sight in the colours that a device forces', async ({
	page
}) => {
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?range=6h`);
	await settled(page);
	for (const colorScheme of ['light', 'dark'] as const) {
		await page.emulateMedia({ forcedColors: 'active', colorScheme });
		await expect
			.poll(async () => {
				const { track, thumb, same } = await sliderPicture(page);
				return track > 0.95 && thumb > 13 && !same;
			}, colorScheme)
			.toBe(true);
	}
});

test('UI-011, 12.8, E.71 #10: on paper each graph has its newest part and its newest values', async ({
	page
}) => {
	await readyForPaper(page);
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?view=three`);
	await settled(page);
	await toPaper(page);
	const over = await page.locator('.canvas, .timeline').evaluateAll(
		(charts, sheet) =>
			charts.flatMap((chart) => {
				const room = Math.min(chart.getBoundingClientRect().right, sheet);
				return [...chart.querySelectorAll('canvas, .u-series')]
					.map((e) => e.getBoundingClientRect().right - room)
					.filter((by) => by > 1)
					.map((by) => `${chart.getAttribute('aria-label') ?? 'the states'}: ${Math.round(by)} px`);
			}),
		SHEET
	);
	expect(await page.locator('.canvas canvas').count()).toBeGreaterThan(4);
	await expect(page.locator('.timeline canvas')).toHaveCount(1);
	expect(over).toEqual([]);
});

test('E.58 #11: the view is in the address and the browser keeps it', async ({ page }) => {
	const address = `/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}`;
	await page.goto(`${address}?range=6h`);
	await settled(page);
	await expect(page.locator('section[data-graph]')).toHaveCount(4);
	await page.getByRole('button', { name: 'One graph' }).click();
	await expect(page).toHaveURL(/range=6h.*view=one/);
	await expect(page.locator('[data-graph="utilization"]')).toHaveCount(0);
	await page.getByRole('button', { name: 'Use of capacity' }).click();
	await expect(page.locator('[data-graph="utilization"]')).toBeVisible();
	await expect(page.locator('[data-graph="traffic"]')).toHaveCount(0);
	await page.goto(address); // no view in the address: the browser's last choice
	await settled(page);
	await expect(page.getByRole('button', { name: 'One graph' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	await page.goto(`${address}?view=three`); // the address wins, for this visit
	await settled(page);
	await expect(page.locator('section[data-graph]')).toHaveCount(4);
});

test('E.58 #11, E.59 #2: the list and the page of an interface keep a view each', async ({
	page
}) => {
	await page.goto('/interfaces');
	await settled(page);
	await page.getByRole('button', { name: 'One line' }).click();
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}`);
	await settled(page);
	const pressed = page.locator('[role="group"] button[aria-pressed="true"]');
	await expect(pressed.filter({ hasText: 'graph' })).toHaveText('Three graphs');
	await page.goto('/interfaces');
	await settled(page);
	await expect(page.getByRole('button', { name: 'One line' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
});

test('E.58 #13: at 30 days the slider says which days the state timeline does not hold', async ({
	page
}) => {
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?range=30d&view=three`);
	await settled(page);
	const slider = page.getByRole('slider');
	await expect(slider).toHaveAttribute('aria-valuetext', /State: admin up, oper up since/);
	await slider.press('Home');
	const said = /State: not in the timeline, which starts \d\d-\d\d \d\d:\d\d/;
	await expect(slider).toHaveAttribute('aria-valuetext', said);
	await expect(slider).not.toHaveAttribute('aria-valuetext', /State: no data/);
});

test('E.58 #16, WEB-T09: a port says one word, how much it matters, and since when', async ({
	page
}) => {
	const state = page.getByTestId('port-state');
	const word = state.locator('[data-link]');
	const times = page.getByTestId('port-times');
	const open = async (name: string) => {
		await page.goto(`/interfaces/${fixtures().interfaces[name]}`);
		await settled(page);
	};
	// The seed has a port that lost its link 40 minutes ago, and one that a person shut.
	const clock = '([A-Z][a-z]{2} \\d+ )?\\d\\d:\\d\\d';
	await open('dist1/Gi0/0/5');
	await expect(word).toHaveText(/^✖\s+Down$/);
	await expect(word).toHaveClass(/t-badge/);
	await expect(state).toContainText('up/down'); // the pair stands beside the word
	await expect(times).toHaveText(new RegExp(`^since ${clock}, 4\\d min; last traffic ${clock}$`));
	await open('dist1/Gi0/0/6');
	await expect(word).toHaveText(/^○\s+Admin down$/);
	await expect(state).toContainText('down/down');
	await expect(times).toHaveText(new RegExp(`^since ${clock}, 5\\d min; last traffic`));
	await open('dist1/Gi0/0/1');
	await expect(word).toHaveText(/^✔\s+Up$/);
	await expect(times).toHaveCount(0);
});

test('E.58 #16: each level of a port that is down has a sign of its own, and "none" has no colour', async ({
	page
}) => {
	const id = fixtures().interfaces['dist1/Gi0/0/5'];
	const cases = [
		['Down', 'warning', 't-warning', '◆'],
		['Down', 'attention', 't-attention', '▲'],
		['Down', 'neutral', 't-neutral', '○'],
		['Down', 'none', null, null],
		['Unknown', 'neutral', 't-neutral', '?']
	] as const;
	let now: (typeof cases)[number] = cases[0];
	type Row = { current: { current: { link: object } } };
	await rewrite(page, new RegExp(`/interfaces/${id}$`), (json: Row) => {
		const [word, level] = now;
		Object.assign(json.current.current.link, { word, level });
	});
	for (const at of cases) {
		now = at;
		await page.goto(`/interfaces/${id}`);
		await settled(page);
		const [word, level, family, sign] = at;
		const said = page.getByTestId('port-state').locator('[data-link]');
		await expect(said).toHaveAttribute('data-link', level);
		await expect(said).toHaveText(sign ? new RegExp(`^\\${sign}\\s+${word}$`) : word);
		if (family) await expect(said).toHaveClass(new RegExp(`t-badge.*${family}|${family}.*t-badge`));
		else await expect(said).not.toHaveClass(/t-/);
	}
});

test('E.58 #15: the cursor marks one moment in the errors and in the drops under them', async ({
	page
}) => {
	// 2,000 packets a second dropped outbound, beside a few errors (the seed).
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/2']}?range=1h&view=three`);
	await settled(page);
	const errors = page.locator('[data-graph="errors"]');
	await expect(errors.getByRole('heading')).toHaveText(['Errors, err/s', 'Drops, drop/s']);
	const slider = page.getByRole('slider');
	await slider.press('ArrowLeft');
	await expect(slider).toHaveAttribute(
		'aria-valuetext',
		/Errors: Input errors .*Drops: .*Output drops \(east\) 2000 drop\/s/
	);
	const lines = errors.locator('.u-cursor-x');
	await expect(lines).toHaveCount(2);
	const [top, under] = [await lines.nth(0).boundingBox(), await lines.nth(1).boundingBox()];
	expect(Math.abs((top?.x ?? 0) - (under?.x ?? 99))).toBeLessThan(1);
	const numbers = await openPart(page, 'Numbers of these graphs');
	await expect(numbers.locator('[data-numbers="errors"]')).toHaveCount(4);
});
