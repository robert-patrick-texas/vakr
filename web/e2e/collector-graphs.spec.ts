/**
 * The node East, where West alone reads one router and took over another one half an hour ago: lists,
 * rankings, graphs, sums and the delay of a group (MPOS-008, MPOS-009, MPOS-T10; Appendix E.87).
 *
 * @packageDocumentation
 */
import type { Page } from '@playwright/test';
import type { GraphView } from '#lib/api/types.ts';
import { named } from './group-support.ts';
import { setUp, shown, unique } from './kiosk-support.ts';
import { makePage, section, sectionOf } from './pages-support.ts';
import type { Server } from './servers.ts';
import { ADMIN, expect, rewrite, signIn, test } from './support.ts';

/** The router that West alone reads, and the one that it took over. */
const [ALONE, MOVED] = ['west-rtr-02', 'east-rtr-02'];
const ROUTERS = ['east-rtr-01', MOVED, 'west-rtr-01', ALONE];

/**
 * The internet circuits of the four routers.
 *
 * @param server - The server.
 * @returns Their UUIDs.
 */
const internet = (server: Server) => ROUTERS.map((r) => server.fixtures.interfaces[`${r}/Gi0/0/0`]);

/**
 * The row of a router's circuit.
 *
 * @param page - The page.
 * @param router - Its name.
 * @returns The row.
 */
const rowOf = (page: Page, router: string) => page.getByRole('row').filter({ hasText: router });

test('MPOS-009, E.87 #2, #3: the rows of West have its values and its name, and the others have none', async ({
	page,
	choice
}) => {
	await signIn(page, ADMIN, choice.url);
	for (const path of ['/interfaces', '/wan', '/rankings?rows=50']) {
		await page.goto(`${choice.url}${path}`);
		for (const router of [ALONE, MOVED]) {
			const row = rowOf(page, router).first();
			await expect(row.getByTestId('from-collector')).toHaveText(/West/);
			await expect(row).toContainText('/s');
		}
		await expect(rowOf(page, 'east-rtr-01').first()).toContainText('/s');
		await expect(rowOf(page, 'east-rtr-01').getByTestId('from-collector')).toHaveCount(0);
	}
	// A person who asks for East gets East: it has nothing of the router now.
	const east = choice.fixtures.collectors['east'] ?? '';
	const graphs = page.waitForRequest(/\/interfaces\/history\/traffic\?/);
	await page.goto(`${choice.url}/wan?collector=${east}`);
	expect((await graphs).url()).toContain(`collector=${east}`); // the small graphs too
	await expect(rowOf(page, ALONE)).toContainText('—');
	await expect(page.getByTestId('from-collector')).toHaveCount(0);
});

test('MPOS-008, E.87 #4: a graph over the change has both lines, each with its collector', async ({
	page,
	choice
}) => {
	const { interfaces } = choice.fixtures;
	await signIn(page, ADMIN, choice.url);
	await page.goto(`${choice.url}/interfaces/${interfaces[`${MOVED}/Gi0/0/0`]}?range=1h`);
	const key = page.locator('.u-legend').first();
	for (const label of ['Inbound (west)', 'Inbound (east)']) await expect(key).toContainText(label);
	// West had it for ten minutes before. Each of the two has two parts, and one entry in the key.
	const entries = key.getByRole('button');
	await expect(entries).toHaveCount(4);
	const off = page.locator('[data-graph="traffic"] .u-series.u-off');
	await key.getByRole('button', { name: 'Inbound (east)' }).click();
	await page.evaluate(() => window.theme.choose('dark')); // the chart is built again
	await expect(off).toHaveCount(1);
	await expect(entries).toHaveCount(4);
	const errors = page.locator('[data-graph="errors"]');
	for (const drawing of await errors.locator('.uplot canvas').all())
		expect((await drawing.boundingBox())?.height ?? 0).toBeGreaterThan(35);
	// No minute is missing, and the numbers have each part.
	await page.getByText('Numbers of these graphs').click();
	const traffic = page.locator('tr[data-numbers="traffic"]');
	await expect(traffic.filter({ hasText: 'Inbound (west)' })).toHaveCount(2);
	await expect(traffic.filter({ hasText: 'Inbound (east)' })).toHaveCount(2);
	await expect(page.getByText(/^Quality markers/)).toHaveCount(0);
	await page.goto(`${choice.url}/interfaces/${interfaces[`${ALONE}/Gi0/0/0`]}?range=1h`);
	await expect(key).toContainText('Inbound (west)');
	await expect(key).not.toContainText('(east)');
	await expect(page.getByText('read from west')).toBeVisible();
	await expect(page.getByText('from west', { exact: true })).toBeVisible();
	// Where nobody reads the device by SNMP the page names no collector.
	await page.route(/\/api\/v1\/interfaces\/[0-9a-f-]+(\?|$)/, async (route) => {
		const answer = await route.fetch();
		await route.fulfill({ response: answer, json: { ...(await answer.json()), position: '' } });
	});
	await page.reload();
	await expect(key).toContainText('Inbound (west)');
	await expect(page.getByRole('heading', { name: 'Current values' })).toBeVisible();
	await expect(page.getByText(/^(read )?from\b/)).toHaveCount(0);
});

