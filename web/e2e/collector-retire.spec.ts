/**
 * The part Collectors of the Admin page: retire a collector that is gone, and bring it back
 * (MPOS-012, UI-011, ADR-042; Appendix E.89), and set how one starts (MPOS-013; Appendix E.90).
 *
 * The node is East. West stopped reporting an hour ago, so it can be retired. The tests share the server
 * and run one after the other; each one leaves West in use.
 *
 * @packageDocumentation
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import { make } from './edit-support.ts';
import { adminCsrf, unique } from './kiosk-support.ts';
import { OPERATOR, expect, fixtures, openPart, settled, signIn, test } from './support.ts';

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

test.describe.configure({ mode: 'serial' });

/**
 * Find the row of one collector.
 *
 * @param page - The Admin page.
 * @param position - Such as `west`.
 * @returns The row.
 */
const rowOf = (page: Page, position: string) =>
	page
		.getByTestId('collector-list')
		.locator(`tr[data-collector="${fixtures().collectors[position]}"]`);

/**
 * Open the Admin page as an admin.
 *
 * @param page - The page.
 */
async function openAdmin(page: Page): Promise<void> {
	await signIn(page);
	await page.goto('/admin');
	await settled(page);
}

test('MPOS-012, UI-011: with the keyboard alone, West is retired and restored', async ({
	page
}) => {
	await openAdmin(page);
	const [east, west] = [rowOf(page, 'east'), rowOf(page, 'west')];
	await expect(east).toContainText('(this node)');
	await expect(east).toContainText('Polls');
	await expect(east.getByRole('button', { name: /retire/i })).toHaveCount(0); // nobody retires its own
	await expect(west).toContainText('Silent since');
	await expect(west).toContainText(fixtures().collectors['west'] ?? '');

	await west.getByRole('button', { name: 'Retire west' }).focus();
	await page.keyboard.press('Enter');
	const yes = west.getByRole('button', { name: 'Yes, retire west' });
	await expect(yes).toBeFocused();
	await page.keyboard.press('Tab');
	await expect(west.getByRole('button', { name: 'Keep it' })).toBeFocused();
	await page.keyboard.press('Enter');
	await expect(west.getByRole('button', { name: 'Retire west' })).toBeFocused();
	await page.keyboard.press('Enter');
	await expect(yes).toBeFocused();
	await page.keyboard.press('Enter');
	const status = page.locator('#collectors-status');
	await expect(status).toContainText(
		/Retired west\. It is now “west \(retired \d{4}-\d\d-\d\d\)”\./
	);
	await expect(status.getByRole('listitem').first()).toContainText('systemctl disable --now');
	const spoken = page.getByTestId('announcer');
	await expect(spoken).toContainText(/sudo systemctl disable --now vakr\.target .*\.$/); // a full stop
	await expect(spoken).not.toContainText('`');
	await expect(status).toBeFocused();
	await expect(west).toContainText('Retired since');
	await expect(west).toContainText('–');

	const found = await new AxeBuilder({ page })
		.include('section[aria-labelledby="collectors-h"]')
		.withTags(TAGS)
		.analyze();
	expect(found.violations).toEqual([]);
	await west.getByRole('button', { name: /^Restore west/ }).focus();
	await page.keyboard.press('Enter');
	await expect(status).toContainText('Restored west. The choices made for it count again.');
	await expect(status.getByRole('listitem')).toContainText('sudo vakr collector add west');
	await expect(status).toBeFocused();
	await expect(west.getByRole('button', { name: 'Retire west' })).toBeVisible();
});

test('MPOS-013: an admin sets what a new device gets, and the page names the command that adds one', async ({
	page,
	request
}) => {
	const csrf = await adminCsrf(request);
	await openAdmin(page);
	const west = rowOf(page, 'west');
	const save = west.getByRole('button', { name: 'Save west' });
	const mode = west.getByLabel('What a new device gets from west');
	await expect(save).toBeDisabled();
	await mode.selectOption('Off');
	await save.focus();
	await page.keyboard.press('Enter');
	const status = page.locator('#collectors-status');
	await expect(status).toContainText('A new device gets Off from west.');
	await expect(status).toContainText('The devices of today keep what they have');
	await expect(status).toBeFocused();
	await expect(mode).toHaveValue('off');
	const made = await make(request, csrf, 'devices', {
		name: unique('e2e-new'),
		address: '198.51.100.62'
	});
	expect((made as unknown as { collectors_off: string[] }).collectors_off).toEqual(['west']);
	const east = rowOf(page, 'east');
	await east.getByLabel('What a new device gets from east').selectOption('Off');
	await east.getByRole('button', { name: 'Save east' }).click();
	await expect(page.locator('#collectors-refused')).toContainText('collector start west on');
	await expect(page.locator('#collectors-refused')).toBeFocused();
	const part = page.locator('section[aria-labelledby="collectors-h"]');
	await expect(part).toContainText('sudo vakr collector add NAME');
	await expect(part).not.toContainText('vkr_');
	await request.delete(`/api/v1/devices/${made.id}`, { headers: csrf });
	await mode.selectOption('On');
	await save.click();
	await expect(status).toContainText('A new device gets On from west.');
});

