/**
 * Global navigation, search, dashboards, and collector health (12.1, 12.2, UI-001, UI-008, UI-017).
 *
 * @packageDocumentation
 */
import {
	OPERATOR,
	expect,
	fixtures,
	moreFilters,
	openPart,
	rewrite,
	settled,
	signIn,
	test
} from './support.ts';

const NAV = ['Overview', 'Devices', 'Interfaces', 'WAN', 'Sites', 'Dashboards', 'Health', 'Search'];

test('12.1: the navigation has every item, Admin for admins only, and the release', async ({
	page
}) => {
	await signIn(page);
	await page.goto('/');
	const nav = page.getByRole('navigation', { name: 'Main' });
	await expect(nav.getByRole('link')).toHaveText([...NAV, 'Admin']);
	await expect(nav.getByRole('link', { name: 'Overview' })).toHaveAttribute('aria-current', 'page');
	await expect(page.getByText(/^vakr \d+\.\d+\.\d+/)).toBeVisible();
	await page.context().clearCookies();
	await signIn(page, OPERATOR);
	await page.goto('/devices');
	await expect(nav.getByRole('link')).toHaveText(NAV);
});

test('UI-017: an interface history is two interactions from the search box', async ({ page }) => {
	await signIn(page);
	await page.goto('/devices');
	await page.getByLabel('Search devices, interfaces, sites, circuits').fill('ACME internet');
	await page.keyboard.press('Enter');
	// One hit opens by itself; of several, one more press opens the interface (E.62 #22).
	await expect(page).toHaveURL(/\/interfaces\/[0-9a-f-]{36}/);
	await expect(page.locator('[data-graph="traffic"]')).toBeVisible();
});

test('12.1, UI-017: a search hit says which field matched, in the words of the pages', async ({
	page
}) => {
	const core1 = fixtures().devices['core1'] ?? '';
	await signIn(page);
	for (const [text, kind, words] of [
		['ACME internet', 'Interface', 'matched alias'],
		['Gi0/0/1', 'Interface', 'matched name'],
		['192.0.2', 'Device', 'matched poll address'],
		[core1, 'Device', 'matched UUID']
	] as const) {
		// One hit opens by itself (E.62 #22); an answer with more than it shows stays a list.
		await rewrite(page, /\/search$/, (json: { truncated: boolean }) => (json.truncated = true));
		await page.goto(`/search?q=${encodeURIComponent(text)}`);
		await settled(page);
		const hit = page.locator('ul.hits li').filter({ hasText: kind }).first();
		await expect(hit).toContainText(words);
	}
	await expect(page.locator('ul.hits li')).toHaveCount(1); // the whole UUID names one record
});

/**
 * Read the use of the fuller direction in each row. The seed's traffic goes up and down with the hour, and so
 * does which circuit is the fullest.
 *
 * @param rows - The rows of circuits.
 * @returns Percent, in the order of the rows.
 */
const mostUsed = (rows: Element[]): number[] =>
	rows.map((r) =>
		Math.max(...[...(r.textContent ?? '').matchAll(/([\d.]+)%/g)].map((m) => Number(m[1])))
	);

test('UI-008, 12.2: the overview has every panel the API supports', async ({ page }) => {
	await signIn(page);
	await page.goto('/');
	await settled(page);
	for (const heading of [
		'Needs attention',
		'WAN circuits, fullest first',
		'High-priority interfaces',
		'Top utilization and errors',
		'Recent events',
		'Collectors, spool, and databases',
		'Browse'
	]) {
		await expect(page.getByRole('heading', { name: heading })).toBeVisible();
	}
	// The counts: by bucket, by state, and by the age of the evidence, each a link to its list.
	await expect(page.getByTestId('buckets')).toContainText('of 10');
	const figure = (name: string) =>
		page.getByTestId('state-figures').locator(`[data-figure="${name}"]`);
	for (const [name, words] of [
		['Down', /1\s*no answer/],
		['Degraded', /1\s*Packet loss/],
		['Unknown', /1\s*no fresh observation/],
		['Not polled', /1\s*Disabled/],
		['Evidence', /8 fresh\s*1 stale,\s*1 never/],
		['Circuits over 80%', /of 3/],
		['vakr itself', /Trouble\s*collector west/]
	] as const)
		await expect(figure(name)).toContainText(words);
	const stale = figure('Evidence').getByRole('link', { name: '1 stale' });
	await expect(stale).toHaveAttribute('href', '/devices?freshness=stale');
	// The WAN circuits are in the order of their own page (E.62 #7).
	const wan = page.locator('table:has(caption:text("WAN circuits")) tbody tr');
	await expect(wan).toHaveCount(3);
	const uses = await wan.evaluateAll(mostUsed);
	expect(uses).toEqual([...uses].sort((a, b) => b - a));
	const browse = await openPart(page, 'Browse');
	for (const heading of ['Carriers', 'Regions', 'Sites', 'Tags', 'Groups'])
		await expect(browse.getByRole('heading', { name: heading })).toBeVisible();
	await expect(browse.getByRole('link', { name: 'WAN circuits (3)' })).toBeVisible();
	await expect(page.getByText('Top utilization, p95 over 15m (east)')).toBeVisible();
	await page
		.getByRole('group', { name: 'Ranking window' })
		.getByRole('button', { name: '1h' })
		.click();
	await expect(page).toHaveURL(/window=1h/);
	await expect(page.getByText('Top utilization, p95 over 1h (east)')).toBeVisible();
});

