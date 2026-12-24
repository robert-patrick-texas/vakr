/**
 * What the pages of a device and an interface say when a part of them cannot be read, is still on
 * its way, or is old (UI-014, UI-015, TIME-006, DISC-008; Appendix E.58 #2, #3, #8), and on paper.
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { expect, fixtures, openPart, rewrite, settled, signIn, test } from './support.ts';

test.beforeEach(async ({ page }) => signIn(page));

/**
 * The line of a closed part.
 *
 * @param page - The page.
 * @param title - The part's heading.
 * @returns The line.
 */
const line = (page: Page, title: string) => page.locator(`details[data-part="${title}"] > summary`);

/** The reads behind the parts of the two pages, besides the page's own. */
const PARTS =
	/\/(identity-reviews|annotation|record|hardware|operations|history\/(errors|utilization))$/;

/**
 * Let the reads behind the parts fail, as when the database does not answer.
 *
 * @param page - The page, before it opens.
 */
async function failParts(page: Page): Promise<void> {
	const envelope = { code: 'unavailable', message: 'the database is busy', request_id: 'e2e' };
	await page.route('**/api/v1/**', (route) =>
		PARTS.test(new URL(route.request().url()).pathname)
			? route.fulfill({ status: 503, json: { ...envelope, fields: [] } })
			: route.fallback()
	);
}

test('E.58 #3: a device never says "none" for a part that could not be read', async ({ page }) => {
	await failParts(page);
	await page.goto(`/devices/${fixtures().devices['core1']}?range=6h`);
	for (const title of ['Identity reviews', 'Rediscovery', 'Hardware'])
		await expect(line(page, title)).toContainText('could not be read', { timeout: 20_000 });
	await openPart(page, 'Identity reviews');
	const reviews = page.locator('details[data-part="Identity reviews"]');
	await expect(reviews.getByRole('alert')).toContainText('Backend unavailable');
	await expect(reviews).not.toContainText('No interface of this device waits');
	// The comment comes with the device itself, and the state box says why it is empty.
	await expect(page.getByTestId('device-line')).toContainText('comment: e2e fixture: ok');
	await page.getByRole('button', { name: 'Set state' }).click();
	await expect(page.locator('#state-box').getByRole('alert')).toContainText('Backend unavailable');
});

test('E.58 #3: an interface never says "none" for a part that could not be read', async ({
	page
}) => {
	await failParts(page);
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?range=6h`);
	const tags = page.getByTestId('interface-line');
	await expect(tags).toContainText('tags could not be read', { timeout: 20_000 });
	await expect(line(page, 'Classification')).toContainText('could not be read');
	const use = page.locator('[data-figure="Largest use"]');
	await expect(use).toContainText('could not be read');
	await expect(page.getByTestId('no-numbers')).toHaveText([
		'Use of capacity: could not be read.',
		'Errors: could not be read.'
	]);
});

test('E.58 #3: a part whose answer is on its way says "loading", never "none"', async ({
	page
}) => {
	let go = (): void => undefined;
	const held = new Promise<void>((resolve) => (go = resolve));
	await page.route('**/api/v1/identity-reviews?**', async (route) => {
		await held;
		return route.fallback();
	});
	await page.goto(`/devices/${fixtures().devices['core1']}?range=6h`);
	await expect(line(page, 'Identity reviews')).toHaveText(/Identity reviews\s*loading/);
	go();
	await expect(line(page, 'Identity reviews')).toHaveText(/Identity reviews\s*none open/);
});

test('E.58 #2, TIME-006: old values in the first strip say that they are old', async ({
	page,
	degraded
}) => {
	const figure = (name: string) => page.locator(`[data-figure="${name}"]`);
	const up = figure('Interfaces up');
	await page.goto(`/devices/${fixtures().devices['core1']}?range=6h`);
	await settled(page);
	await expect(up).toHaveText(/30\/30\s*active \/ total/);
	await page.goto(`/devices/${fixtures().devices['branch9']}?range=1h`); // its last poll is old
	await settled(page);
	for (const name of ['Loss', 'Delay, median', 'Jitter', 'SNMP', 'Agent up'])
		await expect(figure(name).locator('.value')).toHaveText(/\(stale\)$/);
	// The count of ports comes from the inventory, so without telemetry it is the last one known.
	await signIn(page, 'e2e-admin', degraded.url);
	await page.goto(`${degraded.url}/devices/${degraded.fixtures.devices['core1']}`);
	await settled(page);
	await expect(up).toHaveText(/30\/30\s*last known/);
	await expect(up.locator('.value')).toHaveClass(/faint/);
});

test('E.58 #3: the Hardware line gives the reason, and compares only what was read', async ({
	page,
	joined
}) => {
	await signIn(page, 'e2e-admin', joined.url);
	const { devices } = joined.fixtures;
	await page.goto(`${joined.url}/devices/${devices['access2']}`); // from hirdir, never read
	await settled(page);
	await expect(line(page, 'Hardware')).toContainText('model not read yet');
	await expect(line(page, 'Hardware')).not.toContainText('no difference');
	await page.goto(`${joined.url}/devices/${devices['edge-b']}`); // answers no ENTITY-MIB
	await settled(page);
	await expect(line(page, 'Hardware')).not.toContainText('not read yet');
	type Reasons = { reasons: Record<string, string>; pid: string | null };
	await rewrite(page, /\/hardware$/, (json: { identity: Reasons; model: Reasons }) => {
		json.identity = { ...json.identity, pid: null, reasons: { pid: 'read_failed' } };
		json.model = { ...json.model, pid: null, model_name: null, reasons: {} } as never;
	});
	await page.reload();
	await settled(page);
	await expect(line(page, 'Hardware')).toContainText('model read failed');
});

test('E.58 #8: a retired device offers its state to read, and no choice', async ({ page }) => {
	await page.goto(`/devices/${fixtures().devices['old-rtr']}`);
	await settled(page);
	await expect(page.getByRole('button', { name: 'Set state' })).toHaveCount(0);
	await page.getByRole('button', { name: 'State', exact: true }).click();
	await expect(page.getByTestId('state-in-force')).toBeVisible();
	await expect(page.getByLabel('vakr state')).toHaveCount(0);
});

test('E.58 #3: paper has every part, and the screen has them closed again', async ({ page }) => {
	const open = () =>
		page.evaluate(() => {
			const parts = [...document.querySelectorAll<HTMLDetailsElement>('details[data-part]')];
			return [parts.filter((p) => p.open).length, parts.length];
		});
	for (const path of [
		`/devices/${fixtures().devices['core1']}?range=6h`,
		`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?range=6h`
	]) {
		await page.goto(path);
		await settled(page);
		await page.locator('details[data-part]').first().locator('> summary').click();
		await page.evaluate(() => {
			addEventListener('beforeprint', () => {
				const parts = [...document.querySelectorAll<HTMLDetailsElement>('details[data-part]')];
				document.body.dataset['printed'] = String(parts.every((p) => p.open));
			});
		});
		await page.pdf(); // the browser's own print, with its events
		await expect(page.locator('body')).toHaveAttribute('data-printed', 'true');
		const [opened, all] = await open();
		expect([opened, (all ?? 0) > 4], path).toEqual([1, true]); // the one that a person opened
	}
});
