/**
 * The theme menu and the seven shared themes (WEB-T12, UI-018; Appendix E.53): the choice, where it
 * is kept, the keyboard, a browser that blocks storage, the graphs, and the kiosk.
 *
 * @packageDocumentation
 */
import type { Locator, Page } from '@playwright/test';
import { newToken, setUp, shown } from './kiosk-support.ts';
import {
	expect,
	fixtures,
	picture,
	settled,
	signIn,
	test,
	watchCsp,
	watchOrigins
} from './support.ts';

/**
 * What the menu offers beside Match system.
 *
 * @param page - The page.
 * @returns The names, in the menu's order.
 */
function themes(page: Page): Promise<string[]> {
	return page.evaluate(() => window.theme.list.slice(1).map((t) => t.label));
}

/**
 * The theme button. Its name says what is chosen.
 *
 * @param page - The page.
 * @param chosen - The choice, such as `Texas`.
 * @returns The button.
 */
function button(page: Page, chosen: string) {
	return page.getByRole('button', { name: `Theme: ${chosen}`, exact: true });
}

/**
 * Choose a theme in the menu.
 *
 * @param page - The page.
 * @param theme - Its name in the menu.
 */
async function choose(page: Page, theme: string): Promise<void> {
	await page.getByRole('button', { name: /^Theme: / }).click();
	await page.getByRole('menuitemradio', { name: theme, exact: true }).click();
	await expect(button(page, theme)).toBeVisible();
}

/**
 * The theme on the page and the colour behind it.
 *
 * @param page - The page.
 * @returns The theme's id, or null while the page follows the device, and the colour.
 */
function look(page: Page): Promise<{ theme: string | null; colour: string }> {
	return page.evaluate(() => ({
		theme: document.documentElement.getAttribute('data-theme'),
		colour: getComputedStyle(document.body).backgroundColor
	}));
}

/**
 * The colour that a graph's drawing has behind its lines.
 *
 * @param graph - The graph's box, with one canvas in it.
 * @returns The colour of the drawing's first pixel, written as CSS does.
 */
function paper(graph: Locator): Promise<string> {
	return graph.locator('canvas').evaluate((c) => {
		const pixel = (c as HTMLCanvasElement).getContext('2d')?.getImageData(0, 0, 1, 1).data;
		return `rgb(${[...(pixel ?? [])].slice(0, 3).join(', ')})`;
	});
}

test('WEB-T12: a choice applies at once, is on every page, and stays in this browser alone', async ({
	page
}) => {
	await signIn(page);
	await page.goto('/devices');
	await settled(page);
	const before = await look(page);
	expect(before.theme).toBeNull();
	const cookies = await page.context().cookies();
	const changes: string[] = [];
	page.on('request', (r) => {
		if (r.method() !== 'GET') changes.push(`${r.method()} ${r.url()}`);
	});

	await choose(page, 'Texas');
	const after = await look(page);
	expect(after.theme).toBe('texas');
	expect(after.colour).not.toBe(before.colour);

	await page.getByRole('link', { name: 'Interfaces', exact: true }).click();
	await settled(page);
	expect(await look(page)).toEqual(after);
	await page.reload();
	await settled(page);
	expect(await look(page)).toEqual(after);
	await expect(button(page, 'Texas')).toBeVisible();

	expect(await page.context().cookies()).toEqual(cookies);
	expect(changes).toEqual([]);
	expect(await page.evaluate(() => ({ ...localStorage }))).toEqual({ 'vakr.theme': 'texas' });

	await choose(page, 'Match system');
	expect(await look(page)).toEqual(before);
});

test('WEB-T12: the saved theme is on the page before anything is drawn', async ({ page }) => {
	await page.addInitScript(() => {
		localStorage.setItem('vakr.theme', 'military');
		const seen = window as unknown as { __atBody?: string };
		new MutationObserver(() => {
			if (document.body) seen.__atBody ??= document.documentElement.dataset['theme'] ?? 'none';
		}).observe(document, { childList: true, subtree: true });
	});
	await page.goto('/login');
	await expect(page.getByLabel('Username')).toBeVisible();
	expect(await page.evaluate(() => (window as unknown as { __atBody?: string }).__atBody)).toBe(
		'military'
	);
});

test('WEB-T12: with no choice, the page follows the device', async ({ page }) => {
	await page.emulateMedia({ colorScheme: 'light' });
	await page.goto('/login');
	await expect(button(page, 'Match system')).toBeVisible();
	const light = await look(page);
	await page.emulateMedia({ colorScheme: 'dark' });
	const dark = await look(page);
	expect([light.theme, dark.theme]).toEqual([null, null]);
	expect(dark.colour).not.toBe(light.colour);
	await choose(page, 'Light');
	expect(await look(page)).toEqual({ theme: 'light', colour: light.colour });
});

test('WEB-T12, UI-011: the menu works from the keyboard', async ({ page }) => {
	await signIn(page);
	await page.goto('/devices');
	await settled(page);
	const item = (name: string) => page.getByRole('menuitemradio', { name, exact: true });
	await button(page, 'Match system').focus();
	await page.keyboard.press('ArrowDown');
	await expect(item('Match system')).toBeFocused();
	await expect(item('Match system')).toHaveAttribute('aria-checked', 'true');
	await page.keyboard.press('ArrowDown');
	await expect(item('Light')).toBeFocused();
	await page.keyboard.press('End');
	const last = (await themes(page)).at(-1) ?? '';
	await expect(item(last)).toBeFocused();
	await page.keyboard.press('Escape');
	await expect(page.getByRole('menu', { name: 'Theme' })).toBeHidden();
	await expect(button(page, 'Match system')).toBeFocused();
	expect((await look(page)).theme).toBeNull();

	await page.keyboard.press('ArrowDown');
	await page.keyboard.press('End');
	await page.keyboard.press('Enter');
	await expect(button(page, last)).toBeFocused();
	expect((await look(page)).theme).toBe(await page.evaluate(() => window.theme.list.at(-1)?.id));
});

