/**
 * axe on the main pages in the five themes that `a11y.spec.ts` leaves out, and with the menu open
 * (WEB-T08, WEB-T12; UI-011, UI-018).
 *
 * Each page loads once and then wears one theme after another, as a person would change it.
 *
 * @packageDocumentation
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { expect, mainPages, settled, signIn, test } from './support.ts';

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];
const THEMES = ['america', 'energy', 'federal', 'military', 'texas'] as const;

/**
 * Check the open page in each of the five themes.
 *
 * @param page - The page.
 * @param name - What to call it in a message.
 * @returns One line for each fault.
 */
async function faults(page: Page, name: string): Promise<string[]> {
	const found: string[] = [];
	for (const theme of THEMES) {
		await page.evaluate((id) => window.theme.choose(id), theme);
		const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
		found.push(
			...result.violations.map((v) => `${name} in ${theme}: ${v.id}: ${v.nodes[0]?.target}`)
		);
	}
	return found;
}

test('WEB-T08, WEB-T12: axe finds no WCAG A/AA violation in the other five themes', async ({
	page
}) => {
	await page.emulateMedia({ reducedMotion: 'reduce' });
	await page.goto('/login');
	await expect(page.getByLabel('Username')).toBeVisible();
	const found = await faults(page, 'sign-in');
	await signIn(page);
	for (const path of mainPages()) {
		await page.goto(path);
		await settled(page);
		found.push(...(await faults(page, path)));
	}
	await page.getByRole('button', { name: /^Theme: / }).click();
	await expect(page.getByRole('menu', { name: 'Theme' })).toBeVisible();
	found.push(...(await faults(page, 'the open menu')));
	expect(found).toEqual([]);
});
