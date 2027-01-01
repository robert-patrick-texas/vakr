/**
 * The bar above the graphs while a range is picked on one of them (UI-002, UI-003, UI-010, UI-011, 12.6; Appendix E.77 #5, #7):
 * it never moves the graphs, and the reason of a short box goes away by itself.
 *
 * @packageDocumentation
 */
import { clickAt, drawn, picked, plotOf, pointAt, words } from './pick-support.ts';
import { expect, fixtures, settled, signIn, test } from './support.ts';

const INTERFACE = () => `/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}`;

for (const width of [1400, 1265, 1100, 1024, 900]) {
	test(`E.77 #7: at ${width} px no graph moves while a box opens, moves and closes`, async ({
		page
	}) => {
		await signIn(page);
		await page.setViewportSize({ width, height: 900 });
		const strip = page.locator('[data-track="ping"] [data-pick]').first();
		for (const [path, plot] of [
			[`/devices/${fixtures().devices['core1']}?range=7d`, strip],
			[`${INTERFACE()}?range=7d&view=three`, plotOf(page, 'traffic')]
		] as const) {
			await page.goto(path);
			await settled(page);
			const top = () => plot.evaluate((e) => e.getBoundingClientRect().top + scrollY);
			const before = await top();
			const still = async (what: string) => expect(await top(), `${path}: ${what}`).toBe(before);
			await clickAt(page, plot, 0.05);
			await still('open');
			await pointAt(page, plot, 0.95);
			await expect(words(page)).toHaveText(/ to (\d{4}-)?\d\d-\d\d \d\d:\d\d, 6 d( \d+ h)?$/);
			await still('wide');
			await page.keyboard.press('Escape');
			await still('closed');
			await clickAt(page, plot, 0.5);
			await clickAt(page, plot, 0.5);
			await expect(page.getByTestId('time-bar').getByRole('alert')).toBeVisible();
			await still('too short');
			await clickAt(page, plot, 0.05);
			await clickAt(page, plot, 0.95);
			await drawn(page, plot);
			await still('taken');
			await clickAt(page, plot, 0.1);
			await pointAt(page, plot, 0.6);
			await still('open in a custom range');
		}
	});
}

test('E.77 #7, UI-003: a hand that moves level on a ping strip sets the range at 1024 px', async ({
	page
}) => {
	await signIn(page);
	await page.setViewportSize({ width: 1024, height: 800 });
	await page.goto(`/devices/${fixtures().devices['core1']}?range=7d`);
	await settled(page);
	const strip = page.locator('[data-track="ping"] [data-pick]').first();
	const { x, y, width, height } = (await strip.boundingBox()) ?? {
		x: 0,
		y: 0,
		width: 0,
		height: 0
	};
	// The strip is 14 pixels high. The pointer keeps to one line, wherever the strip is by then.
	for (const share of [0.1, 0.9]) {
		await page.mouse.move(x + width * share, y + height / 2, { steps: 10 });
		await page.mouse.down();
		await page.mouse.up();
	}
	await expect.poll(() => Math.round((picked(page)?.minutes ?? 0) / 60)).toBe(134); // 80% of 7 days
});

test('E.77 #5, UI-011: the reason of a short box gives way to the words of the range', async ({
	page
}) => {
	await signIn(page);
	await page.clock.install();
	await page.goto(`${INTERFACE()}?range=6h&view=three`);
	await settled(page);
	const traffic = plotOf(page, 'traffic');
	await clickAt(page, traffic, 0.2);
	await clickAt(page, traffic, 0.8);
	const custom = page.getByTestId('custom-range');
	await drawn(page, traffic);
	await clickAt(page, traffic, 0.5);
	await clickAt(page, traffic, 0.5);
	const reason = page.getByTestId('time-bar').getByRole('alert');
	await expect(reason).toHaveText('Too short: a range is at least 1 minute.');
	await expect(custom).toBeHidden();
	await page.clock.runFor('00:07');
	await expect(reason).toHaveCount(0);
	await expect(custom).toBeVisible();
});
