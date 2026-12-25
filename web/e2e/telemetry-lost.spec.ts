/**
 * Lost telemetry is said once, whole, and in few words in each row (UI-014, UI-015, E.59 #17): a store
 * with a long reason makes no row higher than two lines.
 *
 * The `no-telemetry` server gives the pages as they are without a store. Its reason is short, so the
 * test puts the longest one that the API has in its place: a store of an older release.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { ADMIN, expect, settled, signIn, test } from './support.ts';
import type { Server } from './servers.ts';

const WHOLE =
	'telemetry unreadable: telemetry database unusable: schema 5 is older than 6; run vakr db migrate';

/**
 * Sign in to the server without telemetry, and give its answers the long reason.
 *
 * @param page - The page.
 * @param server - The server.
 */
async function olderStore(page: Page, server: Server): Promise<void> {
	await signIn(page, ADMIN, server.url);
	await page.route('**/api/v1/**', async (route) => {
		if (route.request().method() !== 'GET') return route.continue();
		const answer = await route.fetch();
		const body = (await answer.text()).replaceAll('no telemetry database yet', WHOLE);
		return route.fulfill({ response: answer, body });
	});
}

test('E.59 #17: no row repeats why the telemetry cannot be read', async ({ page, degraded }) => {
	await olderStore(page, degraded);
	await page.setViewportSize({ width: 1351, height: 640 });
	const core1 = `/devices/${degraded.fixtures.devices['core1']}`;
	for (const path of [
		'/interfaces?view=two',
		'/interfaces?view=one',
		'/wan',
		'/high-priority',
		core1
	]) {
		await page.goto(`${degraded.url}${path}`);
		await settled(page);
		await expect(page.locator('[data-state="partial"]').first(), path).toContainText(WHOLE);
		const states = page.locator('table tbody tr:has([data-link])');
		await expect(states.first()).toBeVisible();
		for (const row of (await states.all()).slice(0, 4)) {
			await expect(row, path).not.toContainText('migrate');
			await expect(row.locator('[data-link]')).toHaveAttribute('title', WHOLE);
			await expect(row.locator('[data-link]')).toContainText('Unknown');
			// One line names no reason beside the word; the row that opens has it.
			if (!path.includes('view=one')) await expect(row).toContainText('telemetry unavailable');
			expect((await row.boundingBox())?.height, path).toBeLessThanOrEqual(56);
		}
	}
	const open = page.getByRole('button', { name: /^More about/ }).first();
	await page.goto(`${degraded.url}/interfaces?view=one`);
	await open.click();
	await expect(page.locator('tr[data-more]')).toContainText('telemetry unavailable');
});

test('E.59 #17: a small graph says "Not available", with the reason in its title', async ({
	page,
	degraded
}) => {
	await olderStore(page, degraded);
	await page.goto(`${degraded.url}/wan`);
	const recent = page.locator('[data-recent="unavailable"]').first();
	await expect(recent).toHaveText('Not available');
	await expect(recent.locator('[title]')).toHaveAttribute(
		'title',
		`telemetry unavailable: ${WHOLE}`
	);
	await page.goto(`${degraded.url}/devices/${degraded.fixtures.devices['core1']}?view=graphs`);
	const card = page.locator('article.graph-card').first();
	await card.scrollIntoViewIfNeeded();
	await expect(card.locator('[data-state="partial"]')).toHaveText('Not available');
	await expect(card.locator('[data-state="partial"]')).toHaveAttribute('title', new RegExp(WHOLE));
});

test('E.59 #17: the line under the name of an interface is whole', async ({ page, degraded }) => {
	await olderStore(page, degraded);
	await page.setViewportSize({ width: 1265, height: 640 });
	await page.goto(`${degraded.url}/interfaces/${degraded.fixtures.interfaces['core1/Gi0/0/1']}`);
	await settled(page);
	const line = page.getByTestId('port-times');
	await expect(line).toHaveText('telemetry unavailable');
	await expect(line).toHaveAttribute('title', WHOLE);
	expect(await line.evaluate((e) => e.scrollWidth - e.clientWidth)).toBe(0);
	await expect(page.locator('[data-graph="traffic"] [data-state="partial"]')).toContainText(WHOLE);
});
