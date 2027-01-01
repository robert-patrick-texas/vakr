/**
 * What the choice of a collector means on the screen: the state, who polls a device, and each collector's
 * line (MPOS-009, UI-003, UI-005, UI-011; Appendix E.86).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { expect, settled, signIn, test } from './support.ts';
import type { Server } from './servers.ts';

/**
 * Open the page of a router.
 *
 * @param page - The page.
 * @param server - The server `choice`.
 * @param name - The router.
 */
async function open(page: Page, server: Server, name: string): Promise<void> {
	await signIn(page, undefined, server.url);
	await page.goto(`${server.url}/devices/${server.fixtures.devices[name]}`);
	await settled(page);
}

test('E.86 #1, #4: a device that West alone polls is not "Reachable from", and the page says who polls it', async ({
	page,
	choice
}) => {
	await open(page, choice, 'remote-rtr');
	const head = page.locator('.device-header');
	await expect(head.locator('[data-status="green"]')).toHaveText(/OK/);
	await expect(page.getByTestId('polled-by')).toHaveText('Polled by west');
	await expect(page.getByLabel('Newest figures')).toContainText('from west');
	await expect(page.getByText('Reachable from')).toHaveCount(0);
	await page.getByText('All facts').click();
	const facts = page.getByTestId('device-facts');
	await expect(facts).toContainText(/east:\s*Off/);
	await expect(facts).toContainText(/west:.*OK/);
});

test('E.86 #3, #5: Ping only gives no figures beside a collector that reads SNMP, and alone it says Ping', async ({
	page,
	choice
}) => {
	await open(page, choice, 'pinged-rtr');
	await expect(page.getByLabel('Newest figures')).toContainText('from east');
	await expect(page.getByTestId('polled-by')).toHaveCount(0);
	await page.getByText('All facts').click();
	await expect(page.getByTestId('device-facts')).toContainText(/west:\s*Ping only,.*OK/);
	await open(page, choice, 'dmz-rtr');
	await expect(page.locator('.device-header [data-status="green"]')).toHaveText(/Ping: OK/);
	await expect(page.getByTestId('polled-by')).toHaveText('Polled by west');
});

test('E.86 #4: the list names what is Off and what only pings, and nothing more where nobody chose', async ({
	page,
	choice
}) => {
	await signIn(page, undefined, choice.url);
	await page.goto(`${choice.url}/devices`);
	await settled(page);
	const row = (name: string) => page.locator('table tbody tr').filter({ hasText: name });
	await expect(row('remote-rtr').locator('.positions span')).toHaveText([
		'east: Off',
		'west: ✔ OK'
	]);
	await expect(row('pinged-rtr').locator('.positions span')).toHaveText([
		'east: ✔ OK',
		'west: Ping only, ✔ OK'
	]);
	await expect(row('core1').locator('.positions span')).toHaveText(['east: ✔ OK', 'west: ✔ OK']);
});
