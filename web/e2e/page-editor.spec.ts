/**
 * The editor of custom pages: sections are added, moved, copied and taken off on the page itself, a
 * preview follows the typing, and devices and circuits are chosen (UI-004, UI-011, SEC-006, DASH-006;
 * Appendix E.61 #7 to #9, #18, #20, E.63 #9 to #13).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { makePage, section, sectionOf } from './pages-support.ts';
import { ADMIN, OPERATOR, expect, settled, signIn, test } from './support.ts';

const add = (page: Page, name: string) =>
	page.getByRole('button', { name: `+ ${name}`, exact: true });
// The titles of the sections, in their order.
const titles = (page: Page) => page.locator('[data-section] .title > h2').allTextContents();
/** A character that shows the text after it in another order. */
const TURNS = String.fromCharCode(0x202e);

test('E.63 #11: a section moves by keys, by buttons and with a pointer', async ({
	page,
	campus
}) => {
	const notes = ['One', 'Two', 'Three'].map((t) => section('note', t, { text: t }));
	const made = await makePage(page, campus.url, notes, {}, OPERATOR);
	await page.goto(`${campus.url}/dashboards/${made.id}/edit`);
	await expect.poll(() => titles(page)).toEqual(['One', 'Two', 'Three']);
	// The first preview changes the heights: a drag waits for it, as a person does.
	await expect(page.locator('[data-section] p.note')).toHaveCount(3);
	const handle = (title: string) =>
		page.getByRole('button', { name: new RegExp(`^Move ${title}, place`) });
	await handle('One').focus();
	await page.keyboard.press('ArrowDown');
	await expect.poll(() => titles(page)).toEqual(['Two', 'One', 'Three']);
	await expect(handle('One')).toBeFocused();
	await expect(handle('One')).toHaveAccessibleName(
		'Move One, place 2 of 3. The arrow keys move it.'
	);
	await page.getByRole('button', { name: 'Move Three up' }).click();
	await expect.poll(() => titles(page)).toEqual(['Two', 'Three', 'One']);

	// With a pointer: "Two" goes after "One", which is the last.
	const from = await handle('Two').boundingBox();
	const target = await sectionOf(page, 'One').boundingBox();
	if (!from || !target) throw new Error('nothing to drag');
	await page.mouse.move(from.x + 5, from.y + 5);
	await page.mouse.down();
	await page.mouse.move(target.x + 200, target.y + target.height - 8, { steps: 8 });
	await expect(sectionOf(page, 'One')).toHaveClass(/after/);
	await page.mouse.up();
	await expect.poll(() => titles(page)).toEqual(['Three', 'One', 'Two']);
	// Escape lets a drag go without a change.
	const again = await handle('Two').boundingBox();
	await page.mouse.move((again?.x ?? 0) + 5, (again?.y ?? 0) + 5);
	await page.mouse.down();
	await page.mouse.move(300, 300, { steps: 4 });
	await page.keyboard.press('Escape');
	await page.mouse.up();
	await expect.poll(() => titles(page)).toEqual(['Three', 'One', 'Two']);
});

test('E.63 #11: a section is copied, and one that is taken off comes back with Undo', async ({
	page,
	campus
}) => {
	const notes = ['Three', 'One', 'Two'].map((t) => section('note', t, { text: t }));
	const made = await makePage(page, campus.url, notes, {}, OPERATOR);
	await page.goto(`${campus.url}/dashboards/${made.id}/edit`);
	await sectionOf(page, 'One').getByRole('button', { name: 'Copy' }).click();
	await expect.poll(() => titles(page)).toEqual(['Three', 'One', 'One', 'Two']);
	await sectionOf(page, 'Three').getByRole('button', { name: 'Remove' }).click();
	await expect.poll(() => titles(page)).toEqual(['One', 'One', 'Two']);
	const undo = page.getByRole('button', { name: 'Undo' });
	await expect(undo).toBeFocused();
	await undo.click();
	await expect.poll(() => titles(page)).toEqual(['Three', 'One', 'One', 'Two']);
	await page.getByRole('button', { name: 'Save', exact: true }).click();
	await expect(page).toHaveURL(new RegExp(`/dashboards/${made.id}$`));
	await expect.poll(() => titles(page)).toEqual(['Three', 'One', 'One', 'Two']);
});

