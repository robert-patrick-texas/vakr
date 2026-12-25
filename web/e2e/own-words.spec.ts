/**
 * A page says one thing once, and what it warns of (UI-011, UI-014, META-008; Appendix E.62 #24, #28, #31 and
 * #32): one start time for an outage, how often a port lost its link, what is not set, and Sign out that asks.
 *
 * @packageDocumentation
 */
import { ADMIN, OPERATOR, expect, fixtures, rewrite, settled, signIn, test } from './support.ts';

test('E.62 #31: one outage has one start time on a page', async ({ page }) => {
	await signIn(page);
	// The poll that found the device down is one step of the strip before the first one with no answer.
	let since = '';
	const { devices, sites } = fixtures();
	type Loss = { points: { t: string; value: number | null }[] };
	await rewrite(page, /\/history\/reachability$/, (json: { positions: { loss: Loss }[] }) => {
		const points = json.positions[0]?.loss.points ?? [];
		const from = points.findLastIndex((p) => p.value !== null && p.value < 100) + 1;
		since = new Date(Date.parse(points[from]?.t ?? '') - 60_000).toISOString();
	});
	const seen = page.waitForResponse((r) => r.url().includes('/history/reachability'));
	await page.goto(`/devices/${devices['branch3']}`);
	await seen;
	await settled(page);
	type Row = { name: string; status_since: string | null };
	await rewrite(page, /\/devices\/[0-9a-f-]{36}$/, (json: { row: Row }) => (json.row.status_since = since)); // prettier-ignore
	await rewrite(page, /\/api\/v1\/devices$/, (json: { rows: Row[] }) => {
		for (const row of json.rows) if (row.name === 'branch3') row.status_since = since;
	});
	for (const path of [
		`/devices/${devices['branch3']}`,
		`/sites/${sites['Austin']}?device=${devices['branch3']}`
	]) {
		await page.goto(path);
		await settled(page);
		const strip = page.getByTestId('ping-words');
		// An outage that began before midnight has its day too: "12-24 23:39", "Dec 24 23:39".
		const words = /No answer since (?:\d\d-\d\d )?(\d\d:\d\d)/;
		await expect(strip).toContainText(words);
		const [, told] = words.exec((await strip.textContent()) ?? '') ?? [];
		const head = page.locator('[data-testid="status-since"], [data-glance] .row').first();
		await expect(head).toContainText(new RegExp(`since ([A-Z][a-z]{2} \\d+ )?${told}`));
	}
});

test('E.62 #28: a port that lost its link several times says so on its own page', async ({
	page
}) => {
	await signIn(page);
	let times: number | null = 4;
	await rewrite(page, /\/interfaces\/[0-9a-f-]{36}$/, (json: { links_lost: number | null }) => {
		json.links_lost = times;
	});
	const open = async () => {
		await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}`);
		await settled(page);
	};
	await open();
	await expect(page.getByTestId('port-state')).toContainText('Up');
	const losses = page.getByTestId('port-losses');
	await expect(losses).toHaveText('lost its link 4 times in the last 24 h');
	for (times of [1, 0, null]) {
		await open();
		await expect(losses).toHaveCount(0);
	}
});

test('E.62 #32: a warning names what is not set', async ({ page }) => {
	await signIn(page, ADMIN);
	await page.goto('/devices/new');
	await settled(page);
	await page.getByLabel('Name', { exact: true }).fill('no-credential');
	await page.getByLabel('Poll address').fill('192.0.2.77');
	await page.getByRole('button', { name: 'Add device', exact: true }).click();
	await expect(page.getByTestId('device-saved')).toContainText(
		'Warning: SNMP credential: not set; SNMP polling will fail'
	);
});

test('E.62 #24: Sign out asks as any other way out', async ({ page }) => {
	await signIn(page, OPERATOR);
	const asked: string[] = [];
	let leave = false;
	page.on('dialog', (dialog) => {
		asked.push(dialog.message());
		void (leave ? dialog.accept() : dialog.dismiss());
	});
	const out = page.getByRole('button', { name: 'Sign out' });
	const tags = page.getByLabel('Tags of access10', { exact: true });
	await page.goto(`/devices/${fixtures().devices['access10']}`);
	await settled(page);
	await page.getByRole('button', { name: /^Change tags of/ }).click();
	await tags.fill('x'.repeat(200)); // a tag is far shorter: vakr refuses it
	await out.click();
	await expect(page.getByTestId('page-waits')).toHaveText(
		'This page stays open: the text is not saved.'
	);
	await expect(tags).toHaveValue('x'.repeat(200));
	await page.getByRole('button', { name: 'Leave without saving' }).click();
	await expect(page).toHaveURL(/\/login/);
	// A form asks its question.
	await signIn(page, OPERATOR);
	await page.goto(`/devices/${fixtures().devices['access10']}/edit`);
	await settled(page);
	await page.getByLabel('Comment', { exact: true }).fill('typed');
	await out.click();
	await expect.poll(() => asked).toEqual(['Leave this page? What you typed is not saved.']);
	await expect(page.getByLabel('Comment', { exact: true })).toHaveValue('typed');
	leave = true;
	await out.click();
	await expect(page).toHaveURL(/\/login/);
});
