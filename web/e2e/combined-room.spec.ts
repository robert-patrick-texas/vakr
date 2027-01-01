/**
 * The page of combined interfaces does not move while another range loads (UI-004, UI-013; Appendix E.80 #1).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import { circuitsOf } from './examples-support.ts';
import { CIRCUITS, combinedPage, knownTraffic } from './combined-support.ts';
import { holding, makePage, section, sectionOf } from './pages-support.ts';
import { expect, rewrite, settled, test } from './support.ts';

/** What a test changes in the traffic of several interfaces. */
interface Traffic {
	graphs: {
		subject_id: string;
		series: {
			points: { t: string; value: number | null }[];
			partial_steps: { t: string; measured: number }[] | null;
		}[];
	}[];
}

/**
 * Watch the place of the table under the graphs, with every answer held back.
 *
 * @param page - The page, before it asks.
 * @returns Chooses another range, and expects the table to stay; it takes the number of canvases.
 */
async function roomOf(page: Page) {
	const hold = await holding(page, /\/history\/(traffic|errors|packets|volume)/);
	const volume = page.getByTestId('volume');
	const top = async () => (await volume.boundingBox())?.y ?? NaN;
	const graphs = page.locator('[data-graph] canvas');
	return async (many: number, range: string) => {
		await expect(graphs).toHaveCount(many);
		await settled(page);
		const before = await top();
		hold.on = true;
		await page.getByRole('button', { name: range, exact: true }).click();
		await expect(page.getByText(/^Loading (traffic|errors)…$/).first()).toBeVisible();
		await expect(volume.locator('caption')).toContainText('loading…');
		// The room is in whole pixels.
		expect(Math.abs((await top()) - before)).toBeLessThan(1);
		hold.on = false;
		await expect(graphs).toHaveCount(many);
	};
}

test('UI-004, E.80 #1: the graphs keep their room while another range loads, in each drawing', async ({
	page,
	campus
}) => {
	await knownTraffic(page, campus, { down: null, oneWay: 1 });
	const keepsRoom = await roomOf(page);
	const traffic = await combinedPage(page, campus, { look: 'traffic' });
	await page.goto(`${campus.url}/dashboards/${traffic.id}?range=1h`);
	await keepsRoom(1, '6h');
	await page.getByRole('button', { name: 'Stacked' }).click();
	await keepsRoom(2, '24h');
	await page.getByRole('button', { name: 'Each alone' }).click();
	await keepsRoom(4, '7d');
	// A line above the graphs goes with the old range, and leaves its room.
	const errors = await combinedPage(page, campus, { look: 'errors' });
	await page.goto(`${campus.url}/dashboards/${errors.id}?range=1h`);
	await expect(page.getByText(/^No count of drops in one direction/)).toBeVisible();
	await keepsRoom(2, '6h');
});

test('UI-013, E.80 #1: the figures and the lines keep their room too, when a circuit is down and an answer came late', async ({
	page,
	campus
}) => {
	await knownTraffic(page, campus, { down: 2, oneWay: 1 });
	const late = await holding(page, /\/history\/packets/);
	late.on = true;
	const keepsRoom = await roomOf(page);
	const made = await combinedPage(page, campus);
	await page.setViewportSize({ width: 1024, height: 900 });
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	// The line stands before the last answer is there.
	await expect(page.getByText(/^No count of drops in one direction/)).toBeVisible();
	await expect(page.getByTestId('sum-figures')).toContainText('at least 700 Mbit/s (3 of 4)');
	late.on = false;
	await keepsRoom(5, '6h');
});

test('UI-010, E.80 #1: the graphs of a sum fill the width of a large screen, two beside each other at most', async ({
	page,
	campus
}) => {
	await knownTraffic(page, campus, { down: null });
	const made = await combinedPage(page, campus);
	await page.setViewportSize({ width: 1920, height: 1080 });
	await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
	await expect(page.locator('[data-graph] canvas')).toHaveCount(5);
	const right = async (graph: string) => {
		const box = await page.locator(`[data-graph="${graph}"] .u-over`).first().boundingBox();
		return (box?.x ?? NaN) + (box?.width ?? NaN);
	};
	expect(Math.abs((await right('errors')) - (await right('traffic')))).toBeLessThan(2);
});

