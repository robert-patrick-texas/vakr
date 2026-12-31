/**
 * The panel that changes many rows shows from the first tick, and the ticked row stays in its place
 * (E.59 #11, E.55 #16, UI-011, META-009, META-013).
 *
 * @packageDocumentation
 */
import { OPERATOR, expect, fixtures, settled, signIn, test } from './support.ts';

test('E.59 #11: the panel shows from the first tick, and the ticked row stays in its place', async ({
	page
}) => {
	await signIn(page);
	await page.setViewportSize({ width: 1351, height: 640 });
	for (const [path, heading, box] of [
		['/interfaces', 'Tag selected interfaces', 'Select core1 Gi1/0/7'],
		['/devices', 'Change selected devices', 'Select edge-a'],
		[
			`/devices/${fixtures().devices['core1']}`,
			'Change selected interfaces',
			'Select core1 Te1/0/2'
		]
	] as const) {
		await page.goto(path);
		await settled(page);
		const panel = page.getByRole('heading', { name: heading });
		await expect(panel).toHaveCount(0);
		const row = page.getByLabel(box, { exact: true });
		await row.scrollIntoViewIfNeeded();
		await row.focus();
		const before = (await row.boundingBox())?.y ?? 0;
		await page.keyboard.press('Space');
		await expect(panel).toHaveCount(1);
		await expect(row).toBeChecked();
		if (path !== '/devices')
			expect(Math.abs(((await row.boundingBox())?.y ?? 0) - before)).toBeLessThanOrEqual(1);
		await row.press('Space');
		await expect(panel).toHaveCount(1); // it stays (E.55 #16)
	}
	// The box in the head ticks the page, and is half ticked while only some rows are.
	await page.goto('/devices');
	await settled(page);
	const all = page.getByLabel(/^Select all \d+ on this page$/);
	await all.check();
	await expect(page.getByTestId('bulk-devices-status')).toHaveText('10 selected.');
	await page.getByLabel('Select edge-a', { exact: true }).uncheck();
	expect(await all.evaluate((e) => (e as HTMLInputElement).indeterminate)).toBe(true);
	await page.context().clearCookies();
	await signIn(page, OPERATOR);
	await page.goto('/interfaces');
	await settled(page);
	// An operator tags no interfaces, but graphs them together (E.81): the ticks, and no panel.
	await page.getByLabel('Select core1 Gi1/0/7', { exact: true }).check();
	await expect(page.getByTestId('together-status')).toHaveText('1 selected.');
	await expect(page.getByRole('heading', { name: 'Tag selected interfaces' })).toHaveCount(0);
});

test('E.59 #11: a clicked box that gets no focus, as in Safari, keeps its row in place too', async ({
	page
}) => {
	await signIn(page);
	await page.setViewportSize({ width: 1351, height: 640 });
	await page.goto('/interfaces');
	await settled(page);
	await page.evaluate(() =>
		document.addEventListener('mousedown', (e) => e.preventDefault(), { capture: true })
	);
	const row = page.getByLabel('Select core1 Gi1/0/7', { exact: true });
	await row.scrollIntoViewIfNeeded();
	const before = (await row.boundingBox())?.y ?? 0;
	await row.click();
	await expect(page.getByRole('heading', { name: 'Tag selected interfaces' })).toHaveCount(1);
	await expect(row).toBeChecked();
	await expect(row).not.toBeFocused();
	expect(Math.abs(((await row.boundingBox())?.y ?? 0) - before)).toBeLessThanOrEqual(1);
});
