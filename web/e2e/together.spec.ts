/**
 * Graph together: everybody ticks rows of a list and graphs them on one page; operators and admins save it
 * (UI-004, UI-011, SEC-006; Appendix E.81).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { sectionOf } from './pages-support.ts';
import { unique } from './kiosk-support.ts';
import { OPERATOR, expect, fixtures, rewrite, settled, signIn, test } from './support.ts';

const button = (page: Page, role: 'link' | 'button') =>
	page.getByRole(role, { name: 'Graph together', exact: true });
const tick = (page: Page, name: string) => page.getByLabel(`Select ${name}`, { exact: true });

/**
 * Sign in with another role in the session's answer: the seed has no viewer.
 *
 * @param page - The page.
 * @param change - What the answer says instead, such as its role.
 */
async function signInAs(page: Page, change: Record<string, string>): Promise<void> {
	await rewrite(page, /\/auth\/session$/, (json: object) => Object.assign(json, change));
	await signIn(page, OPERATOR);
}

/** What the tests read of a section. */
interface Drawn {
	kind: string;
	selection: { devices: { name: string }[] };
	interfaces: { ref: { device: string; name: string } }[];
}

/**
 * Press the button, and return what the API worked out for the page that opens.
 *
 * @param page - The list, with ticked rows.
 * @returns The one section of the answer.
 */
async function together(page: Page) {
	const answer = page.waitForResponse((r) => r.url().endsWith('/api/v1/dashboards/preview'));
	await button(page, 'link').click();
	const { widgets } = (await (await answer).json()) as { widgets: Drawn[] };
	expect(widgets).toHaveLength(1);
	return widgets[0] as Drawn;
}

test('E.81: a viewer ticks devices and graphs their delay together', async ({ page }) => {
	await signInAs(page, { role: 'viewer' });
	await page.goto('/devices');
	await settled(page);
	await expect(button(page, 'button')).toHaveCount(0); // nothing is ticked yet
	await tick(page, 'edge-a').check();
	await expect(button(page, 'link')).toBeVisible();
	await tick(page, 'core1').check();
	const status = page.getByTestId('together-status');
	await expect(status).toHaveText('2 selected.');
	// The button and no panel: a viewer changes nothing.
	await expect(page.getByRole('heading', { name: 'Change selected devices' })).toHaveCount(0);
	await page.getByRole('button', { name: 'Clear selection' }).click();
	await expect(status).toHaveText('0 selected.');
	await expect(status).toBeFocused();
	await expect(button(page, 'button')).toBeDisabled();
	// Ten devices are too many, and the words beside the button say so.
	await page.getByLabel(/^Select all \d+ on this page$/).check();
	await expect(button(page, 'button')).toBeDisabled();
	await expect(button(page, 'button')).toHaveAccessibleDescription('1 to 8 devices in one graph');
	await page.getByRole('button', { name: 'Clear selection' }).click();
	await tick(page, 'edge-a').check();
	await tick(page, 'core1').check();
	const { kind, selection } = await together(page);
	expect(kind).toBe('group_delay');
	const drawn = selection.devices.map((d) => d.name);
	expect(drawn.sort()).toEqual(['core1', 'edge-a']);
	const { devices } = fixtures();
	await expect(page).toHaveURL(`/devices/together?id=${devices['edge-a']}&id=${devices['core1']}`);
	await expect(page.locator('h1')).toHaveText('Devices together');
	await expect(sectionOf(page, 'Delay of a group')).toBeVisible();
	await expect(page.getByRole('link', { name: 'Save as page' })).toHaveCount(0);
	// Back finds the ticks as they were, and one more joins.
	await page.goBack();
	await expect(status).toHaveText('2 selected.');
	await tick(page, 'dist1').check();
	await expect(button(page, 'link')).toHaveAttribute(
		'href',
		`/devices/together?id=${devices['edge-a']}&id=${devices['core1']}&id=${devices['dist1']}`
	);
});

test('E.81: the ticks last across pages of the list, and those out of sight are named', async ({
	page
}) => {
	await signInAs(page, { role: 'viewer' });
	await page.goto('/interfaces?limit=25');
	await settled(page);
	const boxes = page.locator('tbody').getByRole('checkbox', { name: /^Select/ });
	const first = ((await boxes.first().getAttribute('aria-label')) ?? '').replace('Select ', '');
	await boxes.first().check();
	await page.getByRole('button', { name: 'Next', exact: true }).click();
	await expect(page.getByTestId('selected-away')).toContainText(first);
	await boxes.first().check();
	await expect(page.getByTestId('together-status')).toHaveText('2 selected.');
	await page.getByRole('button', { name: 'Clear selection' }).click();
	// Another search keeps them too.
	await page.getByLabel('Search', { exact: true }).fill('core1');
	await page.getByRole('button', { name: 'Apply', exact: true }).click();
	await tick(page, 'core1 Gi0/0/1').check();
	await expect(button(page, 'button')).toBeDisabled(); // a sum takes two
	await expect(button(page, 'button')).toHaveAccessibleDescription(
		'2 to 12 interfaces in one graph'
	);
	await expect(page.getByRole('heading', { name: 'Tag selected interfaces' })).toHaveCount(0);
	await page.getByLabel('Search', { exact: true }).fill('edge-a');
	await page.getByRole('button', { name: 'Apply', exact: true }).click();
	await expect(page.getByTestId('selected-away')).toContainText('core1 Gi0/0/1');
	await tick(page, 'edge-a Gi0/0/1').check();
	const { kind, interfaces } = await together(page);
	expect(kind).toBe('combined');
	expect(interfaces.map((r) => `${r.ref.device} ${r.ref.name}`)).toEqual([
		'core1 Gi0/0/1',
		'edge-a Gi0/0/1'
	]);
	await expect(page.locator('h1')).toHaveText('Interfaces together');
	await expect(sectionOf(page, 'Combined interfaces')).toBeVisible();
});

