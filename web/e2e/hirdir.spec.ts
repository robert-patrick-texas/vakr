/**
 * With hirdir as the inventory source: no page adds a record, a form has only the fields that
 * stay vakr's own, and a link to the record in hirdir takes the place of the others (META-020,
 * META-021, CFG-020, E.43 #16, #20, #23).
 *
 * Every test uses the `hirdir` server, where hirdir manages the stack `core1`, the device
 * `access2` (which it stopped), the site `Dallas DC1`, its region `Central`, and the circuit on
 * `core1`'s `Gi0/0/1`. Its keys are fixed (`tests/e2e/joined.py`).
 *
 * @packageDocumentation
 */
import AxeBuilder from '@axe-core/playwright';
import type { Page } from '@playwright/test';
import {
	OPERATOR,
	expect,
	openEveryPart,
	openForm,
	openPart,
	settled,
	signIn,
	test
} from './support.ts';

const HIRDIR = 'https://hirdir.example.net';
const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

/**
 * The key in hirdir of a record of the scenario.
 *
 * @param number - 1 the stack, 2 the stopped device, 3 the site, 4 the region, 5 the circuit.
 * @returns The key.
 */
const hid = (number: number) => `0193a8e2-6c1f-7a10-8b2c-${String(number).padStart(12, '0')}`;

/**
 * Check the link to a record in hirdir.
 *
 * @param page - The page.
 * @param within - The test ID around the link.
 * @param path - The record's page there.
 */
async function linksTo(page: Page, within: string, path: string): Promise<void> {
	const link = page.getByTestId(within).getByRole('link', { name: 'Open it in hirdir' });
	await expect(link).toHaveAttribute('href', `${HIRDIR}/${path}`);
	await expect(link).toHaveAttribute('rel', 'noreferrer');
}

/**
 * List the fields of the form on the page.
 *
 * @param page - The page.
 * @param prefix - What their IDs start with.
 * @returns Their names.
 */
async function fieldsOf(page: Page, prefix: string): Promise<string[]> {
	const ids = await page
		.locator('form.inventory-form :is(input, select, textarea)')
		.evaluateAll((all) => all.map((e) => e.id));
	return ids.map((id) => id.replace(prefix, ''));
}

test('META-020, E.43 #16: no page adds a device, a site or a region', async ({ page, joined }) => {
	await signIn(page, 'e2e-admin', joined.url);
	for (const [path, says, add] of [
		['/devices', 'hirdir adds the devices: tick vakr’s box on a device there.', 'Add a device'],
		['/sites', 'hirdir adds the sites and regions', 'Add a site']
	] as const) {
		await page.goto(`${joined.url}${path}`);
		await settled(page);
		await expect(page.getByTestId('added-by-source')).toContainText(says);
		await expect(page.getByRole('link', { name: add })).toHaveCount(0);
	}
	for (const path of ['/devices/new', '/sites/new', '/sites/regions/new']) {
		await page.goto(`${joined.url}${path}`);
		await expect(page.getByTestId('added-by-source')).toBeVisible();
		await expect(page.locator('form.inventory-form')).toHaveCount(0);
	}
	await signIn(page, OPERATOR, joined.url);
	await page.goto(`${joined.url}/devices`);
	await settled(page);
	await expect(page.getByTestId('added-by-source')).toHaveCount(0); // an operator adds nothing
});

test('CFG-020, META-021: the form of a device from hirdir has only what is vakr’s own', async ({
	page,
	joined
}) => {
	await signIn(page, 'e2e-admin', joined.url);
	const { devices } = joined.fixtures;
	await page.goto(`${joined.url}/devices/${devices['core1']}`);
	await settled(page);
	const button = page.getByRole('link', { name: 'Open in hirdir' });
	await expect(button).toHaveAttribute('href', `${HIRDIR}/groups/${hid(1)}`);
	await openPart(page, 'All facts');
	await expect(page.getByTestId('managed-by-source')).toContainText('hirdir.');
	await linksTo(page, 'managed-by-source', `groups/${hid(1)}`); // a stack is a device group there
	await page.getByRole('link', { name: 'Edit device' }).click();
	await expect(page.getByTestId('decided-by-source')).toContainText(
		'hirdir decides the name, poll address, and site.'
	);
	await linksTo(page, 'decided-by-source', `groups/${hid(1)}`);
	expect(await fieldsOf(page, 'dev-')).toEqual([
		'credential', 'tags', 'groups', 'admin_state', 'interval', 'discovery_interval',
		'reachability', 'address_family', 'comment'
	]); // prettier-ignore
	await expect(page.getByTestId('retired-by-source')).toContainText('clear vakr’s box on it there');
	await expect(page.getByRole('button', { name: 'Retire device' })).toHaveCount(0);
	await page.getByLabel('Comment', { exact: true }).fill('still open');
	await page.getByRole('button', { name: 'Save changes' }).click();
	await expect(page.getByTestId('device-saved')).toContainText('comment changed');
	await page.goto(`${joined.url}/devices/${devices['access2']}/edit`);
	await settled(page);
	await expect(page.getByLabel('Admin state')).toHaveValue('enabled'); // vakr's own
	await expect(page.locator('#dev-admin_state-note')).toHaveText(
		'vakr’s own state. hirdir’s is disabled, and the stricter one counts.'
	);
	await linksTo(page, 'decided-by-source', `items/${hid(2)}`);
	await page.goto(`${joined.url}/devices/${devices['dist1']}/edit`);
	await settled(page);
	await expect(page.getByTestId('decided-by-source')).toHaveCount(0); // vakr's own device
	expect(await fieldsOf(page, 'dev-')).toHaveLength(12);
});