test('MPOS-013, UI-011, E.58 #18: a start mode that is not saved asks before the page is left', async ({
	page
}) => {
	await openAdmin(page);
	const asked: string[] = [];
	page.on('dialog', async (dialog) => {
		asked.push(dialog.message());
		await (asked.length > 1 ? dialog.accept() : dialog.dismiss());
	});
	await rowOf(page, 'west').getByLabel('What a new device gets from west').selectOption('Off');
	const health = page.getByRole('link', { name: 'Health', exact: true }).first();
	await health.click();
	await expect.poll(() => asked.length).toBe(1);
	await expect(page).toHaveURL(/\/admin/);
	await health.click();
	await expect(page).toHaveURL(/\/health/);
	expect(asked).toHaveLength(2);
});

test('MPOS-012, MPOS-007: no list and no device names a retired collector', async ({
	page,
	request
}) => {
	const csrf = await adminCsrf(request);
	const west = fixtures().collectors['west'] ?? '';
	const device = `/devices/${fixtures().devices['core1']}`;
	await signIn(page);
	await page.goto(device);
	await settled(page);
	await expect((await openPart(page, 'Collectors')).getByTestId('collector-row')).toHaveCount(2);
	const send = async (what: string, version: number) => {
		const url = `/api/v1/collectors/${west}/${what}`;
		const answer = await request.post(url, { data: { version }, headers: csrf });
		expect(answer.status(), await answer.text()).toBe(200);
		return ((await answer.json()) as { version: number }).version;
	};
	const records = await request.get('/api/v1/collectors/records');
	const { rows } = (await records.json()) as { rows: { id: string; version: number }[] };
	const version = await send('retire', rows.find((r) => r.id === west)?.version ?? 0);
	await page.goto(device);
	await settled(page);
	await expect((await openPart(page, 'Collectors')).getByTestId('collector-row')).toHaveCount(1);
	await page.goto('/health');
	await settled(page);
	await expect(page.locator('main')).toContainText('east (east)');
	await expect(page.locator('main')).not.toContainText(/\bwest\b/); // "Slowest" has it inside
	await send('restore', version);
});

test('MPOS-013, UI-011: a collector that waits for its first report has no age', async ({
	page
}) => {
	await signIn(page);
	const device = fixtures().devices['core1'];
	await page.route(`**/api/v1/devices/${device}*`, async (route) => {
		const answer = await route.fetch();
		const body = await answer.json();
		const west = body.row.positions.find((p: { position: string }) => p.position === 'west');
		west.status = { ...west.status, row: null, icon: '○', label: 'Waits for its first report' };
		west.age = { ...west.age, text: '—', value: null, reason: 'it has not reported yet' };
		await route.fulfill({ response: answer, json: body });
	});
	await page.goto(`/devices/${device}`);
	await settled(page);
	const rows = (await openPart(page, 'Collectors')).getByTestId('collector-row');
	const west = rows.filter({ has: page.getByRole('rowheader', { name: 'west' }) });
	await expect(west).toContainText('Waits for its first report');
	await expect(west).not.toContainText('(—');
	await expect(rows.filter({ hasNot: west }).first()).toContainText('(');
});

test('MPOS-012, UI-011: a refusal says what to do first, and keeps its room at 420 px', async ({
	page,
	request
}) => {
	const csrf = await adminCsrf(request);
	const name = unique('e2e-alone');
	const made = await make(request, csrf, 'devices', { name, address: '198.51.100.61' });
	const off = { devices: [made.id], collector: 'east', mode: 'off' };
	const set = await request.post('/api/v1/devices/collector', { data: off, headers: csrf });
	expect(set.status(), await set.text()).toBe(200);
	await page.setViewportSize({ width: 420, height: 900 });
	await openAdmin(page);
	const west = rowOf(page, 'west');
	await west.getByRole('button', { name: 'Retire west' }).click();
	await west.getByRole('button', { name: 'Yes, retire west' }).click();
	const refused = page.locator('#collectors-refused');
	await expect(refused).toContainText(`no collector would poll 1 device: ${name}`);
	await expect(refused).toContainText(`vakr device collector east on ${name}`);
	await expect(refused).toBeFocused();
	await expect(west.getByRole('button', { name: 'Retire west' })).toBeVisible();
	const root = page.locator('html');
	expect(await root.evaluate((e) => e.scrollWidth - e.clientWidth)).toBe(0); // WCAG 1.4.10
	await request.delete(`/api/v1/devices/${made.id}`, { headers: csrf });
});

test('SEC-006: an operator does not see the part', async ({ page }) => {
	await signIn(page, OPERATOR);
	await page.goto('/admin');
	await expect(page.getByRole('alert')).toContainText('This page is for admins');
	await expect(page.getByTestId('collector-list')).toHaveCount(0);
});
