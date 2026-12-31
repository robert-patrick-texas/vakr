/**
 * Custom pages: an operator makes one, everybody sees it, kiosks show and rotate it
 * (UI-004, UI-013, DB-003, DASH-T04, DASH-T06, SEC-006, E.61 #17, E.63).
 *
 * @packageDocumentation
 */
import { newDashboard } from './dashboards-support.ts';
import { newToken, setUp, shown, unique } from './kiosk-support.ts';
import { OPERATOR, expect, fixtures, rewrite, settled, signIn, test } from './support.ts';

test('UI-004, SEC-006: an operator makes a page, edits it, and pins an interface from its page', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	const name = unique('built');
	await page.goto('/dashboards');
	await page.getByRole('link', { name: 'New page' }).click();
	await page.getByRole('link', { name: 'A set of devices' }).click();
	await page.getByLabel('Name', { exact: true }).fill(name);
	await page.getByRole('button', { name: '+ Pinned interfaces' }).click();
	await expect(page.getByRole('list', { name: 'Before saving' })).toContainText('pin at least one');
	await page.getByLabel('Find an interface').fill('ACME internet');
	await page.locator('#main').getByRole('button', { name: 'Search' }).click();
	await page
		.getByRole('list', { name: 'Interfaces found' })
		.getByRole('button', { name: 'Pin' })
		.first()
		.click();
	await page.getByRole('button', { name: '+ Interfaces by filters' }).click();
	await page
		.locator('[data-widget="interface_selection"]')
		.getByLabel('Site', { exact: true })
		.selectOption({ label: 'Austin' });
	await expect(page.getByRole('list', { name: 'Before saving' })).toHaveCount(0);
	await page.getByRole('button', { name: 'Save', exact: true }).click();
	await expect(page).toHaveURL(/\/dashboards\/[0-9a-f-]{36}$/);
	await expect(page.locator('h1')).toHaveText(name);
	await expect(page.locator('[data-widget="pinned_interfaces"] tbody tr')).toHaveCount(1);
	await expect(page.locator('[data-widget="interface_selection"]')).toContainText('site Austin');

	await page.getByRole('link', { name: 'Edit page' }).click();
	await page.getByLabel('Name', { exact: true }).fill(`${name} v2`);
	await page.getByRole('button', { name: 'Save', exact: true }).click();
	await expect(page.locator('h1')).toHaveText(`${name} v2`);
	const board = page.url();

	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/2']}`);
	await page.getByRole('button', { name: 'Pin to a dashboard' }).click();
	await page.getByLabel('Dashboard', { exact: true }).selectOption({ label: `${name} v2` });
	await page.getByRole('button', { name: 'Pin', exact: true }).click();
	await expect(page.getByTestId('pin-outcome')).toHaveText(`Pinned to ${name} v2.`);
	await page.goto(board);
	await expect(page.locator('[data-widget="pinned_interfaces"] tbody tr')).toHaveCount(2);
});