test('E.58 #15, E.87 #4: a long key beside no count of drops leaves the errors a drawing', async ({
	page,
	choice
}) => {
	await rewrite(page, /\/history\/errors$/, (json: GraphView) => {
		for (const s of json.series) {
			s.label = `${s.label} ${'of a collector with a long name '.repeat(6)}`;
			if (s.metric.endsWith('_discards')) s.points.forEach((p) => (p.value = null));
		}
	});
	await signIn(page, ADMIN, choice.url);
	const id = choice.fixtures.interfaces[`${MOVED}/Gi0/0/0`];
	await page.goto(`${choice.url}/interfaces/${id}?range=1h`);
	const errors = page.locator('[data-graph="errors"]');
	await expect(errors).toContainText('no count in this window');
	const drawing = errors.locator('.uplot canvas');
	await expect.poll(async () => (await drawing.boundingBox())?.height).toBe(36);
});

test('MPOS-T10, E.87 #5, #6: a sum has the circuits of both collectors, and a switch to one of them', async ({
	page,
	choice
}) => {
	const made = await makePage(page, choice.url, [
		section('combined', 'Internet', { look: 'traffic', interfaces: internet(choice) }),
		section('bands', 'Bands', { look: 'inbound', interfaces: internet(choice) })
	]);
	await page.goto(`${choice.url}/dashboards/${made.id}?range=1h`);
	const sum = sectionOf(page, 'Internet');
	const figure = sum.locator('[data-figure="In"]');
	// Four circuits, also the one that West alone reads, and no stretch without one over the change.
	await expect(figure).toContainText('/s');
	await expect(figure).not.toContainText('at least');
	await expect(sum.locator('.u-legend').first()).toContainText('Inbound (east and west)');
	await expect(sum.getByRole('checkbox', { name: /GLOBEX-8004 \(West\) in the sum$/ })).toBeVisible(); // prettier-ignore
	await expect(sum.getByText('Not measured in this window')).toHaveCount(0);
	const bands = sectionOf(page, 'Bands').locator('.u-legend');
	await expect(bands).toContainText('GLOBEX-8004 (West)');
	const all = await figure.textContent();
	const both = sum.getByRole('button', { name: 'East and West', exact: true });
	await expect(both).toHaveAttribute('aria-pressed', 'true'); // nobody chose: this is what the sum has
	// One collector alone lacks the circuit that it does not read, and says so. East is a choice too.
	for (const [who, lacks] of [
		['West', /Not measured in this window, so not in the sum: .*ACME-8001/],
		['East', /Not measured in this window, so not in the sum: .*GLOBEX-8004/]
	] as const) {
		const button = sum.getByRole('button', { name: who, exact: true });
		await button.click();
		await expect(button).toHaveAttribute('aria-pressed', 'true');
		await expect(both).toHaveAttribute('aria-pressed', 'false');
		await expect(sum.getByText(lacks)).toBeVisible();
	}
	await both.click();
	await expect(figure).toHaveText(all ?? '');
	await expect(sum.getByText('Not measured in this window')).toHaveCount(0);
});

test('E.87 #6: a sum with a port that nobody reads names the one collector that reads the other', async ({
	page,
	choice
}) => {
	const ports = [ALONE, 'dmz-rtr'].map((name) => choice.fixtures.interfaces[`${name}/Gi0/0/0`]);
	const made = await makePage(page, choice.url, [
		section('combined', 'Partly', { look: 'traffic', interfaces: ports })
	]);
	await page.goto(`${choice.url}/dashboards/${made.id}?range=1h`);
	const sum = sectionOf(page, 'Partly');
	await expect(sum.locator('[data-figure="In"]')).toContainText('/s');
	await expect(sum.getByRole('button', { name: 'West', exact: true })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	await expect(sum.getByRole('button', { name: 'East and West', exact: true })).toHaveCount(0);
});

test('E.87 #6, UI-013: a wall display names both collectors of a sum, and the one of a single circuit', async ({
	page,
	choice
}) => {
	const one = (router: string) => [choice.fixtures.interfaces[`${router}/Gi0/0/0`]];
	const made = await makePage(page, choice.url, [
		section('bands', 'Both', { look: 'inbound', interfaces: internet(choice) }),
		section('interface_graphs', 'Alone', {
			which: 'chosen',
			look: 'traffic',
			interfaces: one(ALONE)
		}),
		section('interface_graphs', 'Own', {
			which: 'chosen',
			look: 'traffic',
			interfaces: one('east-rtr-01')
		})
	]);
	const token = await page.request.post(`${choice.url}/api/v1/kiosk-tokens`, {
		data: { label: unique('wall') },
		headers: made.csrf
	});
	await page.context().clearCookies();
	await setUp(page, ((await token.json()) as { token: string }).token, choice.url);
	await page.goto(`${choice.url}/kiosk/dashboard/${made.id}`);
	await shown(page);
	for (const [title, words] of [
		['Both', 'From East and West.'],
		['Alone', 'From West.'],
		['Own', 'From East.']
	] as const)
		await expect(sectionOf(page, title).getByTestId('collector-words')).toHaveText(words);
});

test('ICMP-009, E.87 #7: a device that East does not poll has no line, and the words say so', async ({
	page,
	choice
}) => {
	const made = await makePage(page, choice.url, [
		section('group_delay', 'Routers', { ...named('*-rtr-02'), collector: 'east' })
	]);
	await page.goto(`${choice.url}/dashboards/${made.id}?range=1h`);
	const group = sectionOf(page, 'Routers');
	await expect(group).toContainText(`${ALONE}: Not polled by East.`);
	await group.getByRole('button', { name: 'West', exact: true }).click();
	await expect(group).not.toContainText('Not polled by');
});
