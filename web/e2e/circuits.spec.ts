/**
 * A circuit's rates on the pages (META-007, RATE-008, 12.6, E.41 #12, #16): one capacity for each
 * direction where they differ, and a blank rate takes the port speed.
 *
 * The seed has: `core1` `Gi0/0/1` (ACME-1001) with 500 Mb/s down and 50 up, `core1` `Gi0/0/2`
 * (GLX-2002) with 200 each way, and `edge-a` `Gi0/0/0` (GLX-77) with a port speed of 1000 Mb/s,
 * no download rate and 40 up.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { expect, fixtures, picture, settled, signIn, test } from './support.ts';

test.beforeEach(async ({ page }) => signIn(page));

/**
 * Open an interface's page.
 *
 * @param page - The page.
 * @param name - Such as `core1/Gi0/0/1`.
 */
async function openInterface(page: Page, name: string): Promise<void> {
	await page.goto(`/interfaces/${fixtures().interfaces[name]}?range=6h`);
	await settled(page);
}

test('12.6, E.41 #16: Show capacity draws a line for each direction', async ({ page }) => {
	await openInterface(page, 'core1/Gi0/0/1');
	const traffic = page.locator('[data-graph="traffic"]');
	const box = traffic.getByRole('checkbox', { name: /^Show .*capacity/i });
	// Both pictures are taken after a redraw, so only the lines can tell them apart.
	await box.check();
	await box.uncheck();
	const without = await picture(traffic);
	await box.check();
	expect(await picture(traffic)).not.toBe(without);
	await expect(traffic.locator('.refs')).toContainText('Inbound capacity 500 Mbit/s');
	await expect(traffic.locator('.refs')).toContainText('Outbound capacity 50 Mbit/s');
});

test('META-007: the interface page says which direction each rate is', async ({ page }) => {
	const facts = page.getByRole('region', { name: 'Identity and circuit' });
	await openInterface(page, 'core1/Gi0/0/1');
	await expect(facts).toContainText('500 Mb/s down (in), 50 Mb/s up (out)');
	await expect(facts).toContainText('Internet');
	await openInterface(page, 'edge-a/Gi0/0/0');
	await expect(facts).toContainText('1,000 Mb/s down (in), 40 Mb/s up (out)');
});

test('RATE-008: lists name both capacities where they differ, and one where not', async ({
	page
}) => {
	for (const width of [375, 1400]) {
		await page.setViewportSize({ width, height: 900 });
		await page.goto('/wan');
		await settled(page);
		const unequal = page.getByRole('row', { name: /ACME-1001/ });
		await expect(unequal).toContainText('in 500 Mb/s (circuit rate)');
		await expect(unequal).toContainText('out 50.0 Mb/s (circuit rate)');
		const equal = page.getByRole('row', { name: /GLX-2002/ });
		await expect(equal).toContainText('200 Mb/s (circuit rate)');
		await expect(equal).not.toContainText('out 200 Mb/s');
		const blank = page.getByRole('row', { name: /GLX-77/ });
		await expect(blank).toContainText('(circuit port speed)');
		await expect(blank).toContainText('out 40.0 Mb/s (circuit rate)');
		await page.goto('/rankings?window=1h&wan=true');
		await settled(page);
		const ranked = page.getByRole('row', { name: /core1 Gi0\/0\/1 .*circuit rate/ });
		await expect(ranked).toContainText('in 500 Mb/s (circuit rate)');
		await expect(ranked).toContainText('out 50.0 Mb/s (circuit rate)');
		await expect(page.locator('#main')).not.toContainText(/\d\(partial\)/);
	}
});

test('META-007: search finds a circuit by either ID, and says which one matched', async ({
	page
}) => {
	for (const [id, which] of [
		['WAN-0042', 'matched enterprise circuit ID'],
		['ACME-1001', 'matched carrier circuit ID']
	] as const) {
		await page.goto(`/search?q=${id}`);
		await settled(page);
		const hit = page.getByRole('listitem').filter({ hasText: 'Circuit' });
		await expect(hit).toContainText(id);
		await expect(hit).toContainText(which);
	}
});
