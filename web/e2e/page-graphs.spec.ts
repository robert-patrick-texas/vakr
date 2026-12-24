/**
 * The graphs of a page as one picture (UI-010, UI-011, UI-017, WEB-T08, WEB-T09; Appendix E.58):
 * one cursor over all of them, the views of an interface, the state of a port, and dropped
 * packets.
 *
 * Where the seed has no such interface, the test changes the API's answer on its way to the page.
 *
 * @packageDocumentation
 */
import { expect, fixtures, openPart, rewrite, settled, signIn, test } from './support.ts';

test.beforeEach(async ({ page }) => signIn(page));

test('E.58 #13: the pointer over one graph marks the moment in all of them', async ({ page }) => {
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?range=6h&view=three`);
	await settled(page);
	const graphs = ['traffic', 'utilization', 'errors', 'packets'];
	const lines = () =>
		page.evaluate(
			(names) =>
				names.map((name) => {
					const over = document.querySelector(`[data-graph="${name}"] .u-over`);
					const line = over?.querySelector('.u-cursor-x');
					if (!over || !line) return -1;
					const at = line.getBoundingClientRect().left - over.getBoundingClientRect().left;
					return at / over.getBoundingClientRect().width;
				}),
			graphs
		);
	const moment = page.getByTestId('moment').first();
	await expect(moment).toHaveText('Newest values');
	expect((await lines()).every((at) => at < 0)).toBe(true);
	const over = page.locator('[data-graph="traffic"] .u-over');
	const box = (await over.boundingBox()) ?? { x: 0, y: 0, width: 0, height: 0 };
	await page.mouse.move(box.x + box.width / 4, box.y + 40);
	await expect(moment).toHaveText(/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/);
	await expect.poll(async () => Math.min(...(await lines()))).toBeGreaterThan(0.2);
	for (const at of await lines()) expect(Math.abs(at - 0.25)).toBeLessThan(0.02);
	await expect(page.locator('.over line')).toHaveAttribute('x1', /^2[45]\.\d+%$/); // the states
	await page.mouse.move(5, 5);
	await expect(moment).toHaveText('Newest values');
	await expect.poll(async () => Math.max(...(await lines()))).toBeLessThan(0);
});

test('E.58 #13, WEB-T08: the slider holds a moment, says every graph, and Now lets go', async ({
	page
}) => {
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?range=6h&view=three`);
	await settled(page);
	const slider = page.getByRole('slider', { name: 'Read values point by point' });
	await expect(slider).toHaveCount(1); // one for the page
	await slider.focus();
	await page.keyboard.press('PageDown');
	for (const words of [
		/^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d: /,
		/Traffic: Inbound \(east\) [\d.]+ Mbit\/s, Outbound \(east\) [\d.]+ Mbit\/s/,
		/Use of capacity: Inbound \(east\) [\d.]+ %/,
		/Errors: Input errors \(east\) /,
		/Packets: Inbound \(east\) /,
		/State: admin up, oper up since /
	])
		await expect(slider).toHaveAttribute('aria-valuetext', words);
	const held = await page.getByTestId('moment').first().textContent();
	expect(held).not.toBe('Newest values');
	await page.mouse.move(5, 300); // the pointer elsewhere does not let it go
	await expect(page.getByTestId('moment').first()).toHaveText(held ?? '');
	await page.getByRole('button', { name: 'Now', exact: true }).click();
	await expect(page.getByTestId('moment').first()).toHaveText('Newest values');
	await expect(slider).toBeFocused(); // the button is gone, and the keyboard keeps its place
	// A moment that the next range does not hold is let go.
	await slider.press('Home');
	await page.getByRole('button', { name: '1h', exact: true }).click();
	await expect(page.getByTestId('moment').first()).toHaveText('Newest values');
	// The bar stays in sight while the page scrolls.
	await page.setViewportSize({ width: 1400, height: 360 });
	await page.locator('.timeline').evaluate((e) => {
		scrollTo(0, scrollY + e.getBoundingClientRect().top); // the last graph, at the very top
	});
	await expect(page.locator('.timeline')).toBeInViewport();
	await expect(slider).toBeInViewport();
});

