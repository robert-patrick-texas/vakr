/**
 * Collector trouble and the health checks in the web UI (OBS-002, OPS-001, E.44).
 *
 * The e2e harness runs no collector, so the trouble answer is served here: a degraded
 * collector with its reasons, and one recent problem. The health checks are the real
 * API's, run on the seeded install; an operator may not read them (403).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { OPERATOR, expect, fixtures, settled, signIn, test } from './support.ts';

const REASON = '12 collector-side failures in the last 60 s (snmp_stage2 ValidationError 12)';

/**
 * Answer the trouble read with one degraded collector and one problem.
 *
 * @param page - The page.
 * @param more - More collectors' reports, such as an old one left by a crash.
 * @returns Nothing.
 */
async function answerTrouble(page: Page, more: object[] = []): Promise<void> {
	await page.route('**/api/v1/trouble', (route) =>
		route.fulfill({
			json: {
				collectors: [
					{
						collector_id: fixtures().collectors['east'],
						state: 'degraded',
						reasons: [REASON],
						reported_at: '2026-10-21T12:00:00Z'
					},
					...more
				],
				problems: [
					{
						at: '2026-10-21T11:59:30Z',
						device: 'core1',
						what: 'snmp_stage2 ValidationError',
						count: 12
					}
				]
			}
		})
	);
}

test('E.44, E.45: the Health page shows the reasons, the recent problems, and the checks', async ({
	page
}) => {
	await signIn(page);
	await answerTrouble(page);
	await page.goto('/health');
	await settled(page);
	await expect(page.getByTestId('collector-reasons')).toContainText(`degraded: ${REASON}`);
	const row = page.getByTestId('problems').locator('tbody tr');
	await expect(row).toHaveCount(1);
	await expect(row).toContainText('core1');
	await expect(row).toContainText('snmp_stage2 ValidationError');
	const checks = page.getByTestId('checks');
	await expect(checks.locator('tr[data-check="version"]')).toBeVisible();
	await expect(checks.locator('tr[data-check="collector"]')).toBeVisible();
	await expect(checks.locator('tr[data-check="api"]')).toHaveCount(0);
});

test('E.44: the Health page shows the reasons beside a degraded state', async ({ page }) => {
	await signIn(page);
	// West reads unavailable; its last report, from before a crash, must not explain that.
	const old = {
		collector_id: fixtures().collectors['west'],
		state: 'degraded',
		reasons: ['spool critical (91% full)'],
		reported_at: '2026-10-20T12:00:00Z'
	};
	await answerTrouble(page, [old]);
	const east = fixtures().collectors['east'];
	await page.route('**/api/v1/collectors?*', async (route) => {
		const answer = await route.fetch();
		const body = (await answer.json()) as { items: { id: string; health: unknown }[] };
		for (const c of body.items) {
			if (c.id === east && c.health)
				Object.assign(c.health, {
					state: { text: 'degraded', value: 'degraded', reason: null, stale: false }
				});
		}
		await route.fulfill({ response: answer, json: body });
	});
	await page.goto('/health');
	await settled(page);
	await expect(page.locator('tr[data-collector="east"] [data-testid="reasons"]')).toHaveText(
		REASON
	);
	await expect(page.locator('tr[data-collector="west"] [data-testid="reasons"]')).toHaveCount(0);
});

test('E.44, E.45: an operator sees the recent problems but not the health checks', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	await answerTrouble(page);
	await page.goto('/health');
	await settled(page);
	await expect(page.getByRole('heading', { name: 'Collectors' })).toBeVisible();
	const row = page.getByTestId('problems').locator('tbody tr');
	await expect(row).toHaveCount(1);
	await expect(row).toContainText('core1');
	await expect(page.getByTestId('checks')).toHaveCount(0);
	const answer = await page.request.get('/api/v1/health/checks');
	expect(answer.status()).toBe(403);
});
