/**
 * A box that a person types in belongs to the record that it was opened on: no refresh puts another device
 * under it (UI-011, DB-003, META-007, META-013; Appendix E.62 #11 and #23).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { OPERATOR, expect, fixtures, rewrite, settled, signIn, test } from './support.ts';

const change = (page: Page, what: string) =>
	page.getByRole('button', { name: new RegExp(`^Change ${what} of`) });
const device = (page: Page, name: string) =>
	page.getByRole('list', { name: 'Devices' }).getByRole('button', { name: new RegExp(name) });

/**
 * Note every change that the page sends, by the end of its path.
 *
 * @param page - The page.
 * @returns The list that fills.
 */
function writes(page: Page): string[] {
	const seen: string[] = [];
	page.on('request', (r) => {
		if (r.method() === 'PATCH')
			seen.push(`${new URL(r.url()).pathname.split('/').at(-1)} ${r.postData()}`);
	});
	return seen;
}

/**
 * Open the page of a site whose worst device changes when the test says so.
 *
 * @param page - The page, signed in.
 * @returns Makes edge-a the worst one, and reads the site again.
 */
async function openTurning(page: Page): Promise<() => Promise<void>> {
	let turned = false;
	type Answer = { rows: { name: string; status: object }[] };
	await rewrite(page, /\/api\/v1\/devices$/, (json: Answer) => {
		const down = json.rows.find((r) => r.name === 'branch3');
		const edge = json.rows.find((r) => r.name === 'edge-a');
		if (!turned || !down || !edge) return;
		edge.status = down.status;
		json.rows.sort((a, b) => Number(b === edge) - Number(a === edge));
	});
	await page.clock.install();
	await page.goto(`/sites/${fixtures().sites['Austin']}`);
	await settled(page);
	return async () => {
		turned = true;
		await page.clock.fastForward('00:31');
		await expect(device(page, 'edge-a')).toContainText('Down');
		await page.clock.runFor(1000);
	};
}

test('E.62 #11, S-1: a refresh never puts another device under a half-typed note', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	const sent = writes(page);
	const turn = await openTurning(page);
	const shown = page.locator('[data-glance]');
	await expect(shown).toHaveAttribute('data-glance', 'branch3'); // the worst one; nobody chose it
	for (const what of ['comment', 'tags']) {
		await change(page, what).click();
		await page.keyboard.type('half a sent');
		await page.mouse.move(0, 0); // the pointer is out of the panel; the keyboard is in the box
		if (what === 'comment') await turn();
		await expect(shown).toHaveAttribute('data-glance', 'branch3');
		await page.keyboard.press('Escape');
	}
	expect(sent).toEqual([]);
	// Once the person is gone, the worst one is shown again.
	await page.getByRole('heading', { level: 1 }).click();
	await page.clock.runFor(1000);
	await expect(shown).toHaveAttribute('data-glance', 'edge-a');
	expect(sent).toEqual([]);
});

test('E.62 #11, S-1: the panel stays while the pointer is in it, with no box open', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	const turn = await openTurning(page);
	const shown = page.locator('[data-glance]');
	await shown.hover();
	await turn();
	await expect(shown).toHaveAttribute('data-glance', 'branch3');
	await page.mouse.move(0, 0);
	await page.clock.runFor(1000);
	await expect(shown).toHaveAttribute('data-glance', 'edge-a');
});

for (const view of ['split', 'rows'])
	test(`E.62 #11, S-1: a refused text stays with its device when that one leaves the site, in ${view}`, async ({
		page
	}) => {
		await signIn(page, OPERATOR);
		const { sites, devices } = fixtures();
		let gone = false;
		await rewrite(page, /\/api\/v1\/devices$/, (json: { rows: { name: string }[] }) => {
			if (gone) json.rows = json.rows.filter((r) => r.name !== 'branch9');
		});
		await page.clock.install();
		await page.goto(`/sites/${sites['Austin']}?view=${view}&device=${devices['branch9']}`);
		await settled(page);
		const tags = page.getByLabel('Tags of branch9', { exact: true });
		await change(page, 'tags').click();
		await tags.fill('x'.repeat(200)); // a tag is far shorter
		await page.keyboard.press('Enter');
		await expect(page.getByTestId('value-refused')).toBeVisible();
		gone = true;
		await page.getByRole('heading', { level: 1 }).click(); // neither the pointer nor the keyboard is there
		await page.clock.fastForward('00:31');
		await expect(page.getByTestId('site-count')).toHaveText(/ of 5 /);
		await page.clock.runFor(1000);
		await expect(tags).toHaveValue('x'.repeat(200));
		await tags.focus();
		await page.keyboard.press('Escape');
		await page.getByRole('heading', { level: 1 }).click();
		await page.clock.runFor(1000);
		await expect(page.locator('[data-glance="branch9"]')).toHaveCount(0);
	});