test('UI-008: rankings, high priority, and WAN circuits', async ({ page }) => {
	await signIn(page);
	await page.goto('/rankings?window=1h&rows=25');
	await settled(page);
	await expect(page.getByText('Top errors over 1h (east)')).toBeVisible();
	const worst = page.locator('table:has(caption:text("Top errors")) tbody tr');
	await expect(worst.first()).toContainText('Gi1/0/5');
	// Two ports have 18 errors, and the traffic of the hour says which of them stands first.
	const few = worst.filter({ hasText: '18 (18 / 0)' });
	await expect(worst.nth(1)).toContainText('18 (18 / 0)');
	// 18 errors among many packets are few in a million, and never none.
	await expect(few.first().locator('td').nth(3)).toHaveText(/^(\d+\.\d+|under 0\.01)$/);
	// Dropped packets stand beside the errors, and are not added to them (E.57).
	await expect(few.locator('td', { hasText: /drops 0 \/ 90\s*$/ })).toHaveCount(1);
	await page.goto('/high-priority');
	await settled(page);
	await expect(page.locator('table tbody tr')).toHaveCount(1);
	const asked = page.waitForRequest((r) => new URL(r.url()).pathname === '/api/v1/wan-circuits');
	await page.goto('/wan');
	expect(new URL((await asked).url()).searchParams.get('sort')).toBe('attention_utilization');
	await settled(page);
	await expect(page.getByRole('columnheader', { name: /^Use/ })).toHaveAttribute(
		'aria-sort',
		'descending'
	);
	// Down first, then the fullest, by the higher of in and out (E.59 #8): the order is the API's.
	const fullest = (await (
		await page.request.get('/api/v1/wan-circuits?sort=attention_utilization')
	).json()) as { rows: { ref: { carrier_circuit_id: string } }[] };
	const circuits = fullest.rows.map((r) => r.ref.carrier_circuit_id);
	expect([...circuits].sort()).toEqual(['ACME-1001', 'GLX-2002', 'GLX-77']);
	await expect(page.locator('table tbody th strong')).toHaveText(circuits);
	await page.getByRole('button', { name: 'Device', exact: true }).click();
	await expect(page).toHaveURL(/\/wan\?sort=name$/);
	await expect(page.locator('table tbody th strong')).toHaveText([
		'ACME-1001',
		'GLX-2002',
		'GLX-77'
	]);
});

test('UI-001: collector health names the healthy and the silent collector', async ({ page }) => {
	await signIn(page);
	await page.goto('/health');
	await settled(page);
	await expect(page.locator('tr[data-collector="east"] [data-status]')).toHaveAttribute(
		'data-status',
		'green'
	);
	await expect(page.locator('tr[data-collector="west"] [data-status]')).toHaveAttribute(
		'data-status',
		'red'
	);
	await expect(page.getByText(/This page is about vakr itself/)).toBeVisible();
});

test('12.3, E.31: a list page names an address parameter it does not know, and shows the list', async ({
	page
}) => {
	await signIn(page);
	const notice = page.getByTestId('ignored-parameters');
	for (const [path, known] of [
		['/devices', 'carrier=ACME&density=compact'],
		['/interfaces', 'carrier=ACME&wan=true'],
		['/wan', 'carrier=ACME'],
		['/rankings', 'carrier=ACME&rows=25&window=1h'],
		['/identity-reviews', `device=${fixtures().devices['dist1']}`]
	] as const) {
		await page.goto(`${path}?${known}`);
		await settled(page);
		await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
		await expect(notice).toHaveCount(0);
		await page.goto(`${path}?provider=ACME&%3Cimg%20src%3Dx%3E=1`);
		await settled(page);
		await expect(notice).toContainText('provider, <img src=x>');
		await expect(notice.locator('img')).toHaveCount(0);
		await expect(page.locator('main table, main article').first()).toBeVisible();
	}
	// A filter that the page knows, with a value that it cannot read.
	await page.goto('/devices?region=not-a-uuid');
	await settled(page);
	await expect(notice).toContainText('Ignored in the address: region.');
	// Choosing a filter writes the address again, without the unknown parameter.
	await page.goto('/wan?provider=ACME');
	await settled(page);
	await moreFilters(page);
	await page.getByLabel('Carrier', { exact: true }).fill('ACME');
	await page.getByLabel('Carrier', { exact: true }).press('Tab');
	await expect(page).toHaveURL(/\/wan\?carrier=ACME$/);
	await expect(notice).toHaveCount(0);
});

test('DASH-002: the WAN circuits page says why it is empty, and offers no WAN choice', async ({
	page
}) => {
	await signIn(page);
	await page.goto('/wan?carrier=Nobody');
	await settled(page);
	await expect(page.getByText('No WAN circuit matches these filters.')).toBeVisible();
	await expect(page.getByRole('combobox', { name: 'WAN', exact: true })).toHaveCount(0);
	const none = { total: 0, limit: 100, next_cursor: null };
	await page.route('**/api/v1/wan-circuits?**', async (route) => {
		const answer = await route.fetch();
		await route.fulfill({ json: { ...(await answer.json()), rows: [], page: none } });
	});
	await page.goto('/wan');
	await settled(page);
	await expect(page.getByText('No interface is marked as a WAN circuit.')).toBeVisible();
});

test('UI-009: Enter in the Carrier box applies it, with the filters already chosen', async ({
	page
}) => {
	await signIn(page);
	for (const path of ['/devices', '/interfaces', '/wan', '/rankings']) {
		await page.goto(`${path}?include_retired=true`);
		await settled(page);
		await moreFilters(page);
		const carrier = page.getByLabel('Carrier', { exact: true });
		await carrier.fill('ACME');
		await carrier.press('Enter');
		await expect(page).toHaveURL(/carrier=ACME/);
		await settled(page);
		const query = new URL(page.url()).searchParams;
		expect([path, query.get('carrier'), query.get('include_retired')]).toEqual([
			path,
			'ACME',
			'true'
		]);
	}
});