test('UI-013, E.63 #2: a section keeps its room while its code loads, so a reader far down stays there', async ({
	page,
	campus
}) => {
	const interfaces = CIRCUITS.map((name) => campus.fixtures.interfaces[name]);
	const tables = ['One', 'Two'].map((t) => section('interface_table', t, { which: 'all', limit: 60 })); // prettier-ignore
	const made = await makePage(page, campus.url, [
		...tables,
		section('combined', 'Internet', { look: 'all', interfaces })
	]);
	await page.goto(`${campus.url}/dashboards/${made.id}`);
	await settled(page);
	const hold = await holding(page, /\/_app\/immutable\//);
	hold.on = true;
	const asked = page.waitForRequest(/\/_app\/immutable\//);
	const internet = sectionOf(page, 'Internet');
	const room = async () => (await internet.boundingBox())?.height ?? NaN;
	const before = await room();
	await page.evaluate(() => scrollTo(0, document.body.scrollHeight));
	await asked;
	await expect(internet.locator('[data-state="loading"]')).toBeVisible();
	expect(before).toBeGreaterThan(500);
	// But for the margin of the one line that it shows.
	expect(Math.abs((await room()) - before)).toBeLessThan(20);
	hold.on = false;
	await expect(internet.locator('canvas').first()).toBeVisible();
});

test('UI-011, E.78 #7: nothing under a stack moves when the words of its key come and go', async ({
	page,
	groups
}) => {
	const down = circuitsOf(groups)[2];
	// The outage of the seed ends inside a step of the graph or between two, by the minute of the test. Only
	// inside one the key has words long enough for a second line, so here it always does. The traffic goes
	// with the hour, and so would the width of its numbers.
	await rewrite(page, /\/interfaces\/history\/traffic$/, (json: Traffic) => {
		for (const { subject_id, series } of json.graphs)
			for (const s of series) {
				s.points.forEach((p) => (p.value = p.value === null ? null : 100e6));
				const back = s.points.findLast(
					(p, i) => p.value !== null && s.points[i - 1]?.value === null
				);
				if (subject_id === down && back) s.partial_steps = [{ t: back.t, measured: 0.5 }];
			}
	});
	const made = await makePage(page, groups.url, [
		section('bands', 'Internet', { look: 'inbound', interfaces: circuitsOf(groups) })
	]);
	const bands = sectionOf(page, 'Internet');
	const key = bands.locator('.u-legend');
	const top = async () => (await page.getByTestId('volume').boundingBox())?.y ?? NaN;
	const lines = async () => Math.round((await key.boundingBox())?.height ?? NaN);
	let changed = 0;
	for (const width of [1440, 1465, 1490]) {
		await page.setViewportSize({ width, height: 1000 });
		await page.goto(`${groups.url}/dashboards/${made.id}?range=6h`);
		await expect(bands.getByTestId('whose-gaps')).toContainText('was down');
		await settled(page);
		const [before, atRest] = [await top(), await lines()];
		await page.getByRole('slider', { name: 'Read values point by point' }).focus();
		for (let n = 0; n < 60 && !(await key.textContent())?.includes('(3 of 4)'); n += 1)
			await page.keyboard.press('ArrowLeft');
		await expect(key).toContainText('(3 of 4)');
		// A line of the key is 19 pixels, and its height is rounded.
		await expect.poll(async () => Math.abs((await top()) - before), { message: `${width}` }).toBeLessThan(2); // prettier-ignore
		changed += (await lines()) === atRest ? 0 : 1;
	}
	expect(changed, 'widths at which the key had a line more or less').toBeGreaterThan(0);
});

test('UI-010, E.78 #7: a stack has its full height after another width, and with other circuits', async ({
	page,
	campus
}) => {
	await knownTraffic(page, campus, { down: null });
	const made = await combinedPage(page, campus, { look: 'traffic' });
	const plot = page.locator('[data-graph="bands"] .u-over').first();
	const entries = page.locator('[data-graph="bands"] .u-legend').first().locator('.u-series');
	const size = async () => (await plot.boundingBox()) ?? { width: NaN, height: NaN };
	const open = async (width: number) => {
		await page.setViewportSize({ width, height: 900 });
		await page.goto(`${campus.url}/dashboards/${made.id}?range=1h`);
		await page.getByRole('button', { name: 'Stacked' }).click();
		await expect(plot).toBeVisible();
		await settled(page);
		return size();
	};
	const wide = await open(1920);
	const narrow = await open(390);
	const hasFullHeight = async (width: number, height: number, message: string) => {
		await expect.poll(async () => Math.abs((await size()).width - width)).toBeLessThan(3);
		await settled(page);
		await expect
			.poll(async () => Math.abs((await size()).height - height), { message })
			.toBeLessThan(2);
	};
	await page.setViewportSize({ width: 1920, height: 900 });
	await hasFullHeight(wide.width, wide.height, 'from narrow to wide');
	await page.setViewportSize({ width: 390, height: 900 });
	await hasFullHeight(narrow.width, narrow.height, 'from wide to narrow');
	const others = (await page.getByRole('checkbox', { name: /in the sum$/ }).all()).slice(1);
	const all = await entries.count();
	for (const box of others) await box.uncheck();
	await expect(entries).toHaveCount(all - others.length);
	await hasFullHeight(narrow.width, narrow.height, 'one circuit');
	for (const box of others) await box.check();
	await expect(entries).toHaveCount(all);
	await hasFullHeight(narrow.width, narrow.height, 'all of them again');
});
