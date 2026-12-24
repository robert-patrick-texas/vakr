/**
 * A device's Hardware part: what the device reports beside what hirdir declares (ADR-038,
 * META-001, DISC-008, E.46).
 *
 * Every test uses the `hirdir` server. `core1` is a stack of three from hirdir, which records
 * switch 2 with another serial number and names another model; its switch 3 went and came back
 * (30 changes), and its interface `StackPort1/1` has a stack port's ifIndex. `edge-a` is a
 * router with one chassis; `edge-b` answers no ENTITY-MIB. The node holds the contract's example
 * catalog (`tests/e2e/hardware.py`). The serial numbers are made up.
 *
 * @packageDocumentation
 */
import AxeBuilder from '@axe-core/playwright';
import { expect, moreFilters, OPERATOR, openPart, settled, signIn, test } from './support.ts';

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

test('META-001, ADR-038: a stack shows its members and marks the one difference', async ({
	page,
	joined
}) => {
	await signIn(page, OPERATOR, joined.url);
	await page.goto(`${joined.url}/devices/${joined.fixtures.devices['core1']}`);
	await settled(page);
	const part = page.getByTestId('hardware');
	await expect(part.getByRole('heading', { name: 'Hardware' })).toBeVisible();
	await expect(part.locator('summary')).toContainText('2 differences to hirdir'); // closed, too
	await openPart(page, 'Hardware');
	const compare = part.getByTestId('hardware-compare');
	await expect(compare.locator('thead')).toContainText('hirdir');
	const form = compare.locator('[data-row="Form"] td');
	await expect(form.nth(0)).toHaveText('stack');
	await expect(form.nth(1)).toHaveText('stack');
	// A blank maker: the vendor that vakr recognizes stands in (E.47 #4).
	await expect(compare.locator('[data-row="Vendor"] td').nth(0)).toHaveText('Cisco');
	await expect(compare.locator('[data-row="Vendor"] td').nth(1)).toHaveText('Cisco');
	await expect(compare.locator('[data-row="Serial"]')).toContainText('FOC0000A101');
	await expect(compare.getByText('Differs')).toHaveCount(1); // only the model hirdir names
	await expect(compare.locator('[data-row="Model"]')).toContainText('Differs');
	const members = part.getByTestId('hardware-members');
	await expect(members.locator('tbody tr')).toHaveCount(3);
	await expect(members.locator('[data-member="1"]')).toContainText('master');
	await expect(members.locator('[data-member="1"]')).toContainText('Yes');
	const two = members.locator('[data-member="2"]');
	await expect(two).toContainText('FOC0000A102');
	await expect(two).toContainText('Differs');
	await expect(two).toContainText('(hirdir: FOC0000Z102)');
	await expect(members.getByText('Differs')).toHaveCount(1);
	// The Summary alone shows the stored system group, as text (DISC-004, E.52, E.55 #18).
	await expect(part).not.toContainText('stack-1.example.net');
	const summary = page.getByTestId('device-facts');
	await expect(summary.locator('dt:text-is("System name") + dd')).toHaveText('stack-1.example.net');
	await expect(summary.locator('dt:text-is("Object ID") + dd')).toHaveText(
		/^1\.3\.6\.1\.4\.1\.9\./
	);
	const scan = await new AxeBuilder({ page }).include('[data-testid="hardware"]').withTags(TAGS);
	expect((await scan.analyze()).violations).toEqual([]);
});

test('DISC-008: a device with no ENTITY-MIB shows a dash and the reason, never a blank', async ({
	page,
	joined
}) => {
	await signIn(page, OPERATOR, joined.url);
	await page.goto(`${joined.url}/devices/${joined.fixtures.devices['edge-b']}`);
	await settled(page);
	const compare = page.getByTestId('hardware-compare');
	await expect(compare.locator('thead')).not.toContainText('hirdir'); // vakr's own device
	for (const row of ['Form', 'PID', 'Serial']) {
		await expect(compare.locator(`[data-row="${row}"] td`).first()).toHaveText('— (not supported)');
	}
	// No maker in ENTITY-MIB: the vendor that vakr recognizes by sysObjectID stands in (E.47 #4).
	await expect(compare.locator('[data-row="Vendor"] td').first()).toHaveText('Cisco');
	await expect(compare.locator('[data-row="Members"]')).toContainText('—');
	await expect(page.getByTestId('hardware-members')).toHaveCount(0);
	const contact = page.getByTestId('device-facts').locator('dt:text-is("Contact") + dd');
	await expect(contact).toHaveText('— (not found)'); // the Summary gives the reason too (E.52)
	await page.goto(`${joined.url}/devices/${joined.fixtures.devices['edge-a']}`);
	await settled(page);
	await expect(page.getByTestId('hardware-compare').locator('[data-row="PID"]')).toContainText(
		'C8300-1N1S-6T'
	);
});

test('META-001, E.46 #65: a stack port is named by its interface, else by its ifIndex', async ({
	page,
	joined
}) => {
	await signIn(page, OPERATOR, joined.url);
	await page.goto(`${joined.url}/devices/${joined.fixtures.devices['core1']}`);
	await settled(page);
	await openPart(page, 'Hardware');
	const ports = page.getByTestId('hardware-ports');
	await expect(ports.getByText('Stack ports')).toBeVisible();
	await expect(ports.locator('tbody tr')).toHaveCount(6);
	const named = ports.locator('[data-port="63"]');
	await expect(named.locator('th')).toHaveText('StackPort1/1');
	await expect(named.locator('td').nth(0)).toHaveText('1');
	await expect(named.locator('td').nth(1)).toHaveText('up');
	const other = ports.locator('[data-port="64"]');
	await expect(other.locator('th')).toHaveText('ifIndex 64');
	await expect(other.locator('td').nth(0)).toHaveText('— (not found)');
	await page.goto(`${joined.url}/devices/${joined.fixtures.devices['edge-a']}`);
	await settled(page);
	await openPart(page, 'Hardware');
	await expect(page.getByTestId('hardware-compare')).toBeVisible();
	await expect(page.getByTestId('hardware-ports')).toHaveCount(0);
});

