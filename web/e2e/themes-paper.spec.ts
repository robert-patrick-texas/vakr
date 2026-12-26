/**
 * The theme of a printed page (WEB-T12, UI-018; Appendix E.70 #6): Light, or Light-cb from one of the
 * themes for colorblind readers. The theme of the screen comes back after it.
 *
 * @packageDocumentation
 */
import { expect, settled, signIn, test } from './support.ts';

/** The themes that a print showed, in order. */
interface Paper {
	__paper: (string | null)[];
}

test('WEB-T12, UI-018, E.70 #6: a page prints in Light, and in Light-cb from a theme for colorblind readers', async ({
	page
}) => {
	const shown = () => page.evaluate(() => document.documentElement.getAttribute('data-theme'));
	await signIn(page);
	await page.goto('/devices');
	await settled(page);
	await page.evaluate(() => {
		const seen = window as unknown as Paper;
		seen.__paper = [];
		// The theme's own listener came first, so the page has the theme of the paper here.
		addEventListener('beforeprint', () =>
			seen.__paper.push(document.documentElement.getAttribute('data-theme'))
		);
	});
	for (const theme of ['darkcb', 'lightcb', 'texas'] as const) {
		await page.evaluate((id) => window.theme.choose(id), theme);
		await page.pdf();
		await expect.poll(shown).toBe(theme);
	}
	expect(await page.evaluate(() => (window as unknown as Paper).__paper)).toEqual([
		...['lightcb', 'lightcb'],
		'light'
	]);
});
