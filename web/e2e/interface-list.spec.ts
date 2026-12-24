/**
 * The list of interfaces: its two views, the state of a port in words, the order, and the
 * choice of one state (12.5, UI-002, UI-006, UI-011, WEB-T03, WEB-T09, Appendix E.59).
 *
 * The seed has no port that is down, so a test that needs one puts it in the API's answer.
 *
 * @packageDocumentation
 */
import AxeBuilder from '@axe-core/playwright';
import type { Locator, Page } from '@playwright/test';
import { ADMIN, expect, settled, signIn, test } from './support.ts';

const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

interface Row {
	ref: { interface_id: string; device: string; name: string };
	current: { state: object; link: object };
}

/**
 * The state of a watched port that lost its link.
 *
 * @param level - How much it matters.
 * @param minutes - How long ago.
 * @returns The API's `link`.
 */
const down = (level: string, minutes: number) => ({
	word: 'Down',
	level,
	since: new Date(Date.now() - minutes * 60_000).toISOString(),
	last_traffic_at: new Date(Date.now() - (minutes + 1) * 60_000).toISOString(),
	reason: null
});
/** What a test says of the first rows, from the top. */
const LINKS = [
	down('error', 25),
	down('warning', 5 * 60),
	down('attention', 3 * 24 * 60),
	down('none', 90),
	{ word: 'Admin down', level: 'neutral', since: null, last_traffic_at: null, reason: null },
	{
		word: 'Unknown',
		level: 'neutral',
		since: null,
		last_traffic_at: null,
		reason: 'the device gives no SNMP answer; the last one was 5 min ago'
	}
];

/**
 * Put ports that are not up at the top of the list's answer.
 *
 * @param page - The page, before it opens.
 */
async function lostLinks(page: Page): Promise<void> {
	await page.route(/\/api\/v1\/interfaces\?/, async (route) => {
		const answer = await route.fetch();
		const body = (await answer.json()) as { rows: Row[] };
		LINKS.forEach((link, i) => {
			const row = body.rows[i];
			if (!row) return;
			const pair = link.word === 'Admin down' ? 'down/down' : 'up/down';
			row.current = { ...row.current, link, state: { text: pair, value: pair, stale: false } };
		});
		await route.fulfill({ response: answer, json: body });
	});
}

/**
 * The state cell of a row.
 *
 * @param page - The list.
 * @param row - Its number, from 0.
 * @returns The cell.
 */
function stateCell(page: Page, row: number): Locator {
	return page.locator('main table tbody tr').nth(row).locator('td:has([data-link])');
}

test('E.59 #6, WEB-T09: a port reads as a word, with since when and its last traffic', async ({
	page
}) => {
	await signIn(page);
	await lostLinks(page);
	await page.goto('/interfaces?view=two');
	await settled(page);
	const time = String.raw`(\d\d:\d\d|[A-Z][a-z]{2} \d{1,2})`;
	for (const [row, sign, family] of [
		[0, '✖', 't-error'],
		[1, '◆', 't-warning'],
		[2, '▲', 't-attention']
	] as const) {
		const cell = stateCell(page, row);
		await expect(cell).toHaveText(
			new RegExp(`^\\s*${sign}\\s*Down\\s*since ${time}\\s*up/down, last traffic ${time}\\s*$`)
		);
		await expect(cell.locator('[data-link]')).toHaveClass(new RegExp(family));
	}
	// Nobody watches this one: plain words, no sign and no colour.
	await expect(stateCell(page, 3)).toHaveText(/^\s*Down\s*since .*up\/down, last traffic/);
	await expect(stateCell(page, 3).locator('[data-link]')).not.toHaveClass(/t-/);
	await expect(stateCell(page, 4)).toHaveText(/^\s*○\s*Admin down\s*down\/down\s*$/);
	await expect(stateCell(page, 5)).toHaveText(
		/^\s*\?\s*Unknown\s*was up\/down, the device gives no SNMP answer/
	);
	await expect(stateCell(page, 6)).toHaveText(/^\s*Up\s*up\/up\s*$/);
	for (const view of ['two', 'one']) {
		await page.goto(`/interfaces?view=${view}`);
		await settled(page);
		const scan = await new AxeBuilder({ page }).withTags(TAGS).analyze();
		expect(scan.violations.map((v) => `${v.id}: ${v.nodes[0]?.target}`)).toEqual([]);
	}
	await expect(stateCell(page, 0)).toHaveText(new RegExp(`Down\\s*last traffic ${time}\\s*$`));
});

test('E.59 #7: the page asks for the ports that are down first, and for one state', async ({
	page
}) => {
	const asked: URL[] = [];
	page.on('request', (r) => {
		const url = new URL(r.url());
		if (url.pathname === '/api/v1/interfaces') asked.push(url);
	});
	await signIn(page);
	await page.goto('/interfaces');
	await settled(page);
	expect(asked.at(-1)?.searchParams.get('sort')).toBe('attention');
	const state = page.getByRole('columnheader', { name: /State/ });
	await expect(state).toHaveAttribute('aria-sort', 'ascending');
	await page.getByRole('combobox', { name: 'State', exact: true }).selectOption('Up');
	await expect(page).toHaveURL(/\/interfaces\?state=Up$/);
	await settled(page);
	await expect(page.locator('main table [data-link="good"]').first()).toBeVisible();
	await page.getByRole('combobox', { name: 'State', exact: true }).selectOption('Down');
	await expect(page).toHaveURL(/\/interfaces\?state=Down$/);
	await settled(page);
	expect(asked.at(-1)?.searchParams.get('state')).toBe('Down');
	// The seed has one port that lost its link; the one that a person shut is another word.
	await expect(page.locator('main table tbody tr')).toHaveCount(1);
	await expect(page.locator('main table tbody tr')).toContainText('Gi0/0/5');
	await page.getByRole('combobox', { name: 'State', exact: true }).selectOption('Admin down');
	await expect(page).toHaveURL(/state=Admin/);
	await settled(page);
	await expect(page.locator('main table tbody tr')).toContainText('Gi0/0/6');
});

