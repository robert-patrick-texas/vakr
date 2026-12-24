/**
 * The ping strips and the delay graph of one device (ICMP-009, MPOS-008, UI-010, UI-015, WEB-T05,
 * WEB-T09; Appendix E.58 #4 to #7): the ways to draw, the words of a strip in a short and a long
 * window, two collectors that are never joined, a silent one, and a device that is down.
 *
 * Where the seed has no such device, the test changes the API's answer on its way to the page.
 *
 * @packageDocumentation
 */
import { allCollectorsWell, twoCollectors } from './laptop-support.ts';
import { expect, fixtures, openPart, picture, rewrite, settled, signIn, test } from './support.ts';

test.beforeEach(async ({ page }) => signIn(page));

test('E.58 #6: the delay is drawn as a line, a line and its range, or colour', async ({ page }) => {
	await page.goto(`/devices/${fixtures().devices['core1']}?range=6h`);
	await settled(page);
	const delay = page.locator('[data-graph="delay"]');
	const drawing = page.getByRole('group', { name: 'Show delay as' });
	await expect(drawing.getByRole('button', { name: 'Line and range' })).toHaveAttribute(
		'aria-pressed',
		'true'
	);
	const range = await picture(delay);
	await drawing.getByRole('button', { name: 'Line', exact: true }).click();
	await expect.poll(async () => (await picture(delay)) === range).toBe(false);
	await drawing.getByRole('button', { name: 'Colour' }).click();
	const shades = page.getByTestId('delay-shades');
	await expect(
		shades.getByRole('img', { name: /^Delay from east\. From .* ms to .* ms\.$/ })
	).toBeVisible();
	await expect(shades.getByTestId('shade-now')).toHaveText(/^\s*from east [\d.]+ ms\s*$/);
	await page.reload();
	await settled(page);
	await expect(shades).toBeVisible(); // this browser keeps it
	expect(page.url()).not.toContain('colour');
	expect(await page.evaluate(() => document.cookie)).not.toContain('delay');
});

test('E.58 #6: a cell whose polls nobody answered says so, as the strip above it does', async ({
	page
}) => {
	await page.goto(`/devices/${fixtures().devices['branch3']}?range=1h`);
	await settled(page);
	await page.getByRole('button', { name: 'Colour' }).click();
	await expect(page.getByTestId('ping-words')).toContainText(/east:\s*No answer since/);
	await expect(page.getByTestId('shade-now')).toHaveText(/^\s*from east no answer\s*$/);
	await expect(page.getByRole('img', { name: 'Delay from east. No answer.' })).toBeVisible();
	const slider = page.getByRole('slider');
	await expect(slider).toHaveAttribute('aria-valuetext', /Delay: from east no answer/);
	const crossed = page.locator('[data-track="shades"] rect[fill$="-none)"]');
	expect(await crossed.count()).toBeGreaterThan(0);
});

test('E.58 #4: in a long window the words count steps, and never say "some loss"', async ({
	page
}) => {
	// The seed has one poll with no answer and two that lost a part of their probes.
	await page.goto(`/devices/${fixtures().devices['core1']}`);
	await settled(page);
	const words = page.getByTestId('ping-words');
	await expect(words).toContainText(/east:\s*Lost probes in 3 steps of 2 min\./);
	await expect(words).not.toContainText(/some loss/i);
	const strip = page.getByRole('img', { name: /^Ping from east\. Lost probes in 3 steps/ });
	await expect(strip).toBeVisible();
	const key = page.locator('[data-testid="ping"] .key');
	await expect(key).toHaveText(/^\s*answered\s*lost probes\s*$/);
	// The counts of polls come from the polls, whatever the window (E.56 #14).
	const part = await openPart(page, 'About these graphs');
	await expect(part.getByTestId('counts-east')).toContainText(
		/Polls with loss: 3 of 1\d{3}; with every probe lost: 1\./
	);
	await expect(part.getByTestId('counts-west')).toContainText('Not measured in this window.');
});

test('MPOS-008, E.58 #4, #5: two collectors have a strip and a line each, never one mean', async ({
	page
}) => {
	await allCollectorsWell(page);
	await twoCollectors(page);
	await page.goto(`/devices/${fixtures().devices['core1']}?range=6h`);
	await settled(page);
	await expect(page.locator('[data-track="ping"]')).toHaveCount(2);
	await expect(page.getByRole('img', { name: /^Ping from west\. .*No answer/ })).toBeVisible();
	const legend = page.locator('[data-graph="delay"] .u-legend');
	for (const series of ['Median (east)', 'Loss (east)', 'Median (west)', 'Loss (west)'])
		await expect(legend).toContainText(series);
	await page.getByRole('slider').press('PageDown');
	const said = (await page.getByRole('slider').getAttribute('aria-valuetext')) ?? '';
	const [, east, west] =
		/from east median ([\d.]+) ms.*from west median ([\d.]+) ms/.exec(said) ?? [];
	expect(Number(west) / Number(east)).toBeCloseTo(1.6, 1);
});

test('E.58 #5: a collector with no reading has words, and no empty graph', async ({ page }) => {
	await page.goto(`/devices/${fixtures().devices['core1']}?range=6h`);
	await settled(page);
	await expect(page.getByTestId('ping-words')).toContainText(
		/west:\s*Not measured in this window\./
	);
	await expect(page.locator('[data-track="ping"]')).toHaveCount(1);
	await expect(page.locator('[data-graph="delay"] canvas')).toHaveCount(1);
	const part = await openPart(page, 'About these graphs');
	await expect(part.locator('table.summary tr', { hasText: 'Median RTT (west)' })).toHaveCount(1);
});

test('E.58 #7: a device that is down says since when and its last answer, or that neither is known', async ({
	page
}) => {
	const id = fixtures().devices['branch3'];
	await page.goto(`/devices/${id}?range=1h`);
	await settled(page);
	const words = page.getByTestId('status-since');
	await expect(words).toContainText('no answer in the window shown');
	await rewrite(page, new RegExp(`/devices/${id}$`), (json: { row: { status_since: string } }) => {
		json.row.status_since = new Date(Date.now() - 42 * 60_000).toISOString();
	});
	await rewrite(
		page,
		/\/history\/reachability$/,
		(json: { positions: { loss: { points: { value: number }[] } }[] }) => {
			const point = json.positions[0]?.loss.points[3];
			if (point) point.value = 20;
		}
	);
	await page.reload();
	await settled(page);
	await expect(words).toHaveText(/^since (.* )?\d\d:\d\d, 42 min; last answer (.* )?\d\d:\d\d$/);
	await expect(page.getByTestId('ping-words')).toContainText(/No answer since/);
});

test('E.56 #13, E.58 #4: maintenance has a state of its own on the ping strip', async ({
	page
}) => {
	await rewrite(
		page,
		/\/history\/reachability$/,
		(json: { positions: { loss: { points: { flags: string[] }[] } }[] }) => {
			for (const point of json.positions[0]?.loss.points.slice(20, 40) ?? [])
				point.flags = ['maintenance'];
		}
	);
	await page.goto(`/devices/${fixtures().devices['core1']}?range=6h`);
	await settled(page);
	await expect(page.locator('[data-track="ping"] rect.maintenance')).toHaveCount(1);
	await expect(page.getByRole('img', { name: /^Ping from east\. .*Maintenance / })).toBeVisible();
});