test('E.81, E.63 #8: a refresh keeps the section, with what the reader chose in it', async ({
	page
}) => {
	await page.clock.install();
	await signIn(page, OPERATOR);
	const preview = () =>
		page.waitForResponse((r) => r.url().endsWith('/api/v1/dashboards/preview') && r.ok());
	const answer = preview();
	await page.goto(`/devices/together?id=${fixtures().devices['core1']}`);
	await answer;
	const section = sectionOf(page, 'Delay of a group');
	await section.evaluate((e) => e.setAttribute('data-mark', 'kept'));
	const foot = page.getByText(/^Data as of/);
	const before = (await foot.textContent()) ?? '';
	const next = preview();
	await page.clock.runFor('01:01');
	await next;
	await expect(foot).not.toHaveText(before); // the new answer is on the page
	await expect(section).toHaveAttribute('data-mark', 'kept');
});

test('E.81, SEC-006: a wall display has no ticks', async ({ page }) => {
	await signInAs(page, { role: 'viewer', kind: 'kiosk' });
	for (const path of ['/devices', '/interfaces']) {
		await page.goto(path);
		await settled(page);
		await expect(page.locator('tbody tr').first()).toBeVisible();
		await expect(page.getByRole('checkbox', { name: /^Select/ })).toHaveCount(0);
	}
});

test('E.81: an operator saves what was graphed together as a page', async ({ page }) => {
	await signIn(page, OPERATOR);
	const { interfaces } = fixtures();
	const [one, two] = [interfaces['core1/Gi0/0/1'], interfaces['core1/Gi0/0/2']];
	await page.goto(`/interfaces/together?id=${one}&id=${two}&range=6h`);
	await settled(page);
	// Another range keeps the choice.
	await page.getByRole('button', { name: '1h', exact: true }).click();
	await expect(page).toHaveURL(`/interfaces/together?id=${one}&id=${two}&range=1h`);
	await page.getByRole('link', { name: 'Save as page' }).click();
	const section = page.locator('[data-widget="combined"]');
	const chosen = section.getByRole('group', { name: 'Interfaces', exact: true });
	await expect(chosen).toContainText('core1 Gi0/0/1');
	await expect(chosen).toContainText('core1 Gi0/0/2');
	// The editor keeps both when the range changes there.
	await page.getByRole('button', { name: '6h', exact: true }).click();
	await expect(page).toHaveURL(/range=6h/);
	expect(new URL(page.url()).searchParams.getAll('id')).toEqual([one, two]);
	await expect(chosen).toContainText('core1 Gi0/0/2');
	const name = unique('together');
	await page.getByLabel('Name', { exact: true }).fill(name);
	await section.getByLabel('Show as').selectOption('Traffic');
	await page.getByRole('button', { name: 'Save', exact: true }).click();
	await expect(page).toHaveURL(/\/dashboards\/[0-9a-f-]{36}$/);
	await expect(page.locator('h1')).toHaveText(name);
	await expect(sectionOf(page, 'Combined interfaces')).toBeVisible();
});

test('E.81: the devices go along to the editor, where more of them join', async ({ page }) => {
	await signIn(page, OPERATOR);
	const { devices } = fixtures();
	await page.goto(`/devices/together?id=${devices['core1']}&id=${devices['dist1']}`);
	await settled(page);
	await page.getByRole('link', { name: 'Save as page' }).click();
	const section = page.locator('[data-widget="group_delay"]');
	await expect(section.getByTestId('device-count')).toHaveText('2 devices');
	await expect(section.getByRole('button', { name: 'Take out device core1' })).toBeVisible();
	await section.getByRole('combobox', { name: 'Add devices' }).fill('edge-a');
	await page
		.getByRole('option', { name: /edge-a 1 device$/ })
		.first()
		.click();
	await expect(section.getByTestId('device-count')).toHaveText('3 devices');
});

test('E.81: an address with too few, too many or unknown records says what is wrong', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	const one = fixtures().interfaces['core1/Gi0/0/1'];
	const bounds = page.getByTestId('together-bounds');
	const asked: string[] = [];
	page.on('request', (r) => {
		if (r.url().endsWith('/dashboards/preview')) asked.push(r.url());
	});
	await page.goto(`/interfaces/together?id=${one}&id=${one}`);
	await expect(bounds).toContainText('A graph takes 2 to 12 interfaces, and this address names 1.');
	await expect(page.getByRole('link', { name: 'Save as page' })).toHaveCount(0);
	await page.goto('/devices/together');
	await expect(bounds).toContainText('A graph takes 1 to 8 devices, and this address names 0.');
	await page.waitForLoadState('networkidle');
	expect(asked).toEqual([]);
	await bounds.getByRole('link', { name: 'Tick them in the list' }).click();
	await expect(page).toHaveURL('/devices');
	await page.goto(`/interfaces/together?id=${one}&id=0190a3c4-0000-7000-8000-00000000aaaa`);
	await expect(page.locator('main [role="alert"]')).toContainText('no such interface');
	await page.goto('/devices/together?id=nonsense');
	await expect(page.locator('main [role="alert"]')).toBeVisible();
});