test('WEB-T12: where the browser blocks storage, there is no theme menu', async ({ page }) => {
	const errors: string[] = [];
	page.on('pageerror', (e) => errors.push(e.message));
	await page.addInitScript(() => {
		Object.defineProperty(window, 'localStorage', {
			get: () => {
				throw new DOMException('Storage is blocked', 'SecurityError');
			}
		});
	});
	await page.goto('/login');
	await expect(page.getByRole('button', { name: 'Sign in' })).toBeVisible();
	await expect(page.locator('theme-menu')).toBeHidden();
	await signIn(page);
	await page.goto('/devices');
	await settled(page);
	await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible();
	await expect(page.locator('theme-menu')).toBeHidden();
	expect((await look(page)).theme).toBeNull();
	expect(errors).toEqual([]);
});

test('WEB-T12: a graph on the page draws again in the new colours, as it was left', async ({
	page
}) => {
	// Reduced motion too: the graph once took the old page's colour there.
	await page.emulateMedia({ reducedMotion: 'reduce' });
	await signIn(page);
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/2']}?range=6h`);
	const traffic = page.locator('[data-graph="traffic"]');
	const slider = traffic.getByRole('slider');
	await expect(slider).toBeVisible();
	const line = traffic.locator('.u-legend .u-series', { hasText: 'Outbound' });
	const timeline = page.locator('.timeline');
	await expect(timeline.locator('canvas')).toBeVisible();
	await line.locator('th').click();
	await expect(line).toHaveClass(/u-off/);
	await choose(page, 'Light');
	const light = await picture(traffic);
	await slider.fill('20');
	const says = await slider.getAttribute('aria-valuetext');
	const legend = traffic.locator('.u-legend');
	const values = await legend.innerText();
	expect(values).toContain('bit/s'); // the values under the cursor
	await choose(page, 'Texas');
	// Compared here, so that a failure does not print the pictures.
	await expect.poll(async () => (await picture(traffic)) === light).toBe(false);
	const { colour } = await look(page);
	expect([await paper(traffic), await paper(timeline)]).toEqual([colour, colour]);
	await expect(line).toHaveClass(/u-off/);
	expect(await legend.innerText()).toBe(values);
	await expect(slider).toHaveValue('20');
	await expect(slider).toHaveAttribute('aria-valuetext', says ?? '');
	await choose(page, 'Light');
	await expect.poll(async () => (await picture(traffic)) === light).toBe(true);
});

test('WEB-T12, UI-018: a name in a heading keeps its letters in every theme', async ({ page }) => {
	await signIn(page);
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/2']}`);
	for (const theme of await themes(page)) {
		await choose(page, theme);
		// innerText gives the letters as they are drawn, in capitals too.
		expect(await page.locator('h1').innerText(), theme).toBe('core1 › Gi0/0/2');
	}
});

test('WEB-T12, WEB-T10: every theme comes from vakr itself, within the policy', async ({
	page,
	baseURL
}) => {
	const violations = await watchCsp(page);
	const foreign = watchOrigins(page, new URL(baseURL ?? '').origin);
	await signIn(page);
	await page.goto('/devices');
	await settled(page);
	const colours = new Set<string>();
	const all = await themes(page);
	for (const theme of all) {
		await choose(page, theme);
		colours.add((await look(page)).colour);
	}
	await page.waitForLoadState('networkidle');
	expect(colours.size).toBe(all.length);
	expect(await violations()).toEqual([]);
	expect(foreign).toEqual([]);

	for (const [name, type] of [
		['theme.js', 'text/javascript'],
		['themes.css', 'text/css'],
		['backdrop-grain.svg', 'image/svg+xml']
	]) {
		const answer = await page.request.get(`/themes/${name}`);
		expect(answer.status(), name).toBe(200);
		const h = answer.headers();
		expect(h['content-type'], name).toContain(type);
		// The names stay when the files change, so a browser asks each time.
		expect(h['cache-control'], name).toBe('no-cache');
		expect(h['content-encoding'], name).toMatch(/^(br|gzip)$/);
	}
});

test('WEB-T12, UI-013: a kiosk display takes the theme chosen at its setup, and has no menu', async ({
	page,
	request
}) => {
	const menus = page.locator('theme-menu');
	await page.emulateMedia({ colorScheme: 'dark' });
	await setUp(page, (await newToken(request)).token);
	await page.goto('/kiosk/wan');
	await shown(page);
	await expect(menus).toHaveCount(0);
	const device = await look(page);
	expect(device.theme).toBeNull();

	await page.goto('/kiosk/setup');
	await choose(page, 'Light');
	await page.goto('/kiosk/wan');
	await shown(page);
	await expect(menus).toHaveCount(0);
	const chosen = await look(page);
	expect(chosen.theme).toBe('light');
	expect(chosen.colour).not.toBe(device.colour);
});
