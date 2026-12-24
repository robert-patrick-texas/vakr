/**
 * Accessibility of the manual inventory pages: axe on the device form (blank, with problems,
 * file-managed), the interface annotation form (with a refused rate too), the bulk-tag list, the site list and site form
 * (blank, in use, file-managed), and the device list with a selection, in both themes; and a
 * keyboard-only add (WEB-T08, WEB-T09, UI-011, 27.4, E.37).
 *
 * @packageDocumentation
 */
import AxeBuilder from '@axe-core/playwright';
import { expect, fixtures, openForm, settled, signIn, test } from './support.ts';

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

for (const scheme of ['light', 'dark'] as const) {
	test(`WEB-T08: axe finds no WCAG A/AA violation on the inventory forms (${scheme} theme)`, async ({
		page
	}) => {
		await page.emulateMedia({ colorScheme: scheme, reducedMotion: 'reduce' });
		const fx = fixtures();
		const found: string[] = [];
		const scan = async (name: string) => {
			const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
			found.push(...result.violations.map((v) => `${name} ${v.id}: ${v.nodes[0]?.target}`));
		};
		await signIn(page);
		for (const path of ['/devices/new', `/devices/${fx.devices['core1']}/edit`,
			`/devices/${fx.devices['edge-b']}/edit`, `/interfaces/${fx.interfaces['access10/Gi1/0/1']}`,
			`/interfaces/${fx.interfaces['edge-b/Gi0/0/1']}`, '/interfaces?unclassified=true',
			'/sites', '/sites/new', `/sites/${fx.sites['Austin']}/edit`,
			`/sites/${fx.sites['Frankfurt']}/edit`]) {
			await page.goto(path);
			await settled(page);
			if (path.startsWith('/interfaces/')) await openForm(page);
			await scan(path);
		} // prettier-ignore
		// Problems beside their fields, and a selection with the bulk bar active.
		await page.goto('/devices/new');
		await page.getByLabel('Name', { exact: true }).fill('core1');
		await page.getByLabel('Poll address').fill('not an address!');
		await page.getByRole('button', { name: 'Add device' }).click();
		await expect(page.getByRole('alert')).toBeVisible();
		await scan('/devices/new (problems)');
		await page.goto('/interfaces?search=access2');
		await settled(page);
		await page.getByLabel('Select access2 Gi1/0/1').check();
		await scan('/interfaces (selected)');
		await page.goto('/devices?search=access');
		await settled(page);
		await page.getByLabel('Select access2').check();
		await scan('/devices (selected)');
		await page.getByLabel('Search', { exact: true }).fill('no such device');
		await page.getByRole('button', { name: 'Apply', exact: true }).click();
		await expect(page.getByTestId('selected-away')).toContainText('access2'); // E.55 #16
		await scan('/devices (selected, not in the list)');
		expect(found).toEqual([]);
	});
}

test('UI-011: the inventory forms fit a screen of 320 px (WCAG 1.4.10)', async ({ page }) => {
	await signIn(page);
	await page.setViewportSize({ width: 320, height: 900 });
	const fx = fixtures();
	for (const path of ['/devices/new', `/devices/${fx.devices['core1']}/edit`, '/sites/new',
		`/sites/${fx.sites['Austin']}/edit`, `/interfaces/${fx.interfaces['core1/Gi0/0/1']}`]) {
		await page.goto(path);
		await settled(page);
		if (path.startsWith('/interfaces/')) await openForm(page);
		for (const field of await page.locator('form.inventory-form :is(input, select, textarea)').all()) {
			const box = await field.boundingBox();
			expect(box && box.x + box.width, `${path} ${await field.getAttribute('id')}`).toBeLessThanOrEqual(320);
		}
	} // prettier-ignore
});

test('WEB-T08: the device form works from the keyboard alone', async ({ page }) => {
	await signIn(page);
	await page.goto('/devices/new');
	await settled(page);
	await page.getByLabel('Name', { exact: true }).focus();
	await page.keyboard.type('core1');
	await page.keyboard.press('Tab');
	await expect(page.getByLabel('Poll address')).toBeFocused();
	await page.keyboard.type('192.0.2.10');
	await page.keyboard.press('Enter'); // submits the form
	await expect(page.getByRole('alert')).toBeFocused(); // the problems are read out first
	await expect(page.locator('#dev-name-note')).toContainText('Problem:'); // words, not colour
});

for (const scheme of ['light', 'dark'] as const) {
	test(`WEB-T08, WEB-T09: a circuit's refused rate is said in words (${scheme} theme)`, async ({
		page
	}) => {
		await page.emulateMedia({ colorScheme: scheme, reducedMotion: 'reduce' });
		await signIn(page);
		for (const width of [375, 1400]) {
			await page.setViewportSize({ width, height: 900 });
			await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}`);
			await settled(page);
			await openForm(page);
			const down = page.getByLabel('Download rate, in');
			await down.focus();
			await page.keyboard.press('ControlOrMeta+a');
			await page.keyboard.type('fast');
			await expect(down).toHaveAttribute('aria-invalid', 'true');
			await expect(page.locator('#ann-down_mbps-note')).toContainText('Problem:');
			await page.keyboard.press('Tab');
			await expect(page.getByLabel('Upload rate, out')).toBeFocused();
			const form = new AxeBuilder({ page }).include('form[aria-label="Annotation"]');
			const result = await form.withTags(TAGS).analyze();
			expect(result.violations.map((v) => `${v.id}: ${v.nodes[0]?.target}`)).toEqual([]);
		}
	});
}