test('E.59 #7, UI-014: without telemetry no list says that no port is down', async ({
	page,
	degraded
}) => {
	await signIn(page, ADMIN, degraded.url);
	await page.goto(`${degraded.url}/interfaces?state=Down`);
	await expect(page.locator('[data-state="partial"]')).toContainText('Current values unavailable');
	await expect(page.locator('[data-state="empty"]')).toHaveText(
		/^No interface matches these filters\. \d+ are Unknown, and may be in this state too\.$/
	);
	await page.goto(`${degraded.url}/interfaces?state=Unknown`);
	await settled(page);
	await expect(page.locator('main table [data-link="neutral"]').first()).toBeVisible();
	await expect(page.getByText('may be in this state too')).toHaveCount(0);
});

test('E.59 #7: a list of one state says how many ports nobody knows', async ({ page }) => {
	await page.route(/\/api\/v1\/interfaces\?.*state=Up/, async (route) => {
		const answer = await route.fetch();
		await route.fulfill({ json: { ...(await answer.json()), unknown: 1 } });
	});
	await signIn(page);
	await page.goto('/interfaces?state=Up');
	await settled(page);
	await expect(page.getByTestId('unknown-ports')).toHaveText(
		'1 is Unknown, and may be in this state too.'
	);
	await page.goto('/interfaces');
	await settled(page);
	await expect(page.getByTestId('unknown-ports')).toHaveCount(0);
});

test('E.59 #9: a head with two values sorts by each, and says which', async ({ page }) => {
	await signIn(page);
	await page.goto('/interfaces');
	await settled(page);
	const traffic = page.getByRole('columnheader', { name: /^Traffic/ });
	const out = traffic.getByRole('button', { name: 'Traffic out' });
	await out.focus();
	await page.keyboard.press('Enter');
	await expect(page).toHaveURL(/sort=traffic_out/);
	await expect(traffic).toHaveAttribute('aria-sort', 'descending');
	await expect(out).toHaveAttribute('aria-pressed', 'true');
	await expect(page.getByTestId('announcer')).toHaveText('Sorted by Traffic out, busiest first');
	await settled(page);
	const answer = await page.request.get('/api/v1/interfaces?sort=traffic_out&limit=100');
	const { rows } = (await answer.json()) as { rows: Row[] };
	await expect(page.locator('main table tbody tr').first()).toContainText(rows[0]?.ref.name ?? '');
	await page.getByRole('button', { name: 'Interface name' }).click();
	await expect(page).toHaveURL(/sort=name/);
});

test('E.59 #2: the view is kept in the browser and in the address, and an address wins', async ({
	page
}) => {
	await signIn(page);
	await page.goto('/interfaces');
	await settled(page);
	const view = page.getByRole('group', { name: 'View' });
	const one = view.getByRole('button', { name: 'One line' });
	const two = view.getByRole('button', { name: 'Two lines' });
	await expect(two).toHaveAttribute('aria-pressed', 'true');
	await one.focus();
	await page.keyboard.press('Enter');
	await expect(page).toHaveURL(/view=one/);
	await expect(one).toHaveAttribute('aria-pressed', 'true');
	await expect(one).toBeFocused();
	await page.goto('/interfaces');
	await settled(page);
	await expect(one).toHaveAttribute('aria-pressed', 'true');
	await page.goto('/interfaces?view=two');
	await settled(page);
	await expect(two).toHaveAttribute('aria-pressed', 'true');
	await expect(page.getByTestId('ignored-parameters')).toHaveCount(0);
	await page.goto('/interfaces');
	await settled(page);
	await expect(one).toHaveAttribute('aria-pressed', 'true');
	await page.goto('/interfaces?view=three');
	await expect(page.getByTestId('ignored-parameters')).toContainText('view');
});

test('E.59 #2, UI-002: a row of one line opens, and holds every value of the other view', async ({
	page
}) => {
	await signIn(page);
	await page.goto('/interfaces?view=one&search=ACME-1001');
	await settled(page);
	const open = page.getByRole('button', { name: 'More about core1 Gi0/0/1' });
	await expect(open).toHaveAttribute('aria-expanded', 'false');
	await open.focus();
	await page.keyboard.press('Enter');
	await expect(open).toHaveAttribute('aria-expanded', 'true');
	const rest = page.locator('tr[data-more]');
	for (const value of [
		'WAN',
		'Dallas DC1',
		'ACME internet',
		'ACME · ACME-1001',
		'up/up',
		'active',
		'kpps',
		'in 500 Mb/s (circuit rate)',
		'out 50.0 Mb/s (circuit rate)',
		'192.0.2.1/30'
	]) {
		await expect(rest).toContainText(value);
	}
	await expect(rest.locator('dt')).toHaveText([
		'Tier and marks',
		'Site',
		'Alias',
		'Description',
		'Circuit',
		'State',
		'Lifecycle',
		'ifIndex',
		'Packets in / out',
		'Dropped packets in/out',
		'Capacity',
		'Addresses',
		'Age'
	]);
	await page.keyboard.press('Enter');
	await expect(rest).toHaveCount(0);
});
