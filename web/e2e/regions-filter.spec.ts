/**
 * The region filter on every list, the overview's and the search's links to it, and a dashboard
 * widget that uses it (META-014, UI-004, UI-009). The seed's regions are told in `regions.spec.ts`.
 *
 * @packageDocumentation
 */
import { adminCsrf, unique } from './kiosk-support.ts';
import { expect, fixtures, settled, signIn, test, moreFilters } from './support.ts';

test('META-014, UI-009: every list filters by a region, inner regions included', async ({
	page
}) => {
	const fx = fixtures();
	await signIn(page);
	for (const [path, inside, outside] of [
		['/devices', 'core1', 'edge-b'],
		['/interfaces', 'core1', 'edge-b'],
		['/wan', 'ACME-1001', 'GLX-77'],
		['/rankings', 'core1', 'edge-b']
	] as const) {
		await page.goto(path);
		await settled(page);
		await moreFilters(page);
		const choice = page.getByRole('combobox', { name: 'Region', exact: true });
		const inUse = choice.locator('option').filter({ hasNotText: '(retired)' });
		await expect(inUse).toHaveText([
			'Any',
			'Americas',
			'Americas > Central',
			'Americas > Central > North',
			'Europe',
			'North America',
			'North America > United States',
			'North America > United States > Midwest',
			'North America > United States > Midwest > Illinois'
		]);
		await choice.selectOption('Americas');
		await expect(page).toHaveURL(new RegExp(`region=${fx.regions['Americas']}`));
		await settled(page);
		const table = page.locator('main table').first();
		await expect(table).toContainText(inside);
		await expect(table).not.toContainText(outside);
	}
	await page.goto('/');
	await settled(page);
	await page.getByRole('link', { name: 'Americas > Central', exact: true }).click();
	await expect(page).toHaveURL(new RegExp(`/devices\\?region=${fx.regions['Central']}$`));
	await page.goto('/search?q=Central');
	await settled(page);
	const hit = page.getByRole('listitem').filter({ hasText: 'Region' });
	await hit.getByRole('link', { name: 'Central' }).click();
	await expect(page).toHaveURL(new RegExp(`/devices\\?region=${fx.regions['Central']}$`));
});

test('META-014, UI-004: a dashboard widget filters by a region', async ({ page, request }) => {
	const name = unique('e2e-region-board');
	await signIn(page);
	await page.goto('/dashboards/new');
	await settled(page);
	await page.getByLabel('Name', { exact: true }).fill(name);
	await page.getByLabel('Add a widget').selectOption('device_selection');
	await page.getByRole('button', { name: 'Add', exact: true }).click();
	await page.locator('#w0-region_id').selectOption('Americas > Central');
	await page.getByRole('button', { name: 'Save' }).click();
	await expect(page).toHaveURL(/\/dashboards\/[0-9a-f-]{36}$/);
	await settled(page);
	const widget = page.locator('[data-widget="device_selection"]');
	await expect(widget).toContainText('region Americas > Central');
	await expect(widget).toContainText('core1');
	await expect(widget).not.toContainText('edge-b');
	const id = new URL(page.url()).pathname.split('/')[2] ?? '';
	const csrf = await adminCsrf(request);
	expect((await request.delete(`/api/v1/dashboards/${id}`, { headers: csrf })).ok()).toBe(true);
});
