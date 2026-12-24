/**
 * The overview on a wall is one screen and never scrolls (UI-013, DASH-T06; Appendix E.62 #26 and #27).
 *
 * @packageDocumentation
 */
import { asEnterprise } from './enterprise.ts';
import { newToken, setUp, shown } from './kiosk-support.ts';
import { sideways } from './laptop-support.ts';
import { expect, test } from './support.ts';

const SCREENS = [
	{ width: 1920, height: 1080 },
	{ width: 1366, height: 768 }
];

test('E.62 #26: the whole overview stands on one screen, by name and as squares', async ({
	page,
	request
}) => {
	const { token } = await newToken(request);
	await setUp(page, token);
	await asEnterprise(page);
	for (const screen of SCREENS) {
		await page.setViewportSize(screen);
		for (const view of ['names', 'squares']) {
			await page.goto(`/kiosk/overview?view=${view}`);
			await shown(page);
			const at = `${view} at ${screen.width}`;
			const over = await page.evaluate(
				() => document.documentElement.scrollHeight - document.documentElement.clientHeight
			);
			expect(over, at).toBeLessThanOrEqual(0);
			expect(await sideways(page), at).toEqual([]);
			for (const heading of [
				view === 'names' ? 'Needs attention' : 'Devices by site',
				'WAN circuits, fullest first',
				'High-priority interfaces',
				'Top use (p95), 15m',
				'Top errors, 15m',
				'Recent events'
			])
				await expect(page.getByRole('heading', { name: heading })).toBeInViewport({ ratio: 1 });
			// No row is cut in half: a row is whole, or it is counted in the heading.
			const cut = await page.locator('[data-fit]:visible').evaluateAll(
				(rows) =>
					rows.filter((row) => {
						const block = row.closest('.rows')?.getBoundingClientRect();
						return block && row.getBoundingClientRect().bottom > block.bottom + 1;
					}).length
			);
			expect(cut, at).toBe(0);
		}
	}
	await expect(page.getByTestId('wall-devices').getByText('Mesa Campus')).toBeVisible();
	await expect(page.locator('main a')).toHaveCount(0); // a tap leads nowhere
});

test('E.62 #26: what does not fit is counted, and the worst comes first', async ({
	page,
	request
}) => {
	const { token } = await newToken(request);
	await setUp(page, token);
	await page.setViewportSize({ width: 1366, height: 768 });
	await page.goto('/kiosk/overview');
	await shown(page);
	const errors = page.locator('section', {
		has: page.getByRole('heading', { name: /^Top errors/ })
	});
	const rows = errors.locator('tbody tr');
	const total = await rows.count();
	const visible = await rows.locator('visible=true').count();
	expect(visible).toBeGreaterThan(2);
	if (visible < total)
		await expect(errors.getByRole('heading')).toContainText(`and ${total - visible} more`);
	await expect(page.getByTestId('wall-devices').locator('tbody tr').first()).toContainText(
		'branch3'
	);
});

test('E.62 #27, DASH-T06: two requests for each refresh, and a wrong view is refused in words', async ({
	page,
	request
}) => {
	const { token } = await newToken(request);
	await setUp(page, token);
	await page.clock.install();
	const reads: string[] = [];
	page.on('request', (r) => {
		const { pathname } = new URL(r.url());
		if (pathname.startsWith('/api/v1/') && !/auth|version/.test(pathname)) reads.push(pathname);
	});
	await page.goto('/kiosk/overview');
	await shown(page);
	const wanted = ['/api/v1/overview', '/api/v1/site-summaries'];
	expect([...reads].sort()).toEqual(wanted);
	reads.length = 0;
	await page.clock.fastForward('00:31');
	await expect.poll(() => [...reads].sort()).toEqual(wanted);
	await page.goto('/kiosk/overview?view=map');
	await expect(page.getByText('view must be one of names, squares.')).toBeVisible();
});
