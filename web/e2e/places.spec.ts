/**
 * Where a page is, as links; Previous and Next through the list that a person came from; and a search
 * with one hit (12.1, UI-009, UI-017; Appendix E.62 #19 to #22).
 *
 * @packageDocumentation
 */
import { expect, fixtures, settled, signIn, test } from './support.ts';

test('E.62 #19, #20: region, site, device and interface are links, and the range goes along', async ({
	page
}) => {
	const fx = fixtures();
	await signIn(page);
	await page.goto(`/interfaces/${fx.interfaces['core1/Gi0/0/1']}?range=7d`);
	await settled(page);
	const place = page.getByRole('navigation', { name: 'Place' });
	await expect(place.getByRole('listitem')).toHaveText([
		'Americas > Central',
		'Dallas DC1',
		'core1',
		'Gi0/0/1'
	]);
	await expect(place.getByText('Gi0/0/1')).toHaveAttribute('aria-current', 'page');
	await place.getByRole('link', { name: 'core1' }).click();
	await expect(page).toHaveURL(new RegExp(`/devices/${fx.devices['core1']}\\?range=7d$`));
	await place.getByRole('link', { name: 'Dallas DC1' }).click();
	await expect(page).toHaveURL(new RegExp(`/sites/${fx.sites['Dallas DC1']}\\?range=7d$`));
	await expect(page.getByRole('heading', { level: 1 })).toHaveText('Dallas DC1');
	await settled(page);
	// The graphs beside the list have the range too, and hand it on.
	await page.getByRole('link', { name: 'Open device' }).click();
	await expect(page).toHaveURL(/\?range=7d$/);
	await place.getByRole('link', { name: 'Americas > Central' }).click();
	await expect(page).toHaveURL(new RegExp(`/sites#region-${fx.regions['Central']}$`));
	await expect(page.locator(`#region-${fx.regions['Central']}`)).toBeInViewport();
	await expect(page.locator(`#region-${fx.regions['Central']}`)).toHaveClass(/t-selected/);
	// A site's name in the list of sites opens its page.
	await page.getByRole('link', { name: 'Austin', exact: true }).click();
	await expect(page).toHaveURL(new RegExp(`/sites/${fx.sites['Austin']}$`));
	await expect(place.getByRole('listitem')).toHaveText(['Austin']); // in no region
});

test('E.62 #19, UI-011: a notice above the page covers no link of the place', async ({ page }) => {
	const { devices } = fixtures();
	await signIn(page);
	await page.goto(`/devices/${devices['core1']}`); // a collector of the seed is silent
	await settled(page);
	const notice = await page.locator('[data-state="partial"]').first().boundingBox();
	const place = await page.getByTestId('places').boundingBox();
	expect(place?.y).toBeGreaterThanOrEqual((notice?.y ?? 0) + (notice?.height ?? 0));
	expect(notice?.y).toBeGreaterThan(48); // and the notice is clear of the menu
});

test('E.62 #21: Previous and Next go through the list that the person came from', async ({
	page
}) => {
	const fx = fixtures();
	await signIn(page);
	await page.goto(`/devices/${fx.devices['access2']}`);
	await settled(page);
	const steps = page.getByRole('navigation', { name: 'The list you came from' });
	await expect(steps).toHaveCount(0); // opened by its address

	await page.goto('/devices?sort=name');
	await settled(page);
	await page.getByRole('link', { name: 'access2', exact: true }).click();
	await expect(steps).toContainText('Devices, 1 of 10');
	await expect(steps.getByRole('link', { name: /Previous/ })).toHaveCount(0);
	await steps.getByRole('link', { name: /Next/ }).click();
	await expect(page.getByRole('heading', { level: 1 })).toHaveText('access10');
	await expect(steps).toContainText('Devices, 2 of 10');
	await steps.getByRole('link', { name: 'Devices' }).click();
	await expect(page).toHaveURL(/\/devices\?sort=name$/);

	// Another list, in its own order: the site's worst first.
	await page.goto(`/sites/${fx.sites['Austin']}`);
	await settled(page);
	await page.getByRole('link', { name: 'Open device' }).click();
	await expect(steps).toContainText('Worst first at Austin, 1 of 6');
	await steps.getByRole('link', { name: /Next/ }).click();
	await expect(page.getByRole('heading', { level: 1 })).toHaveText('branch9');

	// The interfaces of a device, and the range goes along.
	await page.goto(`/devices/${fx.devices['core1']}`);
	await settled(page);
	await page
		.locator('table:has(caption:text("Primary interfaces"))')
		.getByRole('link', { name: 'Te1/0/1' })
		.click();
	await expect(steps).toContainText('Interfaces of core1, 2 of 4');
	await page.getByRole('button', { name: '6h', exact: true }).click();
	await steps.getByRole('link', { name: /Next/ }).click();
	await expect(page).toHaveURL(
		new RegExp(`/interfaces/${fx.interfaces['core1/Te1/0/2']}\\?range=6h$`)
	);
});