test('E.46 #64: the changes show the newest 10, then all', async ({ page, joined }) => {
	await signIn(page, OPERATOR, joined.url);
	await page.goto(`${joined.url}/devices/${joined.fixtures.devices['core1']}`);
	await settled(page);
	const part = await openPart(page, 'Hardware changes');
	await expect(part.locator('summary')).toContainText('30, newest 2026-12-0');
	const changes = page.getByTestId('hardware-changes');
	await expect(changes.locator('tbody tr')).toHaveCount(10);
	await expect(changes.locator('tbody tr').first()).toContainText('2026-12-0');
	const serial = changes.locator('tbody tr', { hasText: 'serial_num' }).first();
	await expect(serial.locator('td').nth(4)).toHaveText('—'); // it came back: no value before
	await expect(serial.locator('td').nth(5)).toHaveText('FOC0000A103');
	await page.getByRole('button', { name: 'Show all 30' }).click();
	await expect(changes.locator('tbody tr')).toHaveCount(30);
	await expect(changes.getByText('— (left blank)')).toHaveCount(2); // the stack's blank maker
	const scan = await new AxeBuilder({ page })
		.include('[data-part="Hardware changes"]')
		.withTags(TAGS);
	expect((await scan.analyze()).violations).toEqual([]);
	await page.getByRole('button', { name: 'Show the newest 10' }).click();
	await expect(changes.locator('tbody tr')).toHaveCount(10);
	await page.goto(`${joined.url}/devices/${joined.fixtures.devices['edge-a']}`);
	await settled(page);
	await expect(page.getByTestId('hardware-changes-none')).toHaveText('None yet.');
});

test('E.46 #67: the device list shows the hardware columns when asked', async ({
	page,
	joined
}) => {
	await signIn(page, OPERATOR, joined.url);
	await page.goto(`${joined.url}/devices`);
	await settled(page);
	const headers = page.locator('table thead th');
	await expect(headers.filter({ hasText: 'PID' })).toHaveCount(0); // off at first
	await (await moreFilters(page)).getByLabel('Show hardware').check();
	await expect(page).toHaveURL(/columns=hardware/);
	await settled(page);
	await expect(headers.filter({ hasText: 'PID' })).toHaveCount(1);
	// Two values to a cell: the vendor above the PID, the model above the serial (E.59 #1).
	const cell = async (name: string, header: RegExp) => {
		const at = (await headers.allTextContents()).findIndex((h) => header.test(h.trim())) + 1;
		const row = page.locator('table tbody tr', { hasText: name }).first();
		return row.locator(`td:nth-child(${at})`);
	};
	const vendor = /^Vendor\s*PID$/;
	await expect(await cell('core1', vendor)).toHaveText(/^—\s*\(left blank\)\s*C9300-48P$/);
	await expect(await cell('edge-b', vendor)).toHaveText(/—\s*\(not supported\)$/);
	await expect(await cell('core1', /^Model\s*Serial$/)).toHaveText(/FOC0000A101$/);
	await expect(page.getByTestId('ignored-parameters')).toHaveCount(0);
	const scan = await new AxeBuilder({ page }).include('table').withTags(TAGS);
	expect((await scan.analyze()).violations).toEqual([]);
	await page.getByLabel('Show hardware').uncheck();
	await expect(headers.filter({ hasText: 'PID' })).toHaveCount(0);
});

test('E.49 #1, #2, #7: the device list shows the recognized model and filters by it', async ({
	page,
	joined
}) => {
	await signIn(page, OPERATOR, joined.url);
	await page.goto(`${joined.url}/devices/${joined.fixtures.devices['core1']}`);
	await settled(page);
	const model = page.getByTestId('hardware-compare').locator('[data-row="Model"] td');
	await expect(model.nth(0)).toHaveText('Catalyst 9300 (C9300-48P)');
	await expect(model.nth(1)).toContainText('Catalyst 9300'); // hirdir's C9300-24P entry
	await page.goto(`${joined.url}/devices?columns=hardware`);
	await settled(page);
	const headers = page.locator('table thead th');
	const at = async (header: string) =>
		(await headers.allTextContents()).findIndex((h) => h.trim().startsWith(header)) + 1;
	const row = (name: string) => page.locator('table tbody tr', { hasText: name }).first();
	await expect(row('edge-a').locator(`td:nth-child(${await at('Model')})`)).toContainText(
		'Catalyst 8300 (C8300-1N1S-6T)'
	);
	const scan = await new AxeBuilder({ page }).include('table').withTags(TAGS);
	expect((await scan.analyze()).violations).toEqual([]);
	await row('core1').getByRole('link', { name: 'Catalyst 9300 (C9300-48P)' }).click();
	await expect(page).toHaveURL(/model=/);
	await settled(page);
	await expect(page.getByTestId('browsing')).toContainText('model Catalyst 9300 (C9300-48P)');
	await expect(page.locator('table tbody tr', { hasText: 'core1' })).toHaveCount(1);
	await expect(page.locator('table tbody tr', { hasText: 'edge-b' })).toHaveCount(1); // by OID
	await expect(page.locator('table tbody tr', { hasText: 'edge-a' })).toHaveCount(0);
	await expect(page.getByTestId('ignored-parameters')).toHaveCount(0);
});
