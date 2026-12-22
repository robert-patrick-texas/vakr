/**
 * axe on the main pages in the five themes that `a11y.spec.ts` leaves out, and with the menu open
 * (WEB-T08, WEB-T12; UI-011, UI-018).
 *
 * Each page loads once and then wears one theme after another, as a person would change it. A theme
 * changes colours and sizes alone, so only the rules that read those run again here.
 *
 * @packageDocumentation
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { expect, mainPages, settled, signIn, test } from './support.ts';

const RULES = ['color-contrast', 'link-in-text-block', 'target-size'];
const THEMES = ['america', 'energy', 'federal', 'military', 'texas'] as const;

/**
 * Put a theme on the open page, at once on every element.
 *
 * Under reduced motion app.css gives every element a transition of 0.01 ms, so a colour that is
 * inherited goes down the page one level at a time. Each level is brought to its end here.
 *
 * @param page - The page.
 * @param theme - The theme.
 */
async function wear(page: Page, theme: (typeof THEMES)[number]): Promise<void> {
	await page.evaluate((id) => {
		window.theme.choose(id);
		for (let level = 0; level < 100; level++) {
			const running = document.getAnimations();
			if (running.length === 0) return;
			running.forEach((animation) => animation.finish());
		}
		throw new Error('the page is still changing');
	}, theme);
}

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
		await wear(page, theme);
		// Legacy mode runs in the page itself, which is twice as fast; vakr has no frames.
		const result = await new AxeBuilder({ page }).setLegacyMode().withRules(RULES).analyze();
		found.push(
			...result.violations.map((v) => `${name} in ${theme}: ${v.id}: ${v.nodes[0]?.target}`)
		);
	}
	return found;
}

test('WEB-T08, WEB-T12: axe finds no WCAG A/AA violation in the other five themes', async ({
	page
}) => {
	test.slow(); // 60 checks in one test: 30 s on a host with other work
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
	// The last page still shows, now with the menu over it.
	await page.getByRole('button', { name: /^Theme: / }).click();
	await expect(page.getByRole('menu', { name: 'Theme' })).toBeVisible();
	found.push(...(await faults(page, 'the open menu')));
	expect(found).toEqual([]);
});