test('E.62 #21, S-9: a device that was opened by a search or by its address has no such buttons', async ({
	page
}) => {
	const { devices } = fixtures();
	await signIn(page);
	const steps = page.getByRole('navigation', { name: 'The list you came from' });
	const title = page.getByRole('heading', { level: 1 });
	await page.goto('/devices?sort=name');
	await settled(page);
	await page.getByRole('link', { name: 'access2', exact: true }).click();
	await steps.getByRole('link', { name: /Next/ }).click();
	await expect(steps).toContainText('Devices, 2 of 10');
	const box = page.getByLabel('Search devices, interfaces, sites, circuits');
	await box.fill('branch7'); // it is in that list too
	await box.press('Enter');
	await expect(title).toHaveText('branch7');
	await expect(steps).toHaveCount(0);
	await page.goto(`/devices/${devices['branch9']}`);
	await expect(title).toHaveText('branch9');
	await expect(steps).toHaveCount(0);
	// Back, and a reload, come to a page that was opened from the list.
	await page.goBack();
	await page.goBack();
	await expect(title).toHaveText('access10');
	await expect(steps).toContainText('Devices, 2 of 10');
	await page.reload();
	await expect(steps).toContainText('Devices, 2 of 10');
	await page.goBack();
	await expect(title).toHaveText('access2');
	await expect(steps).toContainText('Devices, 1 of 10');
});

test('E.62 #21: what was opened or said on one device does not follow to the next', async ({
	page
}) => {
	await signIn(page);
	await page.goto('/devices?sort=name');
	await settled(page);
	await page.getByRole('link', { name: 'access2', exact: true }).click();
	const steps = page.getByRole('navigation', { name: 'The list you came from' });
	// Both devices are in the page's memory, so the second one shows at once.
	await steps.getByRole('link', { name: /Next/ }).click();
	await expect(page.getByRole('heading', { level: 1 })).toHaveText('access10');
	await steps.getByRole('link', { name: /Previous/ }).click();
	await expect(page.getByRole('heading', { level: 1 })).toHaveText('access2');
	await page.getByRole('button', { name: 'Set state' }).click();
	await page.getByRole('button', { name: 'Show other interfaces' }).click();
	await page.getByRole('button', { name: /^Change comment of/ }).click();
	await page.getByLabel('Comment of access2', { exact: true }).fill('for the next');
	await page.keyboard.press('Enter');
	await expect(page.getByTestId('value-saved')).toContainText('Comment saved.');
	await steps.getByRole('link', { name: /Next/ }).click();
	await expect(page.getByRole('heading', { level: 1 })).toHaveText('access10');
	await expect(page.getByTestId('device-line')).toContainText('e2e fixture: ok');
	await expect(page.getByTestId('value-saved')).toHaveCount(0);
	await expect(page.getByRole('button', { name: 'Set state' })).toHaveAttribute(
		'aria-expanded',
		'false'
	);
	await expect(page.getByRole('button', { name: 'Show other interfaces' })).toBeVisible();
});

test('E.62 #22: a search with one hit opens it, and Back leads to where it began', async ({
	page
}) => {
	const fx = fixtures();
	await signIn(page);
	await page.goto('/wan');
	await settled(page);
	const box = page.getByLabel('Search devices, interfaces, sites, circuits');
	await box.fill('branch7');
	await box.press('Enter');
	await expect(page).toHaveURL(new RegExp(`/devices/${fx.devices['branch7']}$`));
	await expect(page.getByTestId('announcer')).toHaveText('One hit: branch7.');
	await page.goBack();
	await expect(page).toHaveURL(/\/wan$/);
	await box.fill('Austin');
	await box.press('Enter');
	await expect(page).toHaveURL(new RegExp(`/sites/${fx.sites['Austin']}$`));
	// Several hits are a list, as before.
	await box.fill('branch');
	await box.press('Enter');
	await expect(page).toHaveURL(/\/search\?q=branch$/);
	await settled(page);
	await expect(page.locator('ul.hits li')).not.toHaveCount(1);
});
