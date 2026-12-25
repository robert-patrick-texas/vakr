/**
 * Pages and walls with names of real length: device names of 30 to 45 characters in one domain, circuit IDs of
 * 22 and ports with a sub-interface (UI-011, UI-013, RATE-008; Appendix E.62 #14, #26, #29 and #30).
 *
 * @packageDocumentation
 */
import type { Locator, Page } from '@playwright/test';
import { newToken, setUp, shown } from './kiosk-support.ts';
import { sideways } from './laptop-support.ts';
import { DOMAIN, realName, realNames, seen } from './real-names.ts';
import { expect, fixtures, settled, signIn, test } from './support.ts';

const WALLS = [
	{ width: 1366, height: 768 },
	{ width: 1920, height: 1080 }
];
interface Reading {
	text: string;
	value: number | null;
	stale: boolean;
}
interface Circuit {
	ref: { interface_id: string; device: string; name: string };
	current: Record<'in_util' | 'out_util', Reading> & { link: object };
}
interface Circuits {
	rows: Circuit[];
	page: { total: number };
}

/**
 * Check that a table's numbers stand on the line of their direction: in with in, and out with out.
 *
 * @param table - The table of circuits.
 * @returns How far a use stands from the traffic beside it, in pixels, where it is not on its line.
 */
async function offLine(table: Locator): Promise<string[]> {
	return table.locator('tbody tr').evaluateAll((rows) =>
		rows.flatMap((row) => {
			const middle = (e: Element | null | undefined) => {
				const box = e?.getBoundingClientRect();
				return box ? box.top + box.height / 2 : NaN;
			};
			const uses = [...row.querySelectorAll('.use')];
			const cell = uses[0]?.closest('td')?.previousElementSibling;
			const rates = [...(cell?.querySelectorAll('.value') ?? [])];
			return uses.flatMap((use, i) => {
				const bar = use.querySelector('.bar');
				const line = middle(rates[i]);
				const far = [middle(use.querySelector('.value')) - line];
				// A bar that is there stands beside its number.
				const room = use.getBoundingClientRect();
				if (bar && bar.getBoundingClientRect().top < room.bottom) far.push(middle(bar) - line);
				return far
					.filter((px) => !(Math.abs(px) <= 3))
					.map((px) => `${i ? 'out' : 'in'}: ${px} px`);
			});
		})
	);
}

for (const domains of ['one domain', 'two domains'])
	test(`E.62 #29, F-1: a use stands on the line of its direction, with names in ${domains}`, async ({
		page
	}) => {
		await signIn(page);
		await realNames(page, (path, json: Circuits) => {
			if (!path.endsWith('/wan-circuits')) return;
			// With another domain on the page none can be left out: the names take all the room.
			const [, other] = json.rows;
			if (domains === 'two domains' && other)
				other.ref.device = other.ref.device.replace('.net.', '.lab-and-staging.');
		});
		const table = page.locator('table:has(caption:text("WAN circuits"))');
		for (const width of [1351, 1265])
			for (const path of ['/wan', `/sites/${fixtures().sites['Dallas DC1']}`]) {
				await page.setViewportSize({ width, height: 640 });
				await page.goto(path);
				await settled(page);
				await expect(table.locator('.use').first()).toBeVisible();
				expect(await offLine(table), `${path} at ${width}`).toEqual([]);
				expect(await sideways(page), `${path} at ${width}`).toEqual([]);
			}
	});

/**
 * Open a display of the wall with names of real length.
 *
 * @param page - The page, set up as a display.
 * @param board - Such as `rankings`.
 */
async function openWall(page: Page, board: string): Promise<void> {
	await page.goto(`/kiosk/${board}`);
	await shown(page);
	const over = await page.evaluate(
		() => document.documentElement.scrollHeight - document.documentElement.clientHeight
	);
	expect(over, `${board}: nobody scrolls a wall`).toBeLessThanOrEqual(0);
	expect(await sideways(page), board).toEqual([]);
}

test('E.62 #30, F-2: the wall has all ten rows of both rankings, and breaks no word', async ({
	page,
	request
}) => {
	await setUp(page, (await newToken(request)).token);
	await realNames(page);
	for (const screen of WALLS) {
		await page.setViewportSize(screen);
		await openWall(page, 'rankings');
		for (const name of ['Top utilization', 'Top errors']) {
			const table = page.getByRole('region', { name, exact: true }).locator('table').first();
			await expect(table.locator('tbody tr:visible')).toHaveCount(10);
			for (const row of await table.locator('tbody tr').all())
				await expect(row).toBeInViewport({ ratio: 1 });
			const broken = await table.locator('th, tbody td').evaluateAll((cells) =>
				cells.flatMap((cell) => {
					const texts = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
					const found: string[] = [];
					for (let text = texts.nextNode(); text; text = texts.nextNode())
						for (const word of (text.textContent ?? '').matchAll(/\S+/g)) {
							const range = document.createRange();
							range.setStart(text, word.index);
							range.setEnd(text, word.index + word[0].length);
							if (new Set([...range.getClientRects()].map((r) => Math.round(r.top))).size > 1)
								found.push(word[0]);
						}
					return found;
				})
			);
			expect(broken, `${name} at ${screen.width}`).toEqual([]);
		}
	}
});

