/**
 * The device page: completeness, primary interfaces first, bounded graph cards, latency smoke
 * (WEB-T02, WEB-T03, WEB-T05, WEB-T11; UI-003, UI-006, UI-016, UI-017, ICMP-009).
 *
 * @packageDocumentation
 */
import { expect, fixtures, openAndRead, settled, signIn, test } from './support.ts';

test.beforeEach(async ({ page }) => {
	await signIn(page);
});

test('WEB-T02: the device page shows system, reachability, SNMP, uptime, and freshness', async ({
	page
}) => {
	await page.goto(`/devices/${fixtures().devices['core1']}`);
	await settled(page);
	await expect(page.getByRole('heading', { level: 1, name: 'core1' })).toBeVisible();
	const facts = page.getByTestId('device-facts');
	for (const label of [
		'ICMP',
		'Probes',
		'Latency',
		'Jitter',
		'SNMP',
		'sysUpTime',
		'Poll interval',
		'Last poll',
		'Freshness',
		'Collector',
		'System name',
		'System description',
		'Object ID',
		'Contact',
		'Location',
		'Comment'
	]) {
		await expect(facts.locator('dt', { hasText: new RegExp(`^${label}$`) })).toHaveCount(1);
	}
	// No discovery stored core1's system group in this fleet (E.52).
	await expect(facts.locator('dt:text-is("System description") + dd')).toHaveText(
		'— (not discovered yet)'
	);
	await expect(page.getByText(/not kept in inventory/)).toHaveCount(0);
	await expect(page.getByText(/not proof of chassis or OS uptime/)).toBeVisible();
	await expect(page.getByRole('heading', { name: 'Interfaces (30)' })).toBeVisible();
});

test('WEB-T03, UI-017, E.42: Primary in full, by rank; others on demand, WAN first', async ({
	page
}) => {
	await page.goto(`/devices/${fixtures().devices['core1']}`);
	await settled(page);
	const tables = page.locator('table:has(caption:text("Primary interfaces"))');
	// An admin's rows start with a check box (E.45 #20) and an Order box (E.49 #14).
	await expect(tables.locator('tbody tr td:nth-child(3) a')).toHaveText([
		'Gi0/0/3',
		'Te1/0/1',
		'Te1/0/2',
		'Gi0/0/4'
	]);
	// The marks stand beside the name, in the same cell (E.59 #1).
	await expect(tables.locator('tbody tr td:nth-child(3)')).toHaveText([
		/High priority/,
		/Sticky\s*Primary/,
		/Sticky\s*Primary/,
		/Primary/
	]);
	const otherRequests: string[] = [];
	page.on('request', (r) => {
		if (r.url().includes('interest=secondary')) otherRequests.push(r.url());
	});
	expect(otherRequests).toEqual([]);
	await page.getByRole('button', { name: 'Show other interfaces' }).click();
	const other = page.locator(
		'table:has(caption:text("Other interfaces")) tbody tr td:nth-child(3) a'
	);
	await expect(other.first()).toHaveText('Gi0/0/1');
	expect((await other.allTextContents()).slice(0, 3)).toEqual(['Gi0/0/1', 'Gi0/0/2', 'Gi1/0/1']);
	expect(otherRequests.length).toBeGreaterThan(0);
	await expect(page.getByText(/Page 1: 25 of 26 interfaces/)).toBeVisible();
});

test('WEB-T11, UI-016: graph cards in priority order, bounded pages, lazy bounded graphs', async ({
	page
}) => {
	const graphs: string[] = [];
	const lists: string[] = [];
	page.on('request', (r) => {
		const url = new URL(r.url());
		if (url.pathname.endsWith('/history/traffic')) graphs.push(url.search);
		if (url.pathname.endsWith('/interfaces') && url.pathname.includes('/devices/'))
			lists.push(url.search);
	});
	await page.goto(`/devices/${fixtures().devices['core1']}?view=graphs`);
	const cards = page.locator('article.graph-card');
	await expect(cards).toHaveCount(12);
	expect((await cards.locator('h3 a').allTextContents()).slice(0, 6)).toEqual([
		'Gi0/0/3',
		'Te1/0/1',
		'Te1/0/2',
		'Gi0/0/4',
		'Gi0/0/1',
		'Gi0/0/2'
	]);
	expect(lists.some((q) => q.includes('limit=12'))).toBe(true);
	expect(lists.every((q) => /limit=(12|500)\b/.test(q) || q.includes('interest='))).toBe(true);
	// Below the fold, no card has asked for its graph yet.
	await expect(page.locator('[data-state="deferred"]')).toHaveCount(12);
	expect(graphs).toEqual([]);
	await cards.first().scrollIntoViewIfNeeded();
	await expect.poll(() => graphs.length).toBeGreaterThan(0);
	expect(graphs.length).toBeLessThanOrEqual(12);
	expect(graphs.every((q) => q.includes('max_points=120'))).toBe(true);
	await page.getByRole('button', { name: 'Next' }).click();
	await expect(cards.first().locator('h3 a')).not.toHaveText('Gi0/0/3');
	await expect(cards).toHaveCount(12);
});

test('WEB-T05, ICMP-009: the smoke and loss match the source data', async ({ page }) => {
	const id = fixtures().devices['core1'];
	const source = await openAndRead(
		page,
		`/devices/${id}?range=6h`,
		`/api/v1/devices/${id}/history/reachability?range=6h`
	);
	await settled(page);
	const east = source.positions.find((p: { position: string }) => p.position === 'east');
	const losses = east.loss.points.map((p: { value: number | null }) => p.value);
	const lossy = losses.filter((v: number | null) => v !== null && v > 0).length;
	const dark = losses.filter((v: number | null) => v === 100).length;
	expect([lossy, dark]).toEqual([3, 1]);
	const section = page.getByRole('region', { name: 'Latency from east' });
	await expect(section.getByText(`Polls with loss: ${lossy} of`)).toBeVisible();
	await expect(section.getByText(`with every probe lost: ${dark}.`)).toBeVisible();
	const probes = east.probes.flatMap((p: { rtts_us: (number | null)[] }) => p.rtts_us);
	const answered = probes.filter((r: number | null) => r !== null).length;
	await expect(section.getByText(`${answered} of ${probes.length} probes answered`)).toBeVisible();
	await expect(
		section.locator('table.summary tr', { hasText: 'Loss (east)' }).locator('td').nth(4)
	).toHaveText('100 %');
});
