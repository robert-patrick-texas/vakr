/**
 * Accessibility of the Sites page's region tree and the region pages: axe in both themes, at the
 * WCAG reflow width and a wide one, and a refused region from the keyboard (WEB-T08, WEB-T09,
 * UI-011, META-014).
 *
 * @packageDocumentation
 */
import AxeBuilder from '@axe-core/playwright';
import { expect, fixtures, settled, signIn, test } from './support.ts';

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

for (const scheme of ['light', 'dark'] as const) {
	test(`WEB-T08, WEB-T09: axe finds nothing on the region pages (${scheme} theme)`, async ({
		page
	}) => {
		await page.emulateMedia({ colorScheme: scheme, reducedMotion: 'reduce' });
		const fx = fixtures();
		const found: string[] = [];
		const scan = async (name: string) => {
			const result = await new AxeBuilder({ page }).include('#main').withTags(TAGS).analyze();
			found.push(...result.violations.map((v) => `${name} ${v.id}: ${v.nodes[0]?.target}`));
		};
		await signIn(page);
		for (const width of [320, 1400]) {
			await page.setViewportSize({ width, height: 900 });
			for (const at of ['', '/regions/new', `/regions/${fx.regions['Central']}/edit`]) {
				await page.goto(`/sites${at}`);
				await settled(page);
				await scan(`/sites${at} at ${width}`);
			}
			await page.goto(`/sites/regions/${fx.regions['Europe']}/edit`);
			await settled(page);
			await scan(`a file's region at ${width}`);
		}
		// From the keyboard alone: the problems are read first, then stand beside their field.
		await page.goto('/sites/regions/new');
		await settled(page);
		await page.getByLabel('Name', { exact: true }).focus();
		await page.keyboard.type('Americas');
		await page.keyboard.press('Enter');
		await expect(page.getByRole('alert')).toBeFocused();
		await expect(page.locator('#region-name-note')).toContainText('Problem:');
		await scan('a refused region');
		expect(found).toEqual([]);
	});
}