test('CFG-020: a site and a region from hirdir keep only the description', async ({
	page,
	joined
}) => {
	await signIn(page, 'e2e-admin', joined.url);
	const { sites, regions } = joined.fixtures;
	for (const [path, prefix, says, link] of [
		[`/sites/${sites['Dallas DC1']}/edit`, 'site-', 'the name, code, region, and time zone',
			`geography/site/${hid(3)}`],
		[`/sites/regions/${regions['Central']}/edit`, 'region-', 'the name, code, and parent',
			`geography/region/${hid(4)}`]
	] as const) {
		await page.goto(`${joined.url}${path}`);
		await settled(page);
		expect(await fieldsOf(page, prefix)).toEqual(['description']);
		await expect(page.getByTestId('decided-by-source')).toContainText(`hirdir decides ${says}.`);
		await linksTo(page, 'decided-by-source', link);
		await linksTo(page, 'retired-by-source', link);
		await expect(page.getByRole('button', { name: /^(Retire|Restore) / })).toHaveCount(0);
		await page.getByLabel('Description').fill('still open');
		await page.getByRole('button', { name: 'Save changes' }).click();
		await expect(page.getByTestId('place-saved')).toContainText('description changed');
	} // prettier-ignore
});

test('CFG-020: a circuit from hirdir is closed, and the rest of the annotation is open', async ({
	page,
	joined
}) => {
	await signIn(page, 'e2e-admin', joined.url);
	await page.goto(`${joined.url}/interfaces/${joined.fixtures.interfaces['core1/Gi0/0/1']}`);
	await settled(page);
	await openPart(page, 'Classification');
	await linksTo(page, 'classification', `circuits/${hid(5)}`);
	await openForm(page);
	await linksTo(page, 'decided-by-source', `circuits/${hid(5)}`);
	expect(await fieldsOf(page, 'ann-')).toEqual([
		'interest', 'sticky', 'capacity_override_bps', 'tags', 'comment'
	]); // prettier-ignore
	await page.getByLabel('Comment', { exact: true }).fill('still open');
	await page.getByRole('button', { name: 'Save annotation' }).click();
	await expect(page.getByTestId('annotation-saved')).toContainText('comment changed');
});

test('E.45 #3: a device from hirdir can be selected, to set its state', async ({
	page,
	joined
}) => {
	await signIn(page, 'e2e-admin', joined.url);
	await page.goto(`${joined.url}/devices?search=core1`);
	await settled(page);
	await page.getByLabel('Select core1', { exact: true }).check();
	await expect(page.getByTestId('bulk-devices-status')).toContainText('1 selected.');
	await expect(page.getByLabel('Set state')).toBeVisible(); // a move or a retirement is hirdir's
});

for (const scheme of ['light', 'dark'] as const) {
	test(`WEB-T08: axe finds no WCAG A/AA violation with hirdir as the source (${scheme} theme)`, async ({
		page,
		joined
	}) => {
		await page.emulateMedia({ colorScheme: scheme, reducedMotion: 'reduce' });
		await signIn(page, 'e2e-admin', joined.url);
		const { devices, interfaces, sites } = joined.fixtures;
		const found: string[] = [];
		for (const path of ['/devices', '/devices/new', '/sites', `/devices/${devices['core1']}`,
			`/devices/${devices['core1']}/edit`, `/sites/${sites['Dallas DC1']}/edit`,
			`/interfaces/${interfaces['core1/Gi0/0/1']}`]) {
			await page.goto(`${joined.url}${path}`);
			await settled(page);
			if (path.startsWith('/interfaces/')) await openForm(page);
			await openEveryPart(page);
			const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
			found.push(...result.violations.map((v) => `${path} ${v.id}: ${v.nodes[0]?.target}`));
		} // prettier-ignore
		expect(found).toEqual([]);
	});
}