test('DASH-006, E.63 #9, #10: devices are chosen by group and pattern, with and without, with their count', async ({
	page,
	campus
}) => {
	await signIn(page, OPERATOR, campus.url);
	await page.goto(`${campus.url}/dashboards/new?about=set`);
	await page.getByLabel('Name', { exact: true }).fill('Chosen devices');
	await add(page, 'Devices on a plot').click();
	const one = page.locator('[data-widget="devices"]');
	await expect(one.getByLabel('Title')).toBeFocused();
	const count = one.getByTestId('device-count');
	await expect(count).toHaveText(/^\d+ devices$/);
	const all = Number.parseInt(await count.innerText());
	const box = one.getByRole('combobox', { name: 'Add devices' });
	await box.fill('hou-*');
	const pattern = page.getByRole('option', { name: 'names like hou-* 47 devices' });
	await expect(pattern).toBeVisible();
	await page.keyboard.press('Enter');
	await expect(count).toHaveText('47 devices');
	await box.fill('hou-acc');
	await page.getByRole('option', { name: /names like hou-acc\* 36 devices/ }).click();
	await expect(count).toHaveText('47 devices'); // both terms add: these are among the first
	await one.getByRole('button', { name: 'Without names like hou-acc*' }).click();
	await expect(count).toHaveText('11 devices');
	await expect(one.locator('[data-plot="radar"]')).toHaveAttribute('data-drawn', '11');
	await one.getByRole('button', { name: 'Take out names like hou-*' }).click();
	await expect(count).toHaveText(`${all - 36} devices`); // without alone starts from every device
	await one.getByLabel('Show as').selectOption('Ranked bars');
	await expect(one.locator('[data-plot="bars"]')).toBeVisible();
	await one.getByLabel('Width').selectOption('Half');
	await expect(one).toHaveClass(/half/);
	await page.getByRole('button', { name: 'Save', exact: true }).click();
	await expect(page.getByTestId('plot-devices')).toContainText('without names like hou-acc*');
	await page.getByRole('link', { name: 'Edit page' }).click();
	await expect(page.getByRole('button', { name: 'Without names like hou-acc*' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
});

test('E.61 #12, #20, E.63 #23, #24: stacked bands take the circuits of a site, and count their volume', async ({
	page,
	campus
}) => {
	await signIn(page, ADMIN, campus.url);
	await page.goto(`${campus.url}/dashboards/new?about=set`);
	await page.getByLabel('Name', { exact: true }).fill('Volume');
	await add(page, 'Stacked bands').click();
	const bands = page.locator('[data-widget="bands"]');
	await expect(bands).toContainText('Choose at least one circuit.');
	await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeDisabled();
	await bands
		.getByLabel('or the WAN circuits of')
		.selectOption({ label: 'Dallas DC1 (Americas > Central)' });
	await expect(bands.getByRole('button', { name: /^Take out core1 Gi0\/0\/[12]$/ })).toHaveCount(2);
	await bands.getByLabel('Show as').selectOption('Three graphs');
	await expect(bands.locator('[data-graph="bands"] canvas')).toHaveCount(3);
	// Three graphs on one scale: one unit for all.
	const heads = await bands.locator('[data-graph="bands"] h3').allTextContents();
	expect(heads.map((h) => h.split(', ')[0])).toEqual([
		'Inbound',
		'Outbound',
		'Inbound and outbound'
	]);
	expect(new Set(heads.map((h) => h.split(', ')[1])).size).toBe(1);
	const volume = bands.getByTestId('volume');
	await expect(volume.locator('tbody tr')).toHaveCount(2);
	await expect(volume.locator('tbody tr').first().locator('td').first()).toHaveText(
		/^[\d.]+ [GT]B$/
	);
	await expect(volume.locator('tfoot')).toContainText('All 2');
	await bands.getByRole('combobox', { name: 'Add a circuit' }).fill('edge-a');
	await page.getByRole('option', { name: /edge-a Gi0\/0\/0/ }).click();
	await expect(volume.locator('tbody tr')).toHaveCount(3);
});

test('E.61 #18, E.63 #13: a copy of a standard page has every section, and stores nothing before Save', async ({
	page,
	campus
}) => {
	await signIn(page, OPERATOR, campus.url);
	const stored = async () =>
		(
			(await (await page.request.get(`${campus.url}/api/v1/dashboards`)).json()) as {
				rows: unknown[];
			}
		).rows.length;
	const before = await stored();
	await page.goto(`${campus.url}/devices/${campus.fixtures.devices['core1']}`);
	await page.getByRole('link', { name: 'Copy to a custom page' }).click();
	await expect(page.locator('[data-section]')).toHaveCount(11);
	await expect(page.getByLabel('Name', { exact: true })).toHaveValue('Device, copy');
	await expect(page.locator('.device-header h3')).toHaveText('core1');
	expect(await stored()).toBe(before);
	page.once('dialog', (d) => void d.dismiss());
	await page.getByLabel('Description').fill('typed');
	await page.getByRole('link', { name: 'Devices', exact: true }).click(); // asks first, and stays
	await expect(page.getByLabel('Description')).toHaveValue('typed');
	await page.getByRole('button', { name: 'Save', exact: true }).click();
	await expect(page.locator('h1')).toHaveText('Device, copy');
	expect(await stored()).toBe(before + 1);
	// The device page has a link to it now.
	await page.goto(`${campus.url}/devices/${campus.fixtures.devices['dist1']}`);
	await page
		.getByRole('region', { name: 'Custom pages' })
		.getByRole('link', { name: 'Device, copy' })
		.click();
	await settled(page);
	await expect(page.locator('.device-header h3')).toHaveText('dist1');
	// The other two standard pages.
	for (const start of [
		'copy=overview',
		`copy=site&site=${campus.fixtures.sites['Houston Campus']}`
	]) {
		await page.goto(`${campus.url}/dashboards/new?${start}`);
		await expect(page.getByLabel('Name', { exact: true })).toHaveValue(/, copy$/);
		expect(await page.locator('[data-section]').count()).toBeGreaterThanOrEqual(5);
	}
});

test('E.63 #10: a draft that the API refuses keeps the last good preview, and says why', async ({
	page,
	campus
}) => {
	const made = await makePage(page, campus.url, [section('note', 'Note', { text: 'Good words' })]);
	await page.goto(`${campus.url}/dashboards/${made.id}/edit`);
	await expect(page.locator('.note')).toHaveText('Good words');
	const words = page.getByLabel('Your words');
	await words.fill(`Bad ${TURNS} words`);
	await expect(page.getByTestId('preview-error')).toBeVisible();
	await expect(page.locator('.note')).toHaveText('Good words');
	await expect(words).toHaveValue(`Bad ${TURNS} words`);
	await page.getByRole('button', { name: 'Save', exact: true }).click();
	await expect(page.getByTestId('editor-outcome')).toContainText('section 1');
	await words.fill('Better words');
	await expect(page.locator('.note')).toHaveText('Better words');
	await expect(page.getByTestId('preview-error')).toHaveCount(0);
});