test('SEC-006: a viewer sees every page, and gets no control that makes or changes one', async ({
	page,
	request
}) => {
	const made = await newDashboard(request);
	await rewrite(page, /\/auth\/session$/, (json: { role: string }) => (json.role = 'viewer'));
	await signIn(page, OPERATOR);
	await page.goto('/dashboards');
	await expect(page.getByRole('link', { name: made.name })).toBeVisible();
	await expect(page.getByRole('link', { name: 'New page' })).toHaveCount(0);
	await expect(page.getByRole('link', { name: 'Copy to a custom page' })).toHaveCount(0);
	await page.goto(`/dashboards/${made.id}`);
	await settled(page);
	await expect(page.locator('h1')).toHaveText(made.name);
	await expect(page.getByRole('link', { name: /^(Edit|Copy) page$/ })).toHaveCount(0);
	await expect(page.locator('[data-widget="device_selection"]')).toContainText('group backbone');
	await page.goto(`/dashboards/${made.id}/edit`);
	await expect(page.getByText('Only an operator or an admin can change pages.')).toBeVisible();
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}`);
	await settled(page);
	await expect(page.getByRole('button', { name: 'Pin to a dashboard' })).toHaveCount(0);
});

test('DB-003, E.63 #12: a save over someone else’s change is refused, and keeps what was typed', async ({
	page,
	request
}) => {
	const made = await newDashboard(request);
	await signIn(page);
	const elsewhere = async (version: number, description: string) =>
		request.patch(`/api/v1/dashboards/${made.id}`, {
			data: { version, description },
			headers: made.csrf
		});
	await page.goto(`/dashboards/${made.id}/edit`);
	await expect(page.getByLabel('Name', { exact: true })).toHaveValue(made.name);
	expect((await elsewhere(made.version, 'changed elsewhere')).status()).toBe(200);
	await page.getByLabel('Description').fill('my change');
	await page.getByRole('button', { name: 'Save', exact: true }).click();
	const outcome = page.getByTestId('editor-outcome');
	await expect(outcome).toContainText('Someone changed this page since you opened it');
	await expect(page.getByLabel('Description')).toHaveValue('my change');
	await page.getByRole('button', { name: 'Reload the page' }).click();
	await expect(page.getByLabel('Description')).toHaveValue('changed elsewhere');

	expect((await elsewhere(made.version + 1, 'changed again')).status()).toBe(200);
	await page.getByLabel('Description').fill('mine for good');
	await page.getByRole('button', { name: 'Save', exact: true }).click();
	await page.getByRole('button', { name: 'Save mine as a new page' }).click();
	await expect(page.locator('h1')).toHaveText(`${made.name}, mine`);
	await expect(page.locator('#main')).toContainText('mine for good');
});

test('DASH-T06: one dashboard refresh is one view request, at the dashboard’s interval', async ({
	page,
	request
}) => {
	const made = await newDashboard(request, undefined, 15);
	await page.clock.install();
	await signIn(page);
	const views: string[] = [];
	page.on('request', (r) => {
		if (new URL(r.url()).pathname.endsWith(`/dashboards/${made.id}/view`)) views.push(r.url());
	});
	await page.goto(`/dashboards/${made.id}`);
	await expect(page.getByTestId('dashboard-freshness')).toContainText('refreshes every 15 s');
	for (const total of [2, 3]) {
		// TanStack restarts its interval when an answer arrives, so wait for each answer.
		const answered = page.waitForResponse((r) => r.url().endsWith(`/dashboards/${made.id}/view`));
		await page.clock.runFor('00:16');
		await answered;
		expect(views.length).toBe(total); // exactly one more read per refresh
	}
});

test('UI-004, UI-013: a custom dashboard on a kiosk display, in a rotation, and once deleted', async ({
	page,
	request
}) => {
	const made = await newDashboard(request);
	await page.clock.install();
	// newToken signs the admin in again, so its CSRF header is the one that counts now.
	const { token, csrf } = await newToken(request);
	await setUp(page, token);
	await expect(page.getByRole('link', { name: made.name })).toBeVisible(); // the chooser lists it
	await page.goto(`/kiosk/dashboard/${made.id}`);
	await shown(page);
	await expect(page.locator('h1')).toHaveText(made.name);
	await expect(page.getByRole('navigation')).toHaveCount(0);
	await expect(page.locator('main table a')).toHaveCount(0);
	await page.goto(`/kiosk/rotate?pages=wan,dashboard:${made.id}&every=15`);
	await shown(page);
	await expect(page.getByTestId('kiosk-position')).toContainText(`next: ${made.name}`);
	await page.clock.fastForward('00:16');
	await expect(page.locator('h1')).toHaveText(made.name);
	await expect(page.locator('[data-state="loading"]')).toHaveCount(0); // read ahead: no flash
	const gone = await request.delete(`/api/v1/dashboards/${made.id}`, { headers: csrf });
	expect(gone.status()).toBe(204);
	await page.goto(`/kiosk/dashboard/${made.id}`);
	await expect(page.locator('[data-state="kiosk-invalid"]')).toContainText('no longer exists');
	await page.goto('/kiosk/rotate?pages=wan,dashboard:nope');
	await expect(page.locator('[data-state="kiosk-invalid"]')).toContainText('dashboard:nope');
});

test('UI-013, E.63 #26: a page for any device on the wall takes its device from the address', async ({
	page,
	request
}) => {
	const body = [
		{ kind: 'key_figures', title: 'Figures' },
		{ kind: 'ping_graph', title: 'Ping' }
	];
	const made = await newDashboard(request, body, 60, 'device');
	const { core1, dist1 } = fixtures().devices;
	const { token } = await newToken(request);
	await setUp(page, token);
	await page.goto(`/kiosk/dashboard/${made.id}`);
	await expect(page.getByTestId('needs-device')).toContainText('This page opens for one device');
	await page.goto(`/kiosk/dashboard/${made.id}?device=${core1}`);
	await shown(page);
	await expect(page.locator('h1')).toHaveText(`${made.name}: core1`);
	await expect(page.locator('[data-graph="ping"] canvas').first()).toBeVisible();
	await expect(page.getByRole('slider')).toHaveCount(0);
	await expect(page.locator('main [data-section] :is(button, a[href])')).toHaveCount(0);
	await page.goto(`/kiosk/rotate?pages=dashboard:${made.id}@${dist1},wan&every=60`);
	await shown(page);
	await expect(page.locator('h1')).toHaveText(`${made.name}: dist1`);
	await page.goto(`/kiosk/dashboard/${made.id}?device=nope`);
	await expect(page.locator('[data-state="kiosk-invalid"]')).toContainText(
		'not the ID of a device'
	);
});

test('UI-014: a custom page on the wall says when the inventory is larger than one read covers', async ({
	page,
	request
}) => {
	const made = await newDashboard(request);
	const { token } = await newToken(request);
	await rewrite(page, /\/view$/, (json: { truncated: boolean }) => (json.truncated = true));
	await setUp(page, token);
	await page.goto(`/kiosk/dashboard/${made.id}`);
	await shown(page);
	await expect(page.locator('[data-state="partial"]')).toContainText('The inventory is larger');
});
