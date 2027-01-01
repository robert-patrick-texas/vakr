/**
 * The overview on a wall is one screen and never scrolls (UI-013, DASH-T06; Appendix E.62 #26 and #27).
 *
 * @packageDocumentation
 */
import type { OverviewView } from '#lib/api/types.ts';
import { asEnterprise } from './enterprise.ts';
import { newToken, setUp, shown } from './kiosk-support.ts';
import { sideways } from './laptop-support.ts';
import { seen } from './real-names.ts';
import { expect, test } from './support.ts';
import { LONGER, WORDS, longNames } from './wide-rows.ts';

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
				'Top use p95, 15m',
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

test('E.62 #26, S-5: with long names and ports down, the names give way and no state is cut', async ({
	page,
	request
}) => {
	const { token } = await newToken(request);
	await setUp(page, token);
	const cut: string[] = [];
	for (const [screen, word] of SCREENS.flatMap((s) => WORDS.map((w) => [s, w] as const))) {
		await page.setViewportSize(screen);
		await longNames(page, word, LONGER);
		await page.goto('/kiosk/overview');
		await shown(page);
		await expect(page.locator('[data-link]', { hasText: word }).first()).toBeVisible();
		const found = await page.locator('main section tr:visible').evaluateAll((rows) =>
			rows.flatMap((row) => {
				const block = row.closest('section') as HTMLElement;
				const edge = block.getBoundingClientRect().right;
				const title = block.querySelector('h2')?.textContent.trim();
				const cells = [...row.querySelectorAll('td')];
				return cells
					.filter((cell) => {
						const wide = cell.getBoundingClientRect().right > edge + 0.5;
						// A name may be cut, with "…"; the other cells are whole.
						const lost = !cell.matches('.cut') && cell.scrollWidth > cell.clientWidth + 1;
						return wide || lost;
					})
					.map((cell) => `${title}: ${cell.textContent.trim().slice(0, 30)}`);
			})
		);
		cut.push(...found.map((f) => `${screen.width}, ${word}, ${f}`));
	}
	expect([...new Set(cut)]).toEqual([]);
	// A short name has the room that it needs, and is whole.
	expect(await seen(page.getByTestId('wall-devices').locator('.cut[title="branch3"]'))).toEqual([
		'branch3'
	]);
	// What is left of a long name is still a name: its beginning and its end, without the shared domain.
	await page.setViewportSize({ width: 1366, height: 768 });
	const names = page.locator('section', { hasText: 'High-priority interfaces' }).locator('td.both');
	const box = await names.first().boundingBox();
	expect(box?.width).toBeGreaterThan(110);
	const [name = ''] = await seen(names.first().locator('.cut'));
	const stem = LONGER.replace('.example.net', '');
	expect(stem.startsWith(name.slice(0, 3))).toBe(true);
	expect(name.endsWith(stem.slice(-8))).toBe(true);
});

test('E.87 #2: on the wall a row of the other collector names it, and a long name gives way to it', async ({
	page,
	request
}) => {
	const { token } = await newToken(request);
	await setUp(page, token);
	await page.route(/\/api\/v1\/overview(\?|$)/, async (route) => {
		const answer = await route.fetch();
		const body = (await answer.json()) as Pick<OverviewView, 'wan' | 'high_priority'>;
		for (const row of [...body.wan.rows, ...body.high_priority.rows]) {
			row.position = 'west';
			row.ref.device = LONGER;
		}
		await route.fulfill({ response: answer, json: body });
	});
	for (const screen of SCREENS) {
		await page.setViewportSize(screen);
		await page.goto('/kiosk/overview');
		await shown(page);
		for (const title of ['WAN circuits, fullest first', 'High-priority interfaces']) {
			const block = page.locator('section', { has: page.getByRole('heading', { name: title }) });
			const marks = block.locator('tbody tr:visible').getByTestId('from-collector');
			await expect(marks.first(), `${title} at ${screen.width}`).toContainText('West');
			const cut = await marks.evaluateAll(
				(all) =>
					all.filter((mark) => {
						const edge = mark.closest('td')?.getBoundingClientRect().right ?? 0;
						return mark.getBoundingClientRect().right > edge + 0.5;
					}).length
			);
			expect(cut, `${title} at ${screen.width}`).toBe(0);
		}
	}
});

test('E.62 #26, S-9: the heading counts the devices that did not fit, not the lines', async ({
	page,
	request
}) => {
	const { token } = await newToken(request);
	await setUp(page, token);
	await asEnterprise(page);
	await page.setViewportSize({ width: 1366, height: 768 });
	await page.goto('/kiosk/overview');
	await shown(page);
	const block = page.getByTestId('wall-devices');
	const counts = async (rows: string) =>
		(
			await block
				.locator(rows)
				.evaluateAll((all) => all.map((r) => Number((r as HTMLElement).dataset['count'])))
		).reduce((n, one) => n + one, 0);
	await page.setViewportSize({ width: 1366, height: 560 });
	await expect(block.locator('tbody tr[hidden]')).not.toHaveCount(0);
	const hidden = await counts('tbody tr[hidden]');
	expect(hidden + (await counts('tbody tr:not([hidden])'))).toBe(185);
	await expect(block.getByRole('heading')).toContainText(`and ${hidden} more devices`);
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
