/**
 * The list of a site tells its devices apart, whatever their names, and never calls a device OK that nobody
 * polls (UI-005, UI-011, UI-014; Appendix E.62 #10 and #14).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { seen } from './real-names.ts';
import type { Server } from './servers.ts';
import { OPERATOR, expect, rewrite, settled, signIn, test } from './support.ts';

interface Row {
	name: string;
	key_device: boolean;
	status: { label: string; bucket: string };
	latency: object;
}
const list = (page: Page) => page.getByRole('list', { name: 'Devices' });
const devices = (page: Page) => list(page).locator('.device');

/**
 * Open the site with 47 devices, with its rows changed.
 *
 * @param page - The page.
 * @param campus - Its server.
 * @param change - Changes the rows in place.
 * @param query - The address's query.
 */
async function open(
	page: Page,
	campus: Server,
	change: (rows: Row[]) => void,
	query = ''
): Promise<void> {
	await signIn(page, OPERATOR, campus.url);
	await rewrite(page, /\/api\/v1\/devices$/, (json: { rows: Row[] }) => change(json.rows));
	await page.goto(`${campus.url}/sites/${campus.fixtures.sites['Houston Campus']}${query}`);
	await settled(page);
}

for (const [letters, prefix] of [
	[31, 'depot-building-07-access-sw-'],
	[49, 'depot-building-07-access-switch-floor-03-west-']
] as const)
	test(`E.62 #14, S-6: names of ${letters} letters that begin the same are told apart`, async ({
		page,
		campus
	}) => {
		await page.setViewportSize({ width: 1265, height: 640 });
		await open(page, campus, (rows) =>
			rows.forEach((r, i) => {
				r.name = `${prefix}${String(i).padStart(3, '0')}`;
				// A value from an old sample takes far more room than a fresh one.
				r.latency = { text: '1.44 ms (stale)', value: 1440, reason: null, stale: true };
			}), '?sort=name'); // prettier-ignore
		await list(page).getByRole('button', { name: /switches no trouble/ }).click(); // prettier-ignore
		await expect(devices(page).nth(20)).toBeVisible();
		const read = await seen(devices(page).locator('.name'));
		expect(new Set(read).size).toBe(read.length); // no two rows read the same
		for (const name of read) {
			expect(name).toMatch(/\d{3}$/);
			if (letters === 31) expect(name).toHaveLength(letters);
			else expect(name.length).toBeGreaterThan(25); // more than the 25 of before
		}
		// And no number stands past the edge of its row.
		const over = await devices(page).evaluateAll(
			(rows) =>
				rows.filter((row) => {
					const edge = row.getBoundingClientRect().right;
					return [...row.querySelectorAll('.num')].some(
						(n) => n.getBoundingClientRect().right > edge
					);
				}).length
		);
		expect(over).toBe(0);
		// A screen reader hears the name whole, as one word.
		const row = devices(page).nth(20);
		const name = (await row.locator('.cut').getAttribute('title')) ?? '';
		expect(name).toHaveLength(letters);
		await expect(row).toHaveAccessibleName(new RegExp(`${name}\\b`));
	});

test('E.62 #10, S-7: devices that nobody polls have a line of their own', async ({
	page,
	campus
}) => {
	const off = { color: 'gray', icon: '○', bucket: 'offline', severity: 90, row: 1 };
	await open(page, campus, (rows) =>
		rows
			.filter((r) => r.status.bucket === 'active')
			.forEach((r, i) => {
				const label = i < 4 ? 'Maintenance (collection continues)' : 'Disabled';
				if (i > 0) r.status = { ...off, label };
				r.key_device = i < 6;
			})
	);
	const lines = (await list(page).locator('.line').allTextContents()).map((t) =>
		t.replace(/\s+/g, ' ').trim()
	);
	expect(lines).toEqual([
		expect.stringMatching(/8 switches Down/),
		'▸ ○ 3 devices Maintenance (collection continues)',
		'▸ ○ 33 devices not polled: Disabled'
	]);
	await expect(list(page).getByText('Key devices, no trouble')).toHaveCount(1);
	await list(page).getByRole('button', { name: /33 devices/ }).click(); // prettier-ignore
	await expect(devices(page).last()).toContainText('Disabled');
});
