/**
 * Check now in the web UI: on the page of a device and for the ticked rows of the list, from every
 * collector or from one, followed to each collector's answer (MPOS-011, E.85).
 *
 * The e2e harness runs no collector, so the first test shows what the real API does with a check
 * that nobody takes, and the others answer the request and the reads themselves.
 *
 * @packageDocumentation
 */
import { answerChecks, checkPanel } from './check-support.ts';
import { OPERATOR, expect, fixtures, openPart, rewrite, settled, signIn, test } from './support.ts';

test('MPOS-011: the real API takes a check at once, and only operators see the button', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	await page.goto(`/devices/${fixtures().devices['core1']}`);
	await settled(page);
	const panel = await checkPanel(page);
	await panel.getByRole('button', { name: 'Check now' }).click();
	await expect(panel.getByTestId('check-answers')).toContainText(
		'Queued: waiting for a collector to pick it up'
	);
	await expect(panel.getByRole('button', { name: 'Check now' })).toBeDisabled();
	await rewrite(page, /\/auth\/session$/, (json: { role: string }) => (json.role = 'viewer'));
	await page.reload();
	await settled(page);
	await openPart(page, 'Collectors');
	await expect(page.getByTestId('collector-row')).toHaveCount(2);
	await expect(page.getByTestId('check-panel')).toHaveCount(0);
});

test('MPOS-011: a check from both has each collector’s answer, and is not read again', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	const served = await answerChecks(page, ['core1']);
	await page.goto(`/devices/${fixtures().devices['core1']}`);
	await settled(page);
	expect(served).toEqual([]); // nothing is read before somebody asks
	const panel = await checkPanel(page);
	const button = panel.getByRole('button', { name: 'Check now' });
	const posted = page.waitForRequest('**/api/v1/devices/check');
	await button.press('Enter');
	const request = await posted;
	expect(request.postDataJSON()).toEqual({
		devices: [fixtures().devices['core1']],
		collector: null
	});
	expect(request.headers()['x-csrf-token']).toBeTruthy();
	const east = panel.locator('tr[data-collector="east"]');
	await expect(east).toContainText('0.9 ms', { timeout: 15_000 });
	await expect(east).toContainText('12 ms');
	await expect(east).toContainText('core1, up 14 d, Cisco IOS Software');
	const west = panel.locator('tr[data-collector="west"]');
	await expect(west).toContainText('no answer to 3 pings');
	await expect(west).toContainText('no answer within 2 s');
	await expect(button).toBeEnabled();
	const reads = served.length;
	await page.waitForTimeout(2500);
	expect(served.length).toBe(reads);
	await expect(page.getByTestId('rediscovery-status')).toHaveCount(0); // a check is no discovery
});

test('MPOS-011: from one collector, the request names it', async ({ page }) => {
	await signIn(page, OPERATOR);
	await answerChecks(page, ['core1']);
	await page.goto(`/devices/${fixtures().devices['core1']}`);
	await settled(page);
	const panel = await checkPanel(page);
	await panel.getByLabel('Check from').selectOption('west');
	const posted = page.waitForRequest('**/api/v1/devices/check');
	await panel.getByRole('button', { name: 'Check now' }).click();
	expect((await posted).postDataJSON()).toEqual({
		devices: [fixtures().devices['core1']],
		collector: fixtures().collectors['west']
	});
});

test('MPOS-011, E.37: the ticked rows are checked together, and stay ticked', async ({ page }) => {
	await signIn(page, OPERATOR);
	await answerChecks(page, ['core1', 'edge-a']);
	await page.goto('/devices');
	await settled(page);
	await page.getByLabel('Select core1').check();
	await page.getByLabel('Select edge-a').check();
	const panel = await checkPanel(page);
	await panel.getByRole('button', { name: 'Check now 2' }).click();
	const rows = panel.getByTestId('check-answers').locator('tbody tr');
	await expect(rows).toHaveCount(4, { timeout: 15_000 });
	await expect(rows.nth(0)).toContainText('core1');
	await expect(rows.nth(0)).toContainText('0.9 ms');
	await expect(rows.nth(3)).toContainText('edge-a');
	await expect(rows.nth(3)).toContainText(
		"No answer of this collector: the other node can't be reached"
	);
	// The reads name these two checks, so those of other people hide none, and the button works again.
	await expect(panel.getByRole('button', { name: 'Check now 2' })).toBeEnabled();
	// A person goes on with the same devices: to set what a collector asks of them.
	await expect(page.getByTestId('bulk-devices-status')).toContainText('2 selected.');
});

test('MPOS-011: a refusal says why, and nothing is followed', async ({ page }) => {
	await signIn(page, OPERATOR);
	await page.route('**/api/v1/devices/check', (route) =>
		route.fulfill({
			status: 409,
			json: { code: 'refused', message: '1000 operations are already queued', request_id: 'x' }
		})
	);
	await page.goto(`/devices/${fixtures().devices['core1']}`);
	await settled(page);
	const panel = await checkPanel(page);
	await panel.getByRole('button', { name: 'Check now' }).click();
	await expect(panel.getByRole('alert')).toContainText('Not possible: 1000 operations');
	await expect(panel.getByTestId('check-answers')).toHaveCount(0);
});

test('UI-011: the button keeps the focus while a check runs, and asks once', async ({ page }) => {
	await signIn(page, OPERATOR);
	await answerChecks(page, ['core1']);
	await page.goto(`/devices/${fixtures().devices['core1']}`);
	await settled(page);
	let posts = 0;
	page.on('request', (r) => (posts += Number(r.url().endsWith('/devices/check'))));
	const panel = await checkPanel(page);
	const button = panel.getByRole('button', { name: 'Check now' });
	await button.press('Enter');
	await expect(button).toBeDisabled();
	await expect(button).toBeFocused();
	await page.keyboard.press('Enter');
	await expect(panel.locator('tr[data-collector="east"]')).toBeVisible({ timeout: 15_000 });
	await expect(button).toBeEnabled();
	await expect(button).toBeFocused();
	expect(posts).toBe(1);
});