test('E.62 #26, F-3: across a room each device is told from the others, and what happened to it', async ({
	page,
	request
}) => {
	await setUp(page, (await newToken(request)).token);
	const routers = ['hou-dc1-wan-rtr-01', 'hou-dc1-wan-rtr-02', 'hou-dc1-distribution-wan-rtr-03'];
	await realNames(page, (path, json: { wan: Circuits }) => {
		if (!path.endsWith('/overview')) return;
		json.wan.rows.forEach((row, i) => (row.ref.device = `${routers[i]}${DOMAIN}`));
	});
	for (const screen of WALLS) {
		await page.setViewportSize(screen);
		await openWall(page, 'overview');
		const names = page.locator('main .cut[title*="hou-dc1"]');
		const whole = await names.evaluateAll((all) =>
			all.filter((e) => e.checkVisibility()).map((e) => (e as HTMLElement).title)
		);
		const read = await seen(names);
		expect(read).toHaveLength(whole.length);
		// One name never reads as another one, and no row spends its room on the domain that all have.
		const byText = Map.groupBy(whole, (_, i) => read[i]);
		for (const [text, meant] of byText) expect(new Set(meant).size, text).toBe(1);
		for (const text of read) expect(text).not.toContain('example');
		for (const router of routers) expect(whole).toContain(`${router}${DOMAIN}`);
		const events = page.locator('.event:visible');
		const lines = await seen(events);
		expect(lines.some((line) => /^\d\d:\d\d ?went down ?hou-/.test(line))).toBe(true);
		expect(lines.some((line) => /^\d\d:\d\d ?came back ?hou-/.test(line))).toBe(true);
	}
	// The whole name is there for whoever asks.
	const first = page.locator(`.cut[title="${routers[0]}${DOMAIN}"]`).first();
	await expect(first.locator('.sr-only')).toHaveText(`${routers[0]}${DOMAIN}`);
});

test('E.62 #14, F-3: the lists of the pages leave the shared domain out too, and link the whole name', async ({
	page
}) => {
	await signIn(page);
	await realNames(page);
	await page.setViewportSize({ width: 1265, height: 640 });
	for (const path of [
		'/',
		'/devices',
		'/interfaces',
		'/wan',
		`/sites/${fixtures().sites['Austin']}`
	]) {
		await page.goto(path);
		await settled(page);
		const read = await seen(page.locator('main .cut[title$=".example.com"]'));
		expect(read.length, path).toBeGreaterThan(0);
		for (const text of read) expect(text, path).toMatch(/^hou-dc1-[^.]*$/);
	}
	await page.goto('/devices');
	await page.getByRole('link', { name: realName('access2'), exact: true }).click();
	await expect(page.getByRole('heading', { level: 1 })).toHaveText(realName('access2'));
});

test('E.62 #30: the wall says how many more circuits and interfaces there are', async ({
	page,
	request
}) => {
	await setUp(page, (await newToken(request)).token);
	const ALL = 30;
	await realNames(page, (path, json: Circuits) => {
		if (!/\/(wan-circuits|high-priority)$/.test(path)) return;
		const [row] = json.rows;
		while (row && json.rows.length < 20)
			json.rows.push({ ...row, ref: { ...row.ref, interface_id: crypto.randomUUID() } });
		json.page.total = ALL;
	});
	for (const [board, noun] of [
		['wan', 'circuits'],
		['high-priority', 'interfaces']
	] as const)
		for (const screen of WALLS) {
			await page.setViewportSize(screen);
			await openWall(page, board);
			const rows = page.locator('main tbody tr:visible');
			const count = await rows.count();
			expect(count).toBeGreaterThan(2);
			await expect(rows.last()).toBeInViewport({ ratio: 1 });
			await expect(page.getByTestId('wall-rest')).toHaveText(`and ${ALL - count} more ${noun}`);
			await expect(page.getByTestId('wall-rest')).toBeInViewport({ ratio: 1 });
			if (board === 'wan') await expect(page.getByTestId('marks-key')).toBeInViewport({ ratio: 1 });
		}
});

test('E.62 #7, F-4: a circuit that carries nothing now is not counted as full', async ({
	page
}) => {
	await signIn(page);
	let change: (rows: Circuit[]) => void = () => undefined;
	await realNames(page, (path, json: { wan: Circuits }) => {
		if (!path.endsWith('/overview')) return;
		// The traffic of the seed follows the time of day, so the test says which three are full.
		json.wan.rows.forEach((row, n) => {
			row.current.link = { ...row.current.link, word: 'Up' };
			for (const way of ['in_util', 'out_util'] as const)
				row.current[way] = { ...row.current[way], value: n < 3 ? 90 : 10, stale: false };
		});
		change(json.wan.rows);
	});
	const figure = page.locator('[data-figure="Circuits over 80%"] .value');
	const open = async (next: typeof change) => {
		change = next;
		await page.goto('/');
		await settled(page);
	};
	await open(() => undefined);
	await expect(figure).toHaveText('3');
	const word = (row: Circuit | undefined, is: string) => {
		if (row) row.current.link = { ...row.current.link, word: is, level: 'neutral' };
	};
	const old = (row: Circuit | undefined) => {
		if (!row) return;
		for (const way of ['in_util', 'out_util'] as const)
			row.current[way] = { ...row.current[way], stale: true };
	};
	await open((rows) => word(rows[0], 'Down')); // down, and its last value is still full
	await expect(figure).toHaveText('2');
	await open((rows) => {
		word(rows[0], 'Unknown'); // its router gives no answer
		old(rows[1]);
	});
	await expect(figure).toHaveText('1');
});
