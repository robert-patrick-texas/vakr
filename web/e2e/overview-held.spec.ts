/**
 * The counts of the overview and the lists that they open agree, and nothing moves under the pointer at a
 * refresh (UI-005, UI-008, UI-013; Appendix E.62 #2, #4, #6 and #7).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { change } from './edit-support.ts';
import { adminCsrf } from './kiosk-support.ts';
import { expect, fixtures, moreFilters, rewrite, settled, signIn, test } from './support.ts';

const FIGURES = ['Down', 'Degraded', 'Unknown', 'Maintenance', 'OK', 'Not polled'];
interface State {
	label: string;
	bucket: string;
	count: number;
}
interface Site {
	name: string;
	states: State[];
	trouble: { name: string; status: object }[];
	trouble_total: number;
}

test('E.62 #7, S-8: each figure opens the list of the devices that it counts', async ({
	page,
	request
}) => {
	await signIn(page);
	const csrf = await adminCsrf(request);
	const path = `devices/${fixtures().devices['access2']}`;
	const read = async () =>
		((await (await request.get(`/api/v1/${path}/record`)).json()) as { version: number }).version;
	await change(request, csrf, path, { version: await read(), admin_state: 'maintenance' });
	await page.goto('/');
	await settled(page);
	const figure = (name: string) => page.locator(`[data-figure="${name}"]`);
	await expect(figure('Maintenance')).toContainText('collection continues');
	let all = 0;
	for (const name of FIGURES) {
		await page.goto('/');
		await settled(page);
		const count = Number(await figure(name).locator('.value').textContent());
		all += count;
		await figure(name).getByRole('link').click();
		await expect(page).toHaveURL(/\/devices\?state=/);
		await settled(page);
		await expect(page.locator('main table tbody tr'), name).toHaveCount(count);
	}
	expect(all).toBe(10); // no device is in two figures, and none is in no figure
	await page.goto('/devices?state=down');
	await settled(page);
	await expect(page.getByTestId('more-filters')).toContainText('1');
	const panel = await moreFilters(page);
	await expect(panel.getByRole('checkbox', { name: 'Down' })).toBeChecked();
	await panel.getByRole('checkbox', { name: 'Unknown' }).check();
	await expect(page).toHaveURL(/state=down&state=unknown/);
	await change(request, csrf, path, { version: await read(), admin_state: 'enabled' });
});

test('E.62 #4, S-8: a tile and the page of its site say the same', async ({ page }) => {
	await signIn(page);
	await page.goto('/?view=squares');
	await settled(page);
	const austin = page.locator('[data-site="Austin"]');
	await expect(austin).toContainText('2 of 6, 1 unknown');
	await austin.getByRole('link', { name: 'Austin', exact: true }).click();
	await expect(page.getByTestId('site-count')).toHaveText('2 of 6 in trouble, 1 unknown');
});

/**
 * Open the overview, whose sites change when the test says so.
 *
 * @param page - The page.
 * @param view - `names` or `squares`.
 * @param turn - Changes the sites in place.
 * @returns Makes the change, and reads the overview again.
 */
async function openTurning(
	page: Page,
	view: string,
	turn: (sites: Map<string, Site>) => void
): Promise<() => Promise<void>> {
	let turned = false;
	await rewrite(page, /\/site-summaries$/, (json: { sites: Site[] }) => {
		if (turned) turn(new Map(json.sites.map((s) => [s.name, s])));
	});
	await signIn(page);
	await page.clock.install();
	await page.goto(`/?view=${view}`);
	await settled(page);
	return async () => {
		turned = true;
		const again = page.waitForResponse((r) => r.url().includes('/site-summaries'));
		await page.clock.fastForward('00:31');
		await again;
		await page.clock.runFor(500);
	};
}

test('E.62 #2, S-9: no name moves under the pointer, and what changed says so', async ({
	page
}) => {
	const refresh = await openTurning(page, 'names', (sites) => {
		// branch3 is well again, and branch9 is down in its place.
		const austin = sites.get('Austin');
		const [down, bad] = ['branch3', 'branch9'].map((n) =>
			austin?.trouble.find((r) => r.name === n)
		);
		if (!austin || !down || !bad) return;
		austin.trouble = austin.trouble.filter((r) => r !== down);
		austin.states = austin.states.filter((s) => s.label !== (bad.status as State).label);
		bad.status = down.status;
		austin.trouble_total -= 1;
	});
	const rows = page.getByTestId('trouble-names').locator('tbody tr');
	await expect(rows.first()).toContainText('branch3');
	const before = await rows.evaluateAll((all) =>
		all.map((r) => (r as HTMLElement).dataset['device'])
	);
	await rows.first().hover();
	await refresh();
	await expect(page.locator('[data-device="branch9"]')).toContainText('Down');
	expect(await rows.evaluateAll((all) => all.map((r) => (r as HTMLElement).dataset['device']))).toEqual(before); // prettier-ignore
	await expect(rows.first()).toContainText('not in the new list');
	const held = page.getByTestId('order-held');
	await expect(held).toContainText('The order is held while you are in the list.');
	await page.mouse.move(0, 0);
	await page.clock.runFor(500);
	await expect(rows.first()).toContainText('branch9');
	await expect(page.locator('[data-device="branch3"]')).toHaveCount(0);
	await expect(held).not.toContainText('held');
});

test('E.62 #6, S-9: no square moves under the pointer, and trouble shows where it is', async ({
	page
}) => {
	const refresh = await openTurning(page, 'squares', (sites) => {
		const [dallas, austin] = ['Dallas DC1', 'Austin'].map((n) => sites.get(n));
		const down = austin?.trouble.find((r) => r.name === 'branch3');
		const state = austin?.states.find((s) => s.label === 'Down');
		if (!dallas || !down || !state) return;
		dallas.states = [{ ...state, count: 2 }];
		dallas.trouble = ['core1', 'dist1'].map((name) => ({
			...{ ...down, name },
			device_id: fixtures().devices[name]
		}));
		dallas.trouble_total = 2;
	});
	const board = page.getByTestId('site-board');
	const tiles = () =>
		board
			.locator('[data-site]')
			.evaluateAll((all) => all.map((e) => (e as HTMLElement).dataset['site']));
	expect(await tiles()).toEqual(['Austin']);
	const square = board.locator('.calm [data-says^="Dallas DC1"]');
	const place = await square.boundingBox();
	await square.hover();
	await refresh();
	await expect(square).toHaveAttribute('data-says', /^Dallas DC1, Down/);
	expect(await square.boundingBox()).toEqual(place);
	expect(await tiles()).toEqual(['Austin']);
	await expect(board).toContainText('2 sites have trouble.');
	await page.mouse.move(0, 0);
	await page.clock.runFor(500);
	expect(await tiles()).toEqual(['Dallas DC1', 'Austin']);
});
