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

/** A collector's entry of a reachability answer, as far as a test changes it. */
interface Counted {
	loss: { points: { t: string }[] };
}

test.beforeEach(async ({ page }) => signIn(page));

test('E.58 #6, E.71: the delay is drawn as smoke, a line, or colour', async ({ page }) => {
	await page.goto(`/devices/${fixtures().devices['core1']}?range=6h`);
	await settled(page);
	const delay = page.locator('[data-graph="delay"]');
	const drawing = page.getByRole('group', { name: 'Show delay as' });
	await expect(drawing.getByRole('button')).toHaveText(['Smoke', 'Line', 'Colour']);
	const smoke = drawing.getByRole('button', { name: 'Smoke' });
	await expect(smoke).toHaveAttribute('aria-pressed', 'true');
	const grey = await picture(delay);
	await drawing.getByRole('button', { name: 'Line', exact: true }).click();
	await expect.poll(async () => (await picture(delay)) === grey).toBe(false);
	await drawing.getByRole('button', { name: 'Colour' }).click();
	const shades = page.getByTestId('delay-shades');
	await expect(
		shades.getByRole('img', { name: /^Delay from east\. From .* ms to .* ms\.$/ })
	).toBeVisible();
	// The seed's samples are as old as the test run: an old value has its time (E.58 #19).
	await expect(shades.getByTestId('shade-now')).toHaveText(
		/^\s*from east [\d.]+ ms( at (\d\d-\d\d )?\d\d:\d\d)?\s*$/
	);
	await page.reload();
	await settled(page);
	await expect(shades).toBeVisible(); // this browser keeps it
	expect(page.url()).not.toContain('colour');
	expect(await page.evaluate(() => document.cookie)).not.toContain('delay');
	// A browser that chose the drawing with the range, before it was the smoke, has the smoke now.
	await page.evaluate(() => localStorage.setItem('vakr.delay', 'range'));
	await page.reload();
	await settled(page);
	await expect(smoke).toHaveAttribute('aria-pressed', 'true');
});

test('E.58 #6: a cell whose polls nobody answered says so, as the strip above it does', async ({
	page
}) => {
	await page.goto(`/devices/${fixtures().devices['branch3']}?range=1h`);
	await settled(page);
	await page.getByRole('button', { name: 'Colour' }).click();
	await expect(page.getByTestId('ping-words')).toContainText(/east:\s*No answer since/);
	// What nobody answers has no delay, so the last measured one stands beside it, with its time.
	await expect(page.getByTestId('shade-now')).toHaveText(
		/^\s*from east no answer, [\d.]+ ms at (\d\d-\d\d )?\d\d:\d\d\s*$/
	);
	await expect(page.getByRole('img', { name: /^Delay from east\. From / })).toBeVisible();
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

test('MPOS-008, E.58 #4, #5: two collectors have a strip and a graph each, never one mean', async ({
	page
}) => {
	await allCollectorsWell(page);
	await twoCollectors(page);
	await page.goto(`/devices/${fixtures().devices['core1']}?range=6h`);
	await settled(page);
	await expect(page.locator('[data-track="ping"]')).toHaveCount(2);
	await expect(page.getByRole('img', { name: /^Ping from west\. .*No answer/ })).toBeVisible();
	const legend = page.locator('[data-graph="delay"] .u-legend');
	await expect(legend).toContainText([
		/Median \(east\).*Loss \(east\)/,
		/Median \(west\).*Loss \(west\)/
	]);
	await page.getByRole('slider').press('PageDown');
	const said = (await page.getByRole('slider').getAttribute('aria-valuetext')) ?? '';
	const [, east, west] =
		/from east: median ([\d.]+) ms.*from west: median ([\d.]+) ms/.exec(said) ?? [];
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
	// The seed's branch3 lost its first ping 25 minutes ago.
	const id = fixtures().devices['branch3'];
	await page.goto(`/devices/${id}?range=1h`);
	await settled(page);
	const words = page.getByTestId('status-since');
	await expect(words).toHaveText(/^since (.* )?\d\d:\d\d, 2\d min; last answer (.* )?\d\d:\d\d$/);
	await expect(page.getByTestId('ping-words')).toContainText(
		/No answer since (\d\d-\d\d )?\d\d:\d\d\./
	);
	type Answer = { row: { status_since: string | null } };
	await rewrite(page, new RegExp(`/devices/${id}$`), (json: Answer) => {
		json.row.status_since = null;
	});
	const to = new Date(Date.now() - 60_000).toISOString();
	const from = new Date(Date.now() - 10 * 60_000).toISOString();
	await rewrite(page, /\/history\/reachability$/, (json: { positions: Counted[] }) => {
		for (const { loss } of json.positions)
			loss.points = loss.points.filter((p) => p.t >= from && p.t <= to);
	});
	await page.reload();
	await settled(page);
	await expect(words).toHaveText('since when is not known; no answer in the window shown');
});

test('E.56 #13, E.58 #4: maintenance has a state of its own on the ping strip', async ({
	page
}) => {
	// The seed's dist1 was in maintenance for ten polls, and gave no answer in them.
	await page.goto(`/devices/${fixtures().devices['dist1']}?range=1h`);
	await settled(page);
	await expect(page.locator('[data-track="ping"] rect.maintenance')).toHaveCount(1);
	await expect(page.getByRole('img', { name: /^Ping from east\. .*Maintenance / })).toBeVisible();
	const key = page.locator('[data-testid="ping"] .key');
	await expect(key).toContainText('maintenance');
	await expect(key).not.toContainText('no answer');
});
