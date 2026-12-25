/**
 * The page editor loses nothing without a word: a new page, the choices of a section, and a page that someone
 * deletes (UI-011, DB-003; Appendix E.63 #9 to #12).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { makePage, section, sectionOf } from './pages-support.ts';
import { ADMIN, expect, OPERATOR, signIn, test } from './support.ts';

const add = (page: Page, kind: string) =>
	page.getByRole('region', { name: 'Add a section' }).getByRole('button', { name: kind });

/**
 * Answer the next question of the browser.
 *
 * @param page - The page.
 * @param yes - Accept it.
 * @returns The question, once it came.
 */
function answer(page: Page, yes: boolean): Promise<string> {
	return new Promise((told) => {
		page.once('dialog', (d) => {
			told(d.message());
			void (yes ? d.accept() : d.dismiss());
		});
	});
}

test('UI-011, E.63 #9: Back from a new page asks before what was typed is lost', async ({
	page,
	campus
}) => {
	await signIn(page, OPERATOR, campus.url);
	await page.goto(`${campus.url}/dashboards/new`);
	await page.getByRole('link', { name: 'A set of devices' }).click();
	const name = page.getByLabel('Name', { exact: true });
	await name.fill('Typed for minutes');
	// Another range keeps the editor, and asks nothing.
	await add(page, 'Stacked bands').click();
	const asked = answer(page, false);
	await page.goBack();
	expect(await asked).toBe('Leave this page? What you typed is not saved.');
	await expect(page).toHaveURL(/about=set/);
	await expect(name).toHaveValue('Typed for minutes');
	const again = answer(page, true);
	await page.goBack();
	await again;
	await expect(page.getByRole('link', { name: 'Any device' })).toBeVisible();
});

test('UI-011, E.63 #9: Enter takes the answer to the typed text, also when it comes late', async ({
	page,
	campus
}) => {
	await page.route('**/dashboards/choices*', async (route) => {
		await new Promise((done) => setTimeout(done, 600));
		await route.continue();
	});
	await signIn(page, OPERATOR, campus.url);
	await page.goto(`${campus.url}/dashboards/new?about=set`);
	await add(page, 'Devices on a plot').click();
	const box = page.getByRole('combobox', { name: 'Add devices' });
	await box.focus();
	await expect(page.getByRole('option', { name: /group backbone/ })).toBeVisible();
	await box.fill('hou-rtr-02');
	await page.keyboard.press('Enter');
	await expect(page.getByRole('option', { name: /group backbone/ })).toHaveCount(0);
	await expect(page.getByRole('button', { name: 'Take out device hou-rtr-02' })).toBeVisible();
	await box.fill('*-rtr-*');
	await page.keyboard.press('Enter');
	await expect(page.getByRole('button', { name: 'Take out names like *-rtr-*' })).toBeVisible();
	await expect(page.getByRole('button', { name: /^Take out/ })).toHaveCount(2);
});

test('E.63 #9, #23: the circuits of a site are added, and more than four are refused in words', async ({
	page,
	campus
}) => {
	await signIn(page, ADMIN, campus.url);
	await page.goto(`${campus.url}/dashboards/new?about=set`);
	await add(page, 'Stacked bands').click();
	const bands = page.locator('[data-widget="bands"]');
	const chosen = bands.getByRole('button', { name: /^Take out/ });
	const from = bands.getByLabel('or the WAN circuits of');
	const said = bands.getByTestId('circuits-said');
	await from.selectOption({ label: 'Dallas DC1 (Americas > Central)' });
	await expect(said).toHaveText('Added 2 circuits of Dallas DC1 (Americas > Central).');
	const first = await chosen.first().getAttribute('aria-label');
	await bands.getByRole('combobox', { name: 'Add a circuit' }).fill('edge-a');
	await page.getByRole('option', { name: /edge-a Gi0\/0\/0/ }).click();
	await expect(chosen).toHaveCount(3);
	// Houston has two more: they do not fit, so nothing changes, and the page says why.
	await from.selectOption({ label: 'Houston Campus (Americas > Central)' });
	await expect(said).toContainText(
		'has 2 WAN circuits to add, and there is room for 1 of at most 4'
	);
	await expect(chosen).toHaveCount(3);
	await expect(chosen.first()).toHaveAttribute('aria-label', first ?? '');
	await from.selectOption({ label: 'Dallas DC1 (Americas > Central)' });
	await expect(said).toContainText('are chosen already');
});

test('E.63 #9: a change of the rule or of the drawing hides no choice, and loses none', async ({
	page,
	campus
}) => {
	const devices = [{ by: 'pattern', text: 'hou-*', without: false }];
	const made = await makePage(page, campus.url, [
		section('interface_table', 'Table', { which: 'all', devices }),
		section('devices', 'Plot', { look: 'radar', per_site: 'one' })
	]);
	await page.goto(`${campus.url}/dashboards/${made.id}/edit`);
	const table = sectionOf(page, 'Table');
	const rule = table.locator('label', { hasText: /^\s*Interfaces/ }).locator('select');
	await rule.selectOption('One by one');
	await expect(table.getByRole('combobox', { name: 'Add an interface' })).toBeVisible();
	await rule.selectOption('Every one');
	await expect(table.getByRole('button', { name: 'Take out names like hou-*' })).toBeVisible();

	const plot = sectionOf(page, 'Plot');
	await plot.scrollIntoViewIfNeeded();
	const sites = plot.getByLabel('Of each site');
	await expect(sites).toHaveValue('one');
	await plot.getByLabel('Show as').selectOption('Squares');
	await expect(sites).toHaveCount(0); // squares show the state of every device (E.63 #4)
	const houston = plot.getByRole('group', { name: /Houston Campus/ });
	await expect(houston.locator('[data-says]')).toHaveCount(47);
});

test('DB-003, E.63 #12: a page that someone deleted can be saved as a new one', async ({
	page,
	campus
}) => {
	const made = await makePage(page, campus.url, [section('note', 'Note', { text: 'Before' })]);
	await page.goto(`${campus.url}/dashboards/${made.id}/edit`);
	await page.getByLabel('Your words').fill('Typed after it was gone');
	const gone = await page.request.delete(`${campus.url}/api/v1/dashboards/${made.id}`, {
		headers: made.csrf
	});
	expect(gone.status()).toBe(204);
	await page.getByRole('button', { name: 'Save', exact: true }).click();
	const outcome = page.getByTestId('editor-outcome');
	await expect(outcome).toHaveText(
		'Someone deleted this page, so nothing was saved. What you typed is still here.'
	);
	await expect(page.getByRole('button', { name: 'Delete page' })).toHaveCount(0);
	await page.getByRole('button', { name: 'Save mine as a new page' }).click();
	await expect(page.locator('h1')).toHaveText(`${made.name}, mine`);
	await expect(page.locator('.note')).toHaveText('Typed after it was gone');
});
