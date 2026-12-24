/**
 * One master time zone on every page, named beside each time (TIME-003, ADR-039).
 *
 * The seeded server's `time.timezone` is America/Chicago, and the browser
 * runs in Asia/Tokyo, so a time drawn in the browser's own zone would show.
 * TIME-T08: single times name the master time zone on the 24-hour clock.
 * TIME-T09: the session answer, a graph, the state timeline, the device's
 * graph cards and the overview use the same zone, and name it.
 *
 * @packageDocumentation
 */
import { OPERATOR, expect, fixtures, openPart, settled, signIn, test } from './support.ts';

const ZONED = /\d{4}-\d\d-\d\d [0-2]\d:\d\d:\d\d C[DS]T/;

test.use({ timezoneId: 'Asia/Tokyo' });

test('TIME-T08: single times name the master time zone, never the browser’s', async ({ page }) => {
	await signIn(page, OPERATOR);
	const who = await (await page.request.get('/api/v1/auth/session')).json();
	expect(who.timezone).toBe('America/Chicago');
	await page.goto('/identity-reviews');
	await settled(page);
	await expect(page.locator('article.review').first()).toContainText(
		new RegExp(`Opened ${ZONED.source}`)
	);
	await page.goto('/health');
	await settled(page);
	await expect(page.getByText(/running since/)).toContainText(ZONED);
	await expect(page.getByText(/running since/)).not.toContainText(/JST|UTC/);
});

test('TIME-T09: graphs, the state timeline, graph cards and the overview use one zone', async ({
	page
}) => {
	await signIn(page, OPERATOR);
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/2']}?range=6h`);
	await settled(page);
	const numbers = await openPart(page, 'Numbers of these graphs');
	await expect(numbers.getByTestId('zone')).toHaveText('Times in America/Chicago');
	const timeline = page.locator('section[aria-labelledby="timeline-h"]');
	await expect(timeline.getByTestId('zone')).toHaveText('Times in America/Chicago');
	await page.goto(`/devices/${fixtures().devices['core1']}?view=graphs`);
	const cards = page.locator('section[aria-labelledby="ifaces-h"]');
	await expect(cards.getByTestId('zone')).toHaveText('Times in America/Chicago');
	await page.goto('/');
	await settled(page);
	const events = page.locator('section[aria-labelledby="events-h"] li');
	await expect(events.first()).toContainText(ZONED);
});
