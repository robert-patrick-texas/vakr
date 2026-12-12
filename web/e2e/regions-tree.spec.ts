/**
 * The tree of regions and sites on the Sites page (META-014, META-015, UI-009): as seeded, without
 * regions, and with damaged data.
 *
 * The seed: `Americas` holds `Depot`, which has no code, and `Central`, which holds
 * `Dallas DC1` and the empty `North`. `inventory.toml` manages `Europe`, which holds
 * `Frankfurt`. `Illinois` has a long path and holds `Chicago Data Center 1`. `Austin` is in no
 * region.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { expect, fixtures, settled, signIn, test } from './support.ts';

/**
 * The first cell of each row of the tree, as a screen reader gets it.
 *
 * @param page - The page.
 * @returns The places, in order.
 */
async function places(page: Page): Promise<string[]> {
	const cells = await page.locator('#sites-h ~ * tbody th, #sites-h ~ * * tbody th').all();
	const texts = await Promise.all(cells.map((c) => c.textContent()));
	return texts.map((t) => (t ?? '').replace(/\s+/g, ' ').trim());
}

test('META-014, META-015: the Sites page shows the sites under their regions', async ({ page }) => {
	await signIn(page);
	await page.goto('/sites');
	await settled(page);
	expect([...new Set(await places(page))]).toEqual([
		'Region Americas',
		'Depot (Americas)',
		'Region Americas > Central',
		'Dallas DC1 (Americas > Central)',
		'Region Americas > Central > North (empty)',
		'Region Europe',
		'Frankfurt (Europe)',
		'Region North America',
		'Region North America > United States',
		'Region North America > United States > Midwest',
		'Region North America > United States > Midwest > Illinois',
		'Chicago Data Center 1 (North America > United States > Midwest > Illinois)',
		'No region',
		'Austin'
	]);
	// Each step of the tree stands further in, and the sites without a region start again.
	const left = async (name: string) =>
		Number.parseFloat(
			await page
				.locator('tbody th', { hasText: name })
				.first()
				.evaluate((e) => getComputedStyle(e).paddingLeft)
		);
	expect(await left('Depot')).toBeGreaterThan(await left('Region Europe'));
	expect(await left('Dallas DC1')).toBeGreaterThan(await left('Depot'));
	expect(await left('Austin')).toBe(await left('Frankfurt'));
	await expect(page.getByTestId('sites-without-code')).toHaveText('1 site(s) have no code.');
	await expect(page.getByRole('row', { name: /Depot/ })).toContainText('No code');
	await page.getByRole('link', { name: 'Devices: region Americas', exact: true }).click();
	await settled(page);
	await expect(page.getByTestId('browsing')).toContainText('region Americas');
	await expect(page.getByRole('link', { name: 'core1', exact: true })).toBeVisible();
});

test('META-014: without regions, the Sites page is a plain list of sites', async ({ page }) => {
	await signIn(page);
	const empty = { items: [], page: { limit: 500, next_cursor: null, total: 0 } };
	await page.route('**/api/v1/regions?**', (route) => route.fulfill({ json: empty }));
	await page.route('**/api/v1/sites?**', async (route) => {
		const answer = await route.fetch();
		const body = await answer.json();
		body.items.forEach((s: { region: null }) => (s.region = null));
		await route.fulfill({ response: answer, json: body });
	});
	await page.goto('/sites');
	await settled(page);
	expect(await places(page)).toEqual([
		'Austin',
		'Chicago Data Center 1',
		'Dallas DC1',
		'Depot',
		'Frankfurt'
	]);
	await expect(page.getByRole('columnheader', { name: 'Site', exact: true })).toBeVisible();
	const first = page.locator('tbody th').first();
	expect(await first.evaluate((e) => getComputedStyle(e).getPropertyValue('--depth'))).toBe('0');
});

test('META-014: regions in a loop stay on the page, marked, so an admin can repair them', async ({
	page
}) => {
	const fx = fixtures();
	// Only damaged data has a loop: here Central is inside North, which is inside Central.
	await page.route('**/api/v1/regions?**', async (route) => {
		const answer = await route.fetch();
		const body = await answer.json();
		const by = (name: string) => body.items.find((r: { name: string }) => r.name === name);
		by('Central').parent = { id: fx.regions['North'], name: 'North', path: 'North' };
		await route.fulfill({ response: answer, json: body });
	});
	await signIn(page);
	await page.goto('/sites');
	await settled(page);
	const row = page.getByRole('row', { name: /In a loop: choose another parent/ });
	await expect(row).toHaveCount(1);
	await expect(page.getByRole('row', { name: /Dallas DC1/ })).toBeVisible();
	expect(await places(page)).toContain('Dallas DC1 (Americas > Central)');
	await page.goto(`/sites/regions/${fx.regions['Illinois']}/edit`);
	await settled(page);
	await expect(page.getByLabel('Parent').locator('option', { hasText: 'Central' })).toHaveCount(2);
});

test('META-014, UI-011: names sixteen levels down stay whole on a narrow screen', async ({
	page
}) => {
	const items: { id: string; name: string; path: string; parent: object | null }[] = [];
	for (let n = 1; n <= 16; n++) {
		const id = `0190a3c4-0000-7000-8000-0000000000${String(n).padStart(2, '0')}`;
		const parent = items.at(-1) ?? null;
		const name = `Level ${n}`;
		items.push({ id, name, path: `${parent ? `${parent.path} > ` : ''}${name}`, parent });
	}
	await page.route('**/api/v1/regions?**', async (route) => {
		const answer = await route.fetch();
		const body = await answer.json();
		const deep = items.map((r) => ({ ...body.items[0], ...r }));
		await route.fulfill({ response: answer, json: { ...body, items: deep } });
	});
	await signIn(page);
	await page.setViewportSize({ width: 375, height: 900 });
	await page.goto('/sites');
	await settled(page);
	const rows = page.locator('tbody th');
	await expect(rows.nth(15)).toContainText('Level 16');
	// The name's own lines, not the row's height: in a wide font the mark "(empty)" beside it
	// may go to a second line, and the name is still whole.
	const lines = await rows.nth(15).evaluate((cell, name) => {
		const text = [...cell.childNodes].find(
			(n): n is Text => n instanceof Text && n.data.includes(name)
		);
		if (!text) return 0;
		const range = document.createRange();
		range.setStart(text, text.data.indexOf(name));
		range.setEnd(text, text.data.indexOf(name) + name.length);
		return range.getClientRects().length;
	}, 'Level 16');
	expect(lines).toBe(1);
});