test('E.58 #11: the view is in the address and the browser keeps it', async ({ page }) => {
	const address = `/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}`;
	await page.goto(`${address}?range=6h`);
	await settled(page);
	await expect(page.locator('[data-graph]')).toHaveCount(4);
	await page.getByRole('button', { name: 'One graph' }).click();
	await expect(page).toHaveURL(/range=6h.*view=one/);
	await expect(page.locator('[data-graph="utilization"]')).toHaveCount(0);
	await page.getByRole('button', { name: 'Use of capacity' }).click();
	await expect(page.locator('[data-graph="utilization"]')).toBeVisible();
	await expect(page.locator('[data-graph="traffic"]')).toHaveCount(0);
	await page.goto(address); // no view in the address: the browser's last choice
	await settled(page);
	await expect(page.getByRole('button', { name: 'One graph' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	await page.goto(`${address}?view=three`); // the address wins, for this visit
	await settled(page);
	await expect(page.locator('[data-graph]')).toHaveCount(4);
});

test('E.58 #13: at 30 days the slider says which days the state timeline does not hold', async ({
	page
}) => {
	await page.goto(`/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?range=30d&view=three`);
	await settled(page);
	const slider = page.getByRole('slider');
	await expect(slider).toHaveAttribute('aria-valuetext', /State: admin up, oper up since/);
	await slider.press('Home');
	const said = /State: not in the timeline, which starts \d\d-\d\d \d\d:\d\d/;
	await expect(slider).toHaveAttribute('aria-valuetext', said);
	await expect(slider).not.toHaveAttribute('aria-valuetext', /State: no data/);
});

test('E.58 #16, WEB-T09: a port says one word, how much it matters, and since when', async ({
	page
}) => {
	const id = fixtures().interfaces['core1/Gi0/0/3'];
	const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();
	const cases = [
		['Down', 'error', 't-error', '✖'],
		['Down', 'warning', 't-warning', '◆'],
		['Down', 'attention', 't-attention', '▲'],
		['Admin down', 'neutral', 't-neutral', '○'],
		['Down', 'none', null, null]
	] as const;
	let now: (typeof cases)[number] = cases[0];
	type Row = { current: { current: { link: object; state: object } } };
	await rewrite(page, new RegExp(`/interfaces/${id}$`), (json: Row) => {
		const [word, level] = now;
		const times = { since: ago(50), last_traffic_at: ago(51), reason: null };
		json.current.current.link = { word, level, ...times };
		json.current.current.state = { text: 'up/down', value: 'up/down', reason: null, stale: false };
	});
	for (const at of cases) {
		now = at;
		await page.goto(`/interfaces/${id}`);
		await settled(page);
		const [word, level, family, sign] = at;
		const state = page.getByTestId('port-state');
		await expect(state).toHaveAttribute('data-level', level);
		await expect(state.locator('.word')).toHaveText(
			sign ? new RegExp(`^${sign}\\s+${word}$`) : word
		);
		await expect(state.locator('.t-badge')).toHaveCount(family ? 1 : 0);
		if (family) await expect(state.locator('.t-badge')).toHaveClass(new RegExp(family));
		await expect(page.getByTestId('port-times')).toHaveText(
			/^since (.* )?\d\d:\d\d, 50 min; last traffic (.* )?\d\d:\d\d$/
		);
		await expect(state).toContainText('up/down'); // the pair stands beside the word
	}
});

test('E.58 #15: drops stand beside the errors, and without them the graph says so', async ({
	page
}) => {
	const address = `/interfaces/${fixtures().interfaces['core1/Gi0/0/1']}?range=6h`;
	await page.goto(address);
	await settled(page);
	const words = page.getByTestId('errors-words');
	await expect(words).toContainText('vakr counts errors here, not dropped packets.');
	type Errors = { series: { metric: string; label: string; unit?: string }[] };
	await rewrite(page, /\/history\/errors$/, (json: Errors) => {
		const drops = json.series.map((s) => ({
			...s,
			metric: s.metric.replace('errors', 'discards'),
			label: s.label.replace('errors', 'drops'),
			unit: 'drop/s'
		}));
		json.series = [...json.series.filter((s) => s.metric.endsWith('_errors')), ...drops].slice(
			0,
			4
		);
	});
	await page.goto(address);
	await settled(page);
	const legend = page.locator('[data-graph="errors"] .u-legend');
	await expect(legend).toContainText('Input drops (east)');
	await expect(legend).toContainText('drop/s');
	await expect(words).not.toContainText('not dropped packets');
	const numbers = await openPart(page, 'Numbers of these graphs');
	await expect(numbers.locator('[data-numbers="errors"]')).toHaveCount(4);
});
